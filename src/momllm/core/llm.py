"""Runs local models through llama-server, one GPU model at a time."""

import base64
import ctypes
import logging
import math
import os
import subprocess
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import httpx

from momllm.config import ModelPreset, Settings
from momllm.core.errors import ModelUnavailable
from momllm.core.keys import ensure_secret

log = logging.getLogger("momllm")

MIME_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
HARDENED_FLAGS = ["--offline", "--no-webui", "--no-slots"]
KILL_ON_JOB_CLOSE = 0x2000
EXTENDED_LIMIT_INFORMATION = 9


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


_job = None


def tie_to_this_process(process: subprocess.Popen) -> None:
    """Makes Windows stop the model server whenever the backend exits, however it exits.

    Otherwise closing the backend window could leave a model holding the graphics card.
    """
    global _job
    if os.name != "nt":
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    if _job is None:
        job = kernel32.CreateJobObjectW(None, None)
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = KILL_ON_JOB_CLOSE
        if not job or not kernel32.SetInformationJobObject(
            job, EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            log.warning("Couldn't set up automatic model shutdown")
            return
        _job = job
    if not kernel32.AssignProcessToJobObject(_job, wintypes.HANDLE(process._handle)):
        log.warning("Couldn't tie the model server to the backend")


@dataclass
class Reading:
    text: str
    tokens: list[tuple[str, float]] = field(default_factory=list)


class ModelClient(Protocol):
    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 1200,
        temperature: float = 0.4,
        schema: dict | None = None,
        role: str = "chat",
    ) -> str: ...

    def chat_turn(self, messages: list[dict], tools: list[dict]) -> dict: ...

    def read_image(self, reader: str, image: Path) -> Reading: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class ModelServer:
    """One llama-server process. Starting a different model stops the current one."""

    def __init__(self, settings: Settings, port: int) -> None:
        self.settings = settings
        self.port = port
        self.key = ensure_secret(settings.runtime_key_path)
        self.loaded: str | None = None
        self._process: subprocess.Popen | None = None

    @property
    def url(self) -> str:
        return f"http://{self.settings.runtime.host}:{self.port}"

    def ensure(self, name: str, args: list[str]) -> None:
        if self.loaded == name and self._process and self._process.poll() is None:
            return
        self.stop()
        runtime = self.settings.runtime
        command = [
            str(runtime.server), *args, *HARDENED_FLAGS,
            "--host", runtime.host,
            "--port", str(self.port),
            "--api-key-file", str(self.settings.runtime_key_path),
        ]  # fmt: skip
        log.info("Starting model %s", name)
        # Output is discarded because it can echo note text.
        self._process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        tie_to_this_process(self._process)
        self._wait_until_ready()
        self.loaded = name

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + self.settings.runtime.start_timeout_seconds
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                break
            try:
                if httpx.get(f"{self.url}/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        self.stop()
        raise ModelUnavailable("The local model couldn't start.")

    def post(self, path: str, body: dict) -> dict:
        try:
            response = httpx.post(
                f"{self.url}{path}",
                json=body,
                headers={"Authorization": f"Bearer {self.key}"},
                timeout=self.settings.runtime.request_timeout_seconds,
            )
            response.raise_for_status()
        except httpx.HTTPError as e:
            log.error("Model request failed: %s", type(e).__name__)
            raise ModelUnavailable("The local model didn't answer.") from e
        return response.json()

    def stop(self) -> None:
        if self._process and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None
        self.loaded = None


def preset_args(preset: ModelPreset) -> list[str]:
    args = ["-m", str(preset.path), "-ngl", str(preset.gpu_layers), "-c", str(preset.context)]
    args += ["-fa", "on", "--reasoning", "off"]
    if preset.mmproj:
        args += ["--mmproj", str(preset.mmproj)]
    return args


class LocalModels:
    """The real model client. All calls run on the job queue's single worker."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.gpu = ModelServer(settings, settings.runtime.chat_port)
        self.embedder = ModelServer(settings, settings.runtime.embed_port)

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 1200,
        temperature: float = 0.4,
        schema: dict | None = None,
        role: str = "chat",
    ) -> str:
        self.gpu.ensure(role, preset_args(getattr(self.settings.models, role)))
        body: dict = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}}
        return self.gpu.post("/v1/chat/completions", body)["choices"][0]["message"]["content"]

    def chat_turn(self, messages: list[dict], tools: list[dict]) -> dict:
        """One step of the agent loop. Returns the model's message, which may hold tool calls."""
        self.gpu.ensure("chat", preset_args(self.settings.models.chat))
        body = {"messages": messages, "tools": tools, "max_tokens": 1200, "temperature": 0.4}
        return self.gpu.post("/v1/chat/completions", body)["choices"][0]["message"]

    def read_image(self, reader: str, image: Path) -> Reading:
        preset: ModelPreset = getattr(self.settings.models, reader)
        self.gpu.ensure(reader, preset_args(preset))
        encoded = base64.b64encode(image.read_bytes()).decode("ascii")
        data_url = f"data:{MIME_TYPES[image.suffix.lower()]};base64,{encoded}"
        content = [
            {"type": "text", "text": preset.prompt},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]
        result = self.gpu.post(
            "/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": content}],
                "max_tokens": 2000,
                "temperature": 0,
                "logprobs": True,
            },
        )
        choice = result["choices"][0]
        tokens = [
            (t["token"], math.exp(t["logprob"])) for t in (choice.get("logprobs") or {}).get("content", [])
        ]
        return Reading(text=choice["message"]["content"].strip(), tokens=tokens)

    def embed(self, texts: list[str]) -> list[list[float]]:
        runtime = self.settings.runtime
        context = str(runtime.embed_context)
        self.embedder.ensure(
            "embeddings",
            [
                "-m", str(runtime.embed_model), "-ngl", "0", "-c", context, "-ub", context,
                "-t", str(runtime.embed_threads), "-np", "1", "--embeddings", "--pooling", "last",
            ],
        )  # fmt: skip
        result = self.embedder.post("/v1/embeddings", {"input": texts})
        return [item["embedding"] for item in sorted(result["data"], key=lambda d: d["index"])]

    def open_endpoint(self, role: str) -> tuple[str, str, str]:
        """Loads a model for a local tool, such as the web-search engine: its base URL, model id and key.
        The server stays on 127.0.0.1 and keeps its key."""
        self.gpu.ensure(role, preset_args(getattr(self.settings.models, role)))
        try:
            response = httpx.get(
                f"{self.gpu.url}/v1/models", headers={"Authorization": f"Bearer {self.gpu.key}"}, timeout=10
            )
            model = response.json()["data"][0]["id"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            raise ModelUnavailable("The local model didn't answer.") from e
        return f"{self.gpu.url}/v1", model, self.gpu.key

    def loaded_model(self) -> str | None:
        return self.gpu.loaded

    def release(self, name: str) -> None:
        """Stops a model once its job is done, if it's still loaded. The writer runs partly on the processor and holds
        about 5.5 GB of memory on a 16 GB PC; keeping it loaded between protocols starves everything else."""
        if self.gpu.loaded == name:
            self.gpu.stop()

    def close(self) -> None:
        self.gpu.stop()
        self.embedder.stop()
