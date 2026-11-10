"""Loads settings from config\\app.toml. Shared by the backend, API and CLI."""

import os
import tomllib
from pathlib import Path

from pydantic import BaseModel

LOCALHOST = "127.0.0.1"
DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


class ConfigError(RuntimeError):
    """The settings are missing or unsafe, so nothing should start."""


class Environment(BaseModel):
    data_root: Path
    secrets_dir: str
    hardening_passed: bool


class ApiSettings(BaseModel):
    host: str
    port: int


class RuntimeSettings(BaseModel):
    server: Path
    host: str
    chat_port: int
    embed_port: int
    embed_model: Path
    embed_context: int
    embed_threads: int
    start_timeout_seconds: int
    request_timeout_seconds: int


class ModelPreset(BaseModel):
    path: Path
    mmproj: Path | None = None
    prompt: str = ""
    gpu_layers: int = 99
    context: int = 8192


class Models(BaseModel):
    chat: ModelPreset
    writer: ModelPreset
    first_reader: ModelPreset
    second_reader: ModelPreset


class PipelineSettings(BaseModel):
    watch_inbox: bool
    watch_seconds: int
    stable_seconds: int
    image_extensions: list[str]
    low_probability: float
    word_list: Path


class LibrarySettings(BaseModel):
    book_extensions: list[str]
    chunk_chars: int
    min_chars_per_page: int
    embedding_dimensions: int
    embed_batch: int
    top_k: int
    candidates: int
    coverage_min_share: float
    min_focus: float = 0.0  # a page holding less of the question's subject than this is left out
    low_value_titles: list[str] = []  # patterns for page titles ranked last: agendas, podcasts, gardening
    query_instruction: str


class TermSettings(BaseModel):
    framing: set[str] = set()
    framing_weight: float = 1.0
    spellings: dict[str, list[str]] = {}
    small_talk: set[str] = set()  # a message made only of these words is a greeting, not a question
    small_talk_reply: str = ""


class FunctionalRange(BaseModel):
    """Her optimal range for one marker, read beside the lab's own reference range."""

    name: str
    aliases: list[str]
    units: list[str]
    low: float
    high: float


class ResearchSettings(BaseModel):
    max_query_words: int
    results_per_source: int
    timeout_seconds: int
    user_agent: str


class AgentSettings(BaseModel):
    max_steps: int


class SiteIndexSettings(BaseModel):
    max_posts_per_site: int
    per_page: int
    delay_seconds: float
    workers: int
    results: int


class ProtocolSection(BaseModel):
    heading: str
    ask: str
    # How the section reads: "prose" (a short paragraph), "steps" (numbered), "list", or "table" (named points as
    # rows: herbs, markers, cautions).
    layout: str = "list"
    style: str = ""  # how this section's points are written, added to the section prompt
    columns: list[str] = []  # a table's column names: the name, then what it says, then any Target, Dose or Watch out
    dose_check: bool = True  # False where numbers are lab ranges, not doses


class ProtocolSettings(BaseModel):
    refresh_days: int
    searches: list[str]
    sections: list[ProtocolSection]

    def table_sections(self) -> set[str]:
        return {s.heading for s in self.sections if s.layout == "table"} | LEGACY_TABLES

    def by_heading(self) -> dict[str, "ProtocolSection"]:
        return {s.heading: s for s in self.sections}


# Sections of protocols written before November 2026's layout, still shown as tables.
LEGACY_TABLES = {"Labs and markers", "Herbs and supplements", "Safety and interactions"}


class WebSearchSettings(BaseModel):
    """The developer's web-search engine, run as a separate process. See core\\research\\websearch.py."""

    script: Path
    # The engine's search backend: auto, bing, ddg, brave, tavily or searxng. DuckDuckGo is the app's default
    # because Bing's RSS returned unrelated pages for several multi-word health questions.
    backend: str = "auto"
    fallbacks: list[str] = []  # tried in order when the main backend fails or finds nothing; "auto" isn't added
    search_seconds: int = 60
    fetch_seconds: int = 60
    ask_seconds: dict[str, int] = {"quick": 90, "standard": 240, "deep": 420}
    doctor_seconds: int = 180
    blog_seconds: int = 120
    blog_max_posts: int = 500
    page_chars: int = 60000
    shelve_chars: int = 4000
    # A chat question searched on the web: bounded rounds, then it says plainly what it couldn't settle.
    chat_rounds: int = 2
    chat_seconds: int = 75  # no further round starts after this long
    chat_limit_seconds: int = 150  # no further search or page read starts after this long
    chat_queries: int = 3
    chat_pages: int = 4
    chat_fetch_chars: int = 30000  # how much of a page is read before its best parts are picked
    chat_page_chars: int = 5000
    chat_context_chars: int = 20000
    chat_answer_tokens: int = 1400
    chat_expand_chars: int = 16000
    chat_expand_tokens: int = 1800


class Source(BaseModel):
    label: str
    host: str
    shelf: str
    evidence: str
    category: str = "research"


class Settings(BaseModel):
    env_name: str
    config_dir: Path
    environment: Environment
    api: ApiSettings
    runtime: RuntimeSettings
    models: Models
    pipeline: PipelineSettings
    library: LibrarySettings
    research: ResearchSettings
    site_index: SiteIndexSettings
    agent: AgentSettings
    protocols: ProtocolSettings
    websearch: WebSearchSettings
    practitioner_name: str = ""  # the name the app greets her by
    prompt_variants: dict[str, str] = {}  # for the evaluation, such as {"system": "variants/system-v2"}

    @property
    def data_root(self) -> Path:
        return self.environment.data_root

    @property
    def inbox(self) -> Path:
        return self.data_root / "inbox"

    @property
    def notes_dir(self) -> Path:
        return self.data_root / "patient-notes"

    @property
    def books_dir(self) -> Path:
        return self.data_root / "books"

    @property
    def index_path(self) -> Path:
        return self.data_root / "index" / "library.sqlite"

    @property
    def logs_dir(self) -> Path:
        return self.data_root / "logs"

    @property
    def protocols_dir(self) -> Path:
        return self.data_root / "protocols"

    @property
    def chat_drafts_dir(self) -> Path:
        """Protocol drafts made from a chat. Inside patient-notes, because a chat can name a client."""
        return self.notes_dir / ".drafts"

    @property
    def labs_dir(self) -> Path:
        """Inside patient-notes, so labs inherit its lock."""
        return self.notes_dir / ".labs"

    @property
    def memory_path(self) -> Path:
        """Inside patient-notes, because a correction may mention a case."""
        return self.notes_dir / ".memory" / "corrections.sqlite"

    @property
    def chats_path(self) -> Path:
        """Inside patient-notes, because a question may mention a client."""
        return self.notes_dir / ".chats" / "chats.sqlite"

    @property
    def site_index_path(self) -> Path:
        return self.data_root / "index" / "sites.sqlite"

    @property
    def research_path(self) -> Path:
        return self.data_root / "index" / "research.sqlite"

    @property
    def research_log(self) -> Path:
        return self.logs_dir / "research.log"

    @property
    def secrets_dir(self) -> Path:
        return self.data_root / self.environment.secrets_dir

    def sources(self) -> dict[str, Source]:
        data = _read_toml(self.config_dir / "sources.toml")
        return {name: Source(**entry) for name, entry in data["sources"].items()}

    def evidence_labels(self) -> dict[str, str]:
        return dict(_read_toml(self.config_dir / "sources.toml")["labels"])

    def site_directory(self) -> dict:
        return _read_toml(self.config_dir / "sites.toml")

    def terms(self) -> "TermSettings":
        """How question words are matched and weighed, from config\\terms.toml."""
        data = _read_toml(self.config_dir / "terms.toml")
        spellings: dict[str, list[str]] = {}
        for group in data["spellings"]:
            for word in group:
                spellings[word] = [w for w in group if w != word]
        return TermSettings(
            framing=set(data["framing"]), framing_weight=data["framing_weight"], spellings=spellings,
            small_talk=set(data.get("small_talk", [])), small_talk_reply=data.get("small_talk_reply", ""),
        )  # fmt: skip

    def products(self) -> list[str]:
        """Brand and shop product names to flag in protocols, from config\\products.toml. Missing file, none."""
        path = self.config_dir / "products.toml"
        return list(_read_toml(path).get("names", [])) if path.exists() else []

    def functional_ranges(self) -> list["FunctionalRange"]:
        """Her functional ranges for lab markers, from config\\functional_ranges.toml. Missing file, no ranges."""
        path = self.config_dir / "functional_ranges.toml"
        if not path.exists():
            return []
        return [FunctionalRange(**m) for m in _read_toml(path).get("marker", [])]

    def library_topics(self) -> dict:
        """The topics "Build the library" researches, from config\\library_topics.toml. Missing file, none."""
        path = self.config_dir / "library_topics.toml"
        return _read_toml(path) if path.exists() else {}

    def reference(self) -> tuple[list[dict], str]:
        """The starter reference's entries and the label answers show for it, from config\\reference.toml."""
        path = self.config_dir / "reference.toml"
        if not path.exists():
            return [], ""
        data = _read_toml(path)
        return list(data.get("entry", [])), str(data.get("label", "Reference"))

    def herb_cautions(self) -> list[dict]:
        """Standard cautions for common herbs, from config\\herb_cautions.toml. Missing file, none."""
        path = self.config_dir / "herb_cautions.toml"
        return list(_read_toml(path).get("herb", [])) if path.exists() else []

    @property
    def source_prefs_path(self) -> Path:
        return self.data_root / "index" / "source-prefs.json"

    @property
    def search_keys_path(self) -> Path:
        return self.secrets_dir / "search-keys.toml"

    @property
    def api_token_path(self) -> Path:
        return self.secrets_dir / "api-token"

    @property
    def runtime_key_path(self) -> Path:
        return self.secrets_dir / "runtime-key"

    def prompt(self, name: str) -> str:
        file = self.prompt_variants.get(name, name)
        return (self.config_dir / "prompts" / f"{file}.md").read_text(encoding="utf-8").strip()

    def categories(self) -> list[str]:
        data = _read_toml(self.config_dir / "categories.toml")
        if self.env_name != "dev" and data.get("status") != "final":
            raise ConfigError("Her note categories haven't been set yet.")
        return list(data["categories"])


def _read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except OSError as e:
        raise ConfigError(f"Can't read the settings file {path.name}.") from e


def load_settings(env_name: str | None = None, config_dir: Path | None = None) -> Settings:
    """Loads settings for one environment. There is no default environment, on purpose."""
    env_name = env_name or os.environ.get("MOMLLM_ENV")
    if not env_name:
        raise ConfigError("MOMLLM_ENV isn't set. Use 'dev' for fake data.")

    config_dir = config_dir or DEFAULT_CONFIG_DIR
    data = _read_toml(config_dir / "app.toml")
    environments = data.pop("environments")
    if env_name not in environments:
        raise ConfigError(f"Unknown environment '{env_name}'.")

    settings = Settings(
        env_name=env_name, config_dir=config_dir, environment=environments[env_name], **data
    )
    if settings.api.host != LOCALHOST or settings.runtime.host != LOCALHOST:
        raise ConfigError("Every service must bind to 127.0.0.1.")
    return settings
