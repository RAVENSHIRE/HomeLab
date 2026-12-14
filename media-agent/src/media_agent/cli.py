"""Command line: `media-agent` (chat) or `media-agent "movies like Get Rich or Die Tryin'"` (one question)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import anthropic

from .agent import Agent
from .config import ConfigError, Settings
from .downloader import Downloader
from .tmdb import TMDB
from .tools import Toolbox

YES = {"y", "yes", "j", "ja"}


def ask_yes_no(question: str) -> bool:
    print(f"\n{question}")
    try:
        return input("Save it? [y/N] ").strip().lower() in YES
    except EOFError:
        return False


def show_tool(name: str, tool_input: dict) -> None:
    detail = tool_input.get("title") or tool_input.get("query") or tool_input.get("url") or ""
    if name == "in_library":
        detail = f"{len(tool_input.get('movies') or [])} movies"
    elif name == "where_to_watch":
        detail = f"tmdb {tool_input.get('tmdb_id')} {tool_input.get('region') or ''}".strip()
    print(f"  · {name} {detail}", file=sys.stderr)


def answer(agent: Agent, question: str) -> int:
    try:
        print(agent.ask(question))
        return 0
    except anthropic.AuthenticationError:
        print("Claude API: key missing or invalid. Set ANTHROPIC_API_KEY.", file=sys.stderr)
    except anthropic.RateLimitError:
        print("Claude API: rate limit reached. Wait a minute and try again.", file=sys.stderr)
    except anthropic.APIStatusError as err:
        print(f"Claude API error {err.status_code}: {err.message}", file=sys.stderr)
    except anthropic.APIConnectionError:
        print("Cannot reach the Claude API. Check the LXC's internet connection.", file=sys.stderr)
    except TypeError as err:
        # The SDK raises TypeError when it finds no credentials at all.
        if "authentication" not in str(err):
            raise
        print("Claude API: no key configured. Set ANTHROPIC_API_KEY in /etc/media-agent.env.", file=sys.stderr)
    return 1


def build_agent(settings: Settings, auto_yes: bool) -> Agent:
    tmdb = TMDB(settings.tmdb_read_token, settings.tmdb_api_key, settings.tmdb_language)
    downloader = Downloader(
        movies_dir=settings.movies_dir,
        videos_dir=settings.videos_dir,
        temp_dir=settings.temp_dir,
        allowed_domains=settings.allowed_domains,
        allowed_channels=settings.allowed_channels,
        confirm=(lambda _q: True) if auto_yes else ask_yes_no,
    )
    return Agent(
        anthropic.Anthropic(),
        Toolbox(settings, tmdb, downloader),
        model=settings.model,
        effort=settings.effort,
        on_tool=show_tool,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="media-agent", description="Movie assistant for the home lab.")
    parser.add_argument("question", nargs="*", help="Ask one question and exit. Without it: interactive chat.")
    parser.add_argument("--yes", action="store_true", help="Download without asking (license rules still apply).")
    parser.add_argument(
        "--env-file", type=Path,
        help="Config file (default: ./.env, ~/.config/media-agent.env, /etc/media-agent.env).",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Log tool calls and HTTP details.")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    try:
        settings = Settings.from_env(args.env_file)
        agent = build_agent(settings, args.yes)
    except (ConfigError, anthropic.AnthropicError) as err:
        print(f"Setup error: {err}", file=sys.stderr)
        return 2

    if args.question:
        return answer(agent, " ".join(args.question))

    print("Movie assistant. Try: movies like Get Rich or Die Tryin'   (Ctrl-D or 'exit' to quit)")
    while True:
        try:
            question = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if question.lower() in {"exit", "quit", "q"}:
            return 0
        if question:
            try:
                answer(agent, question)
            except KeyboardInterrupt:
                print("\n(cancelled)", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
