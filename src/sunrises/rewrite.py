"""Model-backed rewrite and the deterministic preservation guard."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter

from .config import Config
from .document import _front_matter_end, parse
from .rules import check
from .voices import Voice, build_prompt

PHRASE_RULES = {"sha", "banned", "contrast", "filler"}
DEFAULT_BASE_URL = "https://api.openai.com/v1"


class ModelError(Exception):
    pass


class TruncatedReply(ModelError):
    def __init__(self, message: str, content: str = ""):
        super().__init__(message)
        self.content = content


def _urls(text: str) -> Counter[str]:
    urls: Counter[str] = Counter()
    for m in re.finditer(r"!?\[[^\]\n]*\]\(\s*<?([^\s)>]+)", text):
        urls[m.group(1)] += 1
    for m in re.finditer(r"<(https?://[^<>\s]+)>", text):
        urls[m.group(1)] += 1
    for m in re.finditer(r"(?<![(\[<])\bhttps?://[^\s<>)\]]+", text):
        urls[m.group().rstrip(".,;:!?")] += 1
    for m in re.finditer(r"^ {0,3}\[[^\]]+\]:\s*(\S+)", text, re.M):
        urls[m.group(1)] += 1
    return urls


def _inline_code(doc) -> Counter[str]:
    return Counter(doc.text[s:e].strip() for b in doc.blocks for s, e in b.code)


def _numbers(text: str, doc, config: Config) -> Counter[str]:
    # Raw commit SHAs in prose are removed by a rewrite; ignore their digits.
    chars = list(text)
    for f in check(doc, config):
        if f.rule == "sha":
            chars[f.start : f.end] = " " * (f.end - f.start)
    return Counter(re.findall(r"\d+(?:\.\d+)*", "".join(chars)))


def guard(original: str, rewritten: str, config: Config) -> list[str]:
    """Return reasons the rewrite is unacceptable. Empty means it passed."""
    a, b = parse(original), parse(rewritten)
    reasons = []
    if original.strip() and not rewritten.strip():
        return ["empty rewrite"]
    if Counter(a.code_blocks) != Counter(b.code_blocks):
        reasons.append("code blocks changed")
    if _inline_code(a) != _inline_code(b):
        reasons.append("inline code changed")
    if _urls(original) != _urls(rewritten):
        reasons.append("URLs or link targets changed")
    if _numbers(original, a, config) != _numbers(rewritten, b, config):
        reasons.append("numbers changed")
    if a.headings != b.headings:
        reasons.append("headings changed")
    for i, (before, after) in enumerate(zip(a.heading_texts, b.heading_texts, strict=False), 1):
        if before != after:
            reasons.append(f"heading {i} text changed: {before!r} -> {after!r}")
    fa, fb = _front_matter_end(original), _front_matter_end(rewritten)
    if original[:fa] != rewritten[:fb]:
        reasons.append("front matter changed")
    flagged = [f for f in check(b, config) if f.rule in PHRASE_RULES]
    for f in flagged:
        line, col = b.line_col(f.start)
        reasons.append(f"check finding at {line}:{col}: {f.rule} {f.message}")
    return reasons


_FENCE = re.compile(r"\x60\x60\x60(?:markdown|md)?\n(.*)\n\x60\x60\x60", re.S)


def strip_wrapper(text: str, original: str) -> str:
    """Remove a code fence the model wrapped around the whole answer."""
    t = text.strip("\n")
    m = _FENCE.fullmatch(t)
    if m and not original.lstrip().startswith("\x60\x60\x60"):
        return m.group(1) + "\n"
    return text


def call_model(
    prompt: str,
    feedback: str | None = None,
    model: str | None = None,
    timeout: float = 120.0,
) -> str:
    model = model or os.environ.get("SUNRISES_MODEL")
    if not model:
        raise ModelError("no model: set SUNRISES_MODEL or pass --model")
    base = os.environ.get("SUNRISES_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    key = os.environ.get("SUNRISES_API_KEY") or os.environ.get("OPENAI_API_KEY")
    messages = [{"role": "user", "content": prompt}]
    if feedback:
        messages.append({"role": "user", "content": feedback})
    body = json.dumps({"model": model, "messages": messages, "temperature": 0}).encode()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(base + "/chat/completions", data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            message = choice.get("message")
            partial = message.get("content") if isinstance(message, dict) else None
            raise TruncatedReply(
                "model reply was truncated (finish_reason=length)",
                partial if isinstance(partial, str) else "",
            )
        content = choice["message"]["content"]
    except urllib.error.HTTPError as e:
        raise ModelError(f"model endpoint returned HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ModelError(f"model request failed: {e}") from e
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise ModelError(f"unexpected response from model endpoint: {e}") from e
    if not isinstance(content, str):
        raise ModelError("model returned no text")
    return content


def feedback_message(previous: str, reasons: list[str]) -> str:
    lines = ["The previous rewrite failed these checks:"]
    lines += [f"- {r}" for r in reasons]
    lines += ["", "Rewrite the original Markdown again and fix these problems.", "", previous]
    return "\n".join(lines)


def rewrite_with(original: str, voice: Voice, config: Config, generate) -> tuple[str | None, list]:
    """Call generate(prompt, feedback) up to twice. Returns (text or None, attempts)."""
    prompt = build_prompt(original, voice, config)
    attempts = []
    feedback = None
    for _ in range(2):
        try:
            raw = generate(prompt, feedback)
        except TruncatedReply as e:
            candidate = strip_wrapper(e.content, original)
            reasons = [str(e)]
        else:
            candidate = strip_wrapper(raw, original)
            reasons = guard(original, candidate, config)
        attempts.append(reasons)
        if not reasons:
            return candidate, attempts
        feedback = feedback_message(candidate, reasons)
    return None, attempts
