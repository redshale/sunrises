"""Mechanical fixes: remove bare SHAs and filler phrases."""

from __future__ import annotations

import re

from .config import Config
from .document import parse
from .rules import FIXABLE, Finding, check

_TRAIL = re.compile(r"[ \t]*(?:[.!?,;:]|\u2026)?")


def _expand(text: str, f: Finding) -> tuple[int, int, bool]:
    """Widen a finding to the range fix removes. Returns (start, end, whole_sentence)."""
    s, e = f.start, f.end
    if f.rule == "sha":
        i, j = s, e
        while i > 0 and text[i - 1] == " ":
            i -= 1
        while j < len(text) and text[j] == " ":
            j += 1
        if i > 0 and text[i - 1] == "(" and j < len(text) and text[j] == ")":
            s, e = i - 1, j + 1
            if s > 0 and text[s - 1] == " ":
                s -= 1
        return s, e, False
    # filler: swallow trailing punctuation and a following space
    m = _TRAIL.match(text, e)
    e = m.end()
    if e < len(text) and text[e] == " ":
        e += 1
    if s > 0 and text[s - 1] == " " and (e >= len(text) or text[e] in "\n"):
        s -= 1
    return s, e, True


_MARKER = re.compile(r"[ \t>]*(?:[-*+]|\d{1,9}[.)])[ \t]*(?:\[[ xX]\][ \t]+)?")


def _sentence_start(text: str, s: int) -> bool:
    i = s
    while i > 0 and text[i - 1] in " \t":
        i -= 1
    if i == 0 or text[i - 1] in "\n.!?:\"')]>":
        return True
    line_start = text.rfind("\n", 0, i) + 1
    return bool(_MARKER.fullmatch(text[line_start:i]))


def fix_text(text: str, config: Config) -> tuple[str, list[Finding]]:
    """Return fixed text and the findings that remain after fixing."""
    doc = parse(text)
    findings = check(doc, config)
    labels = [r for b in doc.blocks for r in b.labels]
    edits = []
    for f in findings:
        if any(a <= f.start < b for a, b in labels):
            continue  # link text stays as written
        if f.rule in FIXABLE and f.rule in config.enabled():
            s, e, _ = _expand(text, f)
            edits.append((s, e, _sentence_start(text, f.start)))
    edits.sort()
    merged: list[tuple[int, int, bool]] = []
    for s, e, at_start in edits:
        if merged and s < merged[-1][1]:
            ps, pe, pa = merged[-1]
            merged[-1] = (ps, max(pe, e), pa)
        else:
            merged.append((s, e, at_start))
    out = text
    for s, e, at_start in reversed(merged):
        rest = out[e:]
        if at_start:
            k = 0
            while k < len(rest) and rest[k] in " \t":
                k += 1
            if k < len(rest) and rest[k].islower():
                rest = rest[:k] + rest[k].upper() + rest[k + 1 :]
            if s > 0 and out[s - 1] == " " and (not rest or rest[0] == "\n"):
                s -= 1
        left = out[:s]
        if rest[:1] == " " and (not left or left[-1] in " \t\n(["):
            rest = rest[1:]
        if left[-1:] == " " and rest[:1] in ("", "\n", ".", ",", ";", ":", "!", "?", ")"):
            left = left[:-1]
        out = left + rest
    remaining = check(parse(out), config)
    return out, remaining
