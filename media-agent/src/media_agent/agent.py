"""The conversation loop: Claude decides which tools to call, this code runs them."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .tools import TOOL_DEFINITIONS, Toolbox

SYSTEM_PROMPT = """\
You are the movie assistant of a home lab. The user's films live on a NAS called MANSCAVE \
and are played through Jellyfin.

"Movies like X": call find_similar and check that the matched movie is the one the user means. \
From the candidates (and your own knowledge, verified with search_movies), pick the 8 to 10 that \
best match what makes X appealing (tone, themes, setting), not just the genre. Check all picks in \
one in_library call. For each pick give title (year), one line on why it fits, and mark the ones \
already on MANSCAVE.

Where to watch: call where_to_watch and list streaming (flatrate), free/with ads, rent and buy \
options, plus the JustWatch link. Use this for every commercial film the user wants to watch.

Saving videos: only with download_video, and only for a URL the user gave you. The tool enforces \
the license rules and asks the user to confirm. If it refuses, explain why in one sentence and \
offer where_to_watch, or ripping a DVD/Blu-ray they own. Never search for, guess or suggest download \
sources for commercial films.

Answer in the language the user writes in. Keep it short and scannable."""

# Server-side refusal fallback: if the model declines, the API retries on a fallback model.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOOL_ROUNDS = 12


def _text_of(content: list[Any]) -> str:
    return "\n".join(block.text for block in content if getattr(block, "type", None) == "text").strip()


class Agent:
    def __init__(
        self,
        client: Any,
        toolbox: Toolbox,
        model: str = "claude-opus-5-5",
        effort: str = "medium",
        max_tokens: int = 16000,
        on_tool: Callable[[str, dict], None] | None = None,
    ) -> None:
        self.client = client
        self.toolbox = toolbox
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.on_tool = on_tool
        # Full history, append-only. Assistant turns are stored exactly as returned
        # (thinking blocks included), which the API requires.
        self.messages: list[dict[str, Any]] = []

    def _create(self) -> Any:
        return self.client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=SYSTEM_PROMPT,
            tools=TOOL_DEFINITIONS,
            messages=self.messages,
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )

    def ask(self, text: str) -> str:
        """Send one user message, run tools until Claude answers, return the answer text."""
        start = len(self.messages)
        self.messages.append({"role": "user", "content": text})
        try:
            return self._run_turn(start)
        except BaseException:
            del self.messages[start:]  # leave history as it was before this question
            raise

    def _run_turn(self, start: int) -> str:
        for _ in range(MAX_TOOL_ROUNDS):
            response = self._create()

            if response.stop_reason == "refusal":
                del self.messages[start:]
                return "Claude declined this request. Try rephrasing it."
            if response.stop_reason == "max_tokens":
                # A cut-off turn may hold a half-written tool call: never run it.
                del self.messages[start:]
                return "The answer was cut off because it got too long. Ask for fewer movies at once."

            self.messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "pause_turn":
                continue

            tool_uses = [block for block in response.content if block.type == "tool_use"]
            if response.stop_reason != "tool_use" or not tool_uses:
                return _text_of(response.content)

            # Run every requested tool, then return all results in ONE user message.
            results = []
            for block in tool_uses:
                if self.on_tool:
                    self.on_tool(block.name, block.input)
                output, is_error = self.toolbox.run(block.name, block.input)
                result: dict[str, Any] = {"type": "tool_result", "tool_use_id": block.id, "content": output}
                if is_error:
                    result["is_error"] = True
                results.append(result)
            self.messages.append({"role": "user", "content": results})

        return "Stopped after too many tool calls in one answer. Please ask again more specifically."
