"""The agent loop: the model calls tools until the work is done, within a step limit."""

from momllm.core.llm import ModelClient
from momllm.core.tools import LocalTools

WRAP_UP = "Stop calling tools and give your final answer now, using what you have."


class Agent:
    def __init__(self, models: ModelClient, max_steps: int) -> None:
        self.models = models
        self.max_steps = max_steps

    def run(self, messages: list[dict], tools: LocalTools) -> str:
        for _ in range(self.max_steps):
            message = self.models.chat_turn(messages, tools.schemas())
            calls = message.get("tool_calls") or []
            if not calls:
                return message.get("content") or ""
            messages.append(message)
            for call in calls:
                function = call["function"]
                result = tools.call(function["name"], function.get("arguments", "{}"))
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result})
        return self.models.chat([*messages, {"role": "user", "content": WRAP_UP}])
