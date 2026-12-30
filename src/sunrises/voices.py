"""Voice files: packaged voices plus custom --voice-file voices."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from .config import Config
from .document import parse
from .rules import check

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib


class VoiceError(Exception):
    pass


@dataclass
class Voice:
    name: str
    instructions: str
    style_rules: list[str]
    examples: list[tuple[str, str]]


def available() -> list[str]:
    root = resources.files("sunrises").joinpath("voices")
    return sorted(p.name[:-5] for p in root.iterdir() if p.name.endswith(".toml"))


def _parse(data: dict, source: str) -> Voice:
    try:
        examples = [(e["before"], e["after"]) for e in data.get("examples", [])]
        return Voice(
            name=str(data.get("name", Path(source).stem)),
            instructions=str(data["instructions"]).strip(),
            style_rules=[str(r) for r in data.get("style_rules", [])],
            examples=examples,
        )
    except (KeyError, TypeError) as e:
        raise VoiceError(f"{source}: invalid voice file ({e})") from e


def load_voice(name: str = "hemingway", path: str | None = None) -> Voice:
    if path is not None:
        p = Path(path)
        try:
            data = tomllib.loads(p.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as e:
            raise VoiceError(f"{path}: {e}") from e
        return _parse(data, path)
    ref = resources.files("sunrises").joinpath("voices", f"{name}.toml")
    if not ref.is_file():
        raise VoiceError(f"unknown voice '{name}' (available: {', '.join(available())})")
    return _parse(tomllib.loads(ref.read_text(encoding="utf-8")), name)


PRESERVE = """
Preservation rules:
- Copy every fenced and indented code block exactly, including its contents.
- Copy every inline code span exactly.
- Copy every URL and link target exactly, and keep every link.
- Keep every number exactly as written.
- Keep the same headings, in the same order and at the same levels, with the same text.
- Keep YAML front matter unchanged.
- Return only the rewritten Markdown, with no preamble and no surrounding code fence.
- The result must not contain the phrases or constructions that sunrises check flags.
"""


def build_prompt(text: str, voice: Voice, config: Config | None = None) -> str:
    parts = [f"Voice: {voice.name}", "", voice.instructions, "", "Style rules:"]
    parts += [f"- {r}" for r in voice.style_rules]
    if voice.examples:
        parts += ["", "Examples:"]
        for before, after in voice.examples:
            parts += [f"Before: {before}", f"After: {after}", ""]
        parts.pop()
    preserve = PRESERVE.strip()
    shas = [f for f in check(parse(text), config or Config()) if f.rule == "sha"]
    if shas:
        names = ", ".join(dict.fromkeys(text[f.start : f.end] for f in shas))
        preserve += f"\n- Remove these raw git commit SHAs from the prose: {names}."
    parts += ["", preserve, "", "Markdown to rewrite:", "", text.rstrip("\n")]
    return "\n".join(parts) + "\n"
