"""Find prose in Markdown and map it back to source positions."""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field

from markdown_it import MarkdownIt

_MD = MarkdownIt("commonmark").enable("table")
_SKIP_BLOCKS = {"fence", "code_block", "html_block"}
_AUTOLINK = re.compile(r"<[A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\s]*>|<[^<>\s@]+@[^<>\s@]+>")
_HTML = re.compile(
    r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>"
    r"|<!--.*?-->"
    r"|<[?!][^<>]*>",
    re.S,
)
_BARE_URL = re.compile(r"(?:https?://|www\.)[^\s<>]+", re.I)
_ITEM_START = re.compile(r"(?:[ \t]*>)*[ \t]*(?:[-*+]|\d{1,9}[.)])?[ \t]*")
_ESCAPABLE = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")


@dataclass
class Block:
    """One inline container: a paragraph, heading, or table row."""

    kind: str  # "paragraph", "heading", or "table"
    start: int
    end: int
    level: int = 0
    spans: list[tuple[int, int]] = field(default_factory=list)  # prose ranges
    labels: list[tuple[int, int]] = field(default_factory=list)  # link text ranges
    code: list[tuple[int, int]] = field(default_factory=list)  # inline code ranges


@dataclass
class Document:
    text: str
    blocks: list[Block]
    code_blocks: list[str]
    headings: list[int]
    lists: list[list[int]]  # offsets of the first content char of each item
    line_starts: list[int]
    heading_texts: list[str] = field(default_factory=list)

    def line_col(self, offset: int) -> tuple[int, int]:
        line = bisect_right(self.line_starts, offset) - 1
        return line + 1, offset - self.line_starts[line] + 1

    def prose_words(self) -> int:
        n = 0
        for b in self.blocks:
            for s, e in b.spans:
                n += len(re.findall(r"[A-Za-z0-9]+(?:['\u2019-][A-Za-z0-9]+)*", self.text[s:e]))
        return n


def _front_matter_end(text: str) -> int:
    if not (text.startswith("---\n") or text.startswith("---\r\n")):
        return 0
    pos = text.index("\n") + 1
    while pos < len(text):
        nl = text.find("\n", pos)
        line_end = len(text) if nl == -1 else nl
        if text[pos:line_end].rstrip() in ("---", "..."):
            return len(text) if nl == -1 else nl + 1
        if nl == -1:
            break
        pos = nl + 1
    return 0


def _line_offsets(text: str) -> list[int]:
    starts = [0]
    for m in re.finditer("\n", text):
        starts.append(m.end())
    if starts[-1] != len(text):
        starts.append(len(text))
    return starts


def _match_bracket(text: str, i: int, end: int) -> int:
    """i points at '['. Return index of the matching ']' or -1."""
    depth = 0
    while i < end:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "`":
            close = _code_span_end(text, i, end)
            if close != -1:
                i = close
                continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _code_span_end(text: str, i: int, end: int) -> int:
    """i points at a backtick run. Return index after the closing run, or -1."""
    n = 0
    while i + n < end and text[i + n] == "`":
        n += 1
    j = i + n
    while j < end:
        if text[j] == "`":
            k = j
            while k < end and text[k] == "`":
                k += 1
            if k - j == n:
                return k
            j = k
        else:
            j += 1
    return -1


def _link_dest_end(text: str, i: int, end: int) -> int:
    """i points just after ']('. Return index after the closing ')', or -1."""
    depth = 1
    while i < end:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "<":
            j = text.find(">", i, end)
            if j != -1:
                i = j + 1
                continue
        if c in "\"'":
            j = text.find(c, i + 1, end)
            if j != -1:
                i = j + 1
                continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        elif c == "\n" and text.startswith("\n\n", i):
            return -1
        i += 1
    return -1


class _Scanner:
    def __init__(self, text: str, block: Block):
        self.t = text
        self.b = block

    def prose(self, s: int, e: int) -> None:
        if e > s:
            spans = self.b.spans
            if spans and spans[-1][1] == s:
                spans[-1] = (spans[-1][0], e)
            else:
                spans.append((s, e))

    def scan(self, i: int, end: int) -> None:
        t = self.t
        run = i
        while i < end:
            c = t[i]
            nxt = None  # (skip_to, resume_scan_from) for a skipped construct
            if c == "\\" and i + 1 < end and t[i + 1] in _ESCAPABLE:
                self.prose(run, i)
                self.prose(i + 1, i + 2)
                i += 2
                run = i
                continue
            if c == "`":
                close = _code_span_end(t, i, end)
                if close != -1:
                    n = len(t[i:end]) - len(t[i:end].lstrip("`"))
                    self.b.code.append((i + n, close - n))
                    nxt = close
            elif c == "<":
                m = _AUTOLINK.match(t, i, end) or _HTML.match(t, i, end)
                if m:
                    nxt = m.end()
            elif c == "!" and t.startswith("![", i):
                close = _match_bracket(t, i + 1, end)
                if close != -1:
                    nxt = self._after_label(close, end)
            elif c == "[":
                close = _match_bracket(t, i, end)
                if close != -1:
                    after = self._after_label(close, end)
                    self.prose(run, i)
                    self.scan(i + 1, close)  # link text is prose
                    if after != close + 1:
                        self.b.labels.append((i + 1, close))
                    i = after
                    run = i
                    continue
            elif c in "hwHW" and (i == 0 or not (t[i - 1].isalnum() or t[i - 1] in "/_")):
                m = _BARE_URL.match(t, i, end)
                if m:
                    nxt = m.end()
                    while nxt > i and t[nxt - 1] in ".,;:!?\"'":
                        nxt -= 1
            if nxt is not None:
                self.prose(run, i)
                i = nxt
                run = i
                continue
            i += 1
        self.prose(run, end)

    def _after_label(self, close: int, end: int) -> int:
        t = self.t
        j = close + 1
        if j < end and t[j] == "(":
            dest = _link_dest_end(t, j + 1, end)
            if dest != -1:
                return dest
        if j < end and t[j] == "[":
            k = t.find("]", j + 1, end)
            if k != -1:
                return k + 1
        return j


def parse(text: str) -> Document:
    starts = _line_offsets(text)
    fm_end = _front_matter_end(text)
    masked = re.sub(r"[^\n]", " ", text[:fm_end]) + text[fm_end:]
    tokens = _MD.parse(masked)

    blocks: list[Block] = []
    code_blocks: list[str] = []
    headings: list[int] = []
    heading_texts: list[str] = []
    lists: list[list[int]] = []
    stack: list[tuple[str, list[int]]] = []
    kind = "paragraph"
    level = 0
    in_item = False
    seen_rows: set[tuple[int, int]] = set()

    for i, tok in enumerate(tokens):
        if tok.type in _SKIP_BLOCKS:
            code_blocks.append(tok.content)
        elif tok.type in ("bullet_list_open", "ordered_list_open"):
            stack.append((tok.type, []))
        elif tok.type in ("bullet_list_close", "ordered_list_close"):
            lists.append(stack.pop()[1])
        elif tok.type == "list_item_open":
            in_item = True
        elif tok.type == "heading_open":
            kind, level = "heading", int(tok.tag[1])
            headings.append(level)
            heading_texts.append(tokens[i + 1].content.strip())
        elif tok.type == "paragraph_open":
            kind = "paragraph"
        elif tok.type == "inline" and tok.map:
            if kind == "cell":
                row = (tok.map[0], tok.map[1])
                if row in seen_rows:
                    continue
                seen_rows.add(row)
            bkind = "table" if tok.level and kind == "cell" else kind
            s, e = starts[tok.map[0]], starts[min(tok.map[1], len(starts) - 1)]
            while e > s and text[e - 1] == "\n":
                e -= 1
            block = Block(bkind, s, e, level if bkind == "heading" else 0)
            _Scanner(text, block).scan(s, e)
            blocks.append(block)
            if in_item and stack:
                line_end = text.find("\n", s, e)
                m = _ITEM_START.match(text, s, e if line_end == -1 else line_end)
                first = m.end() if m else s
                stack[-1][1].append(first)
                in_item = False
            kind = "paragraph"
        elif tok.type in ("th_open", "td_open"):
            kind = "cell"

    return Document(text, blocks, code_blocks, headings, lists, starts, heading_texts)
