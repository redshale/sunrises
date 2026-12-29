"""Lint rules. Each rule yields (start, end, message) offsets into the source."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass

from .config import Config
from .document import Document

RULES = {
    "sha": "raw git commit SHA",
    "banned": "banned AI-speak phrase",
    "contrast": "false-contrast construction",
    "filler": "filler or sycophantic opener or closer",
    "dash": "em-dash overuse in a paragraph",
    "backticks": "too many inline code spans in one sentence",
    "triad": "rule-of-three list of adjectives or abstract nouns",
    "labels": "list whose bullets mostly start with a bold label",
}
FIXABLE = {"sha", "filler"}

IGNORECASE = re.I
_A = r"[\w'-]+"


def _verb(word: str, forms: str) -> str:
    return rf"\b{word}(?:{forms})\b"


# Words that are slop only in some uses. Each pattern is narrow on purpose.
_CONTEXT = [
    # seam: an interface or boundary
    (
        r"\bseams?\s+between\s+(?:the\s+)?(?:\w+\s+)?(?:modules?|layers?|components?|services?|systems?|abstractions?|packages?|interfaces?|apis?|crates?|libraries)\b",
        IGNORECASE,
    ),
    (r"\b(?:api|module|service|integration|abstraction|clean|clear)\s+seams?\b", IGNORECASE),
    # landed / shipped: delivered, merged, released
    (
        r"\b(?:changes?|patch(?:es)?|commits?|prs?|pull requests?|fix(?:es)?|features?|"
        r"updates?|releases?|work|support|refactor\w*|implementation)\s+"
        r"(?:(?:has|have|had|was|were|is|are|finally|just|now|already)\s+){0,2}(?:landed|shipped)\b",
        IGNORECASE,
    ),
    (r"\b(?:landed|shipped)\s+(?:in|on)\s+(?:main|master|trunk)\b", IGNORECASE),
    (
        r"(?<!\bplane )(?<!\bflight )(?<!\bship )(?<!\brover )(?<!\bprobe )"
        r"\b(?:has|have|had)\s+(?:finally\s+|just\s+)?(?:landed|shipped)\b",
        IGNORECASE,
    ),
    (r"\bshipped\s+(?:in|with|as part of)\s+(?:v\d|version|the\s+(?:release|\d))", IGNORECASE),
    # tension: a tradeoff
    (
        r"\btensions?\s+between\s+(?:\w+\s+){0,2}?(?:speed|safety|performance|simplicity|flexibility|security|usability|control|correctness|readability|consistency|cost|quality|stability|complexity|expressiveness|convenience|power|freedom|privacy|features?)\b",
        IGNORECASE,
    ),
    (r"\b(?:inherent|underlying|central|fundamental|creative|core)\s+tensions?\b", IGNORECASE),
    # landscape: a field or market
    (
        r"\b(?:threat|competitive|regulatory|security|technology|tech|ai|digital|market|"
        r"current|evolving|changing|broader|modern)\s+landscape\b",
        IGNORECASE,
    ),
    (
        r"\blandscape\s+of\s+(?:\w+\s+)?(?:tools|tooling|options|solutions|software|frameworks|libraries|products|services|models|threats|possibilities|choices)\b",
        IGNORECASE,
    ),
    # ecosystem: a set of tools or packages
    (
        r"\b(?:python|javascript|rust|go|node|npm|java|ruby|package|plugin|developer|"
        r"software|tooling|open[- ]source|ai|ml|cloud|tech|broader|wider)\s+ecosystem\b",
        IGNORECASE,
    ),
    (
        r"\becosystem\s+of\s+(?:tools|packages|plugins|libraries|services|projects)\b",
        IGNORECASE,
    ),
    # comprehensive: marketing adjective
    (
        r"\bcomprehensive\s+(?:guide|overview|solution|approach|suite|documentation|"
        r"framework|understanding|set|improvement|list|review|analysis|support|toolkit|strategy)\b",
        IGNORECASE,
    ),
    # harness: verb meaning use
    (r"\bto\s+harness\b", IGNORECASE),
    (
        r"\bharness(?:es|ed|ing)?\s+(?:the|its|their|our|your|this|that|these|those)\b",
        IGNORECASE,
    ),
    (r"\bharnessing\b", IGNORECASE),
    # navigate: deal with complexity
    (
        r"\bnavigat(?:e|es|ed|ing)\s+(?:through\s+)?(?:the\s+|these\s+|those\s+|its\s+)?"
        r"(?:complex\w*|challeng\w*|landscape|nuances?|difficult\w*|intricac\w*|"
        r"maze|waters|uncertaint\w*|trade-?offs?)\b",
        IGNORECASE,
    ),
    # highlight / underscore: emphasize
    (
        r"\b(?:highlight|highlights|highlighted|underscore|underscores|underscored)\s+"
        r"(?:the\s+)?(?:importance|need|fact|role|value|significance|point)\b",
        IGNORECASE,
    ),
    (r"\b(?:this|which|that)\s+(?:highlights|underscores)\b", IGNORECASE),
    # unlock / elevate: marketing verbs
    (
        r"\bunlock(?:s|ing)?\s+(?:the\s+|your\s+|its\s+|their\s+|new\s+)*"
        r"(?:potential|power|value|insights?|possibilities|opportunit(?:y|ies)|growth|creativity|"
        r"secrets?|full|new|hidden|next level)\b",
        IGNORECASE,
    ),
    (
        r"\belevat(?:e|es|ing)\s+(?:the\s+|your\s+|our\s+)?(?:\w+\s+)?"
        r"(?:experience|brand|game|workflow|productivity|storytelling|business|skills|potential)\b",
        IGNORECASE,
    ),
    # leverage: verb meaning use
    (r"\bto\s+leverage\b", IGNORECASE),
    (
        r"\bleverag(?:es|ed|ing)\s+(?:the|its|their|our|your|this|that|these|those|a|an)\b",
        IGNORECASE,
    ),
    (r"\bleverages\s+(?!ratios?\b)\w+", IGNORECASE),
    (r"\bleveraging\b", IGNORECASE),
    (r"\bleverage\s+(?:the|its|their|our|your|this|that|these|those|existing)\b", IGNORECASE),
]

# Words that are slop in any prose use.
_PLAIN = [
    r"\bdelv(?:e|es|ed|ing)\b",
    r"\bseamless(?:ly)?\b",
    r"\bload[- ]bearing\b",
    r"\btapestry\b",
    r"\brealm\b",
    r"\brobust(?:ly|ness)?\b",
    r"\bholistic(?:ally)?\b",
    r"\b(?:showcases|showcasing|showcased|to showcase)\b",
    r"\bshowcase\s+(?:the|our|your|its|their)\b",
    r"\bgame[- ]chang(?:er|ers|ing)\b",
    r"\bin today['\u2019]s fast-paced\b",
    r"\b(?:it['\u2019]s|it is) worth noting\b",
]

BANNED = [(p, IGNORECASE) for p in _PLAIN] + _CONTEXT

_NOT_JUST = r"(?:not|isn['\u2019]t|aren['\u2019]t|wasn['\u2019]t|weren['\u2019]t)\s+(?:just|merely|simply|only)"
CONTRAST = [
    rf"(?:(?<=^)|(?<=[.!?;:]\s)|(?<=[.!?;:])|(?<=\n)|\b(?:is|are|was|were|be|been|'\u2019s)\s+)"
    rf"not\s+(?:just\s+|merely\s+|simply\s+|only\s+)?{_A}(?:\s+{_A}){{0,8}}?,\s+but\b",
    rf"\b{_NOT_JUST}\s+{_A}(?:\s+{_A}){{0,8}}?[,;]?\s+(?:it['\u2019]s|it is|they['\u2019]re|"
    rf"they are|but)\b",
    r"\bnot\s+only\b[^.!?\n]{1,120}?\bbut\s+(?:also\b)?",
    rf"\b(?:it['\u2019]s|it is|this is|that['\u2019]s|that is)\s+not\s+(?:about\s+)?{_A}"
    rf"(?:\s+{_A}){{0,8}}?[,;]\s+(?:it['\u2019]s|it is|this is|that['\u2019]s)\b",
]

# Filler phrases. Each is removed by fix together with trailing punctuation.
FILLER = [
    r"\bin summary\b",
    r"\bin conclusion\b",
    r"\blet['\u2019]s dive in\b",
    r"\blet['\u2019]s break it down\b",
    r"\bi hope this helps\b",
    r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))great question\b",
    r"\babsolutely!",
    r"\byou['\u2019]re right to push back\b",
    r"\blet me know if you['\u2019]d like me to\b[^.!?\n]*",
    r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))ultimately,",
    r"\bat the end of the day,",
    r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))importantly,",
]

SHA = r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b"

_TRIAD_WORDS = set(
    """
    fast faster simple simpler easy easier clear clean efficient reliable secure safe
    flexible powerful scalable portable robust seamless intuitive elegant modern concise
    readable maintainable extensible modular lightweight consistent predictable resilient
    performant expressive ergonomic composable reusable practical effective transparent
    accessible comprehensive holistic innovative dynamic vibrant rich versatile adaptable
    clarity simplicity speed reliability scalability security flexibility performance
    efficiency quality consistency usability maintainability extensibility transparency
    innovation precision elegance stability safety power control freedom choice
    """.split()
)
TRIAD = re.compile(r"\b([A-Za-z]+),\s+([A-Za-z]+),?\s+and\s+([A-Za-z]+)\b")

_LABEL = re.compile(r"\*\*[^*\n]+?(?::\*\*|\*\*\s*:)")


@dataclass
class Finding:
    start: int
    end: int
    rule: str
    message: str


def _compile(patterns: list[tuple[str, int]]) -> list[re.Pattern[str]]:
    return [re.compile(p, f | re.M) for p, f in patterns]


_BANNED_RE = _compile(BANNED)
_CONTRAST_RE = _compile([(p, IGNORECASE) for p in CONTRAST])
_FILLER_RE = _compile([(p, IGNORECASE) for p in FILLER])
_SHA_RE = re.compile(SHA, IGNORECASE)


class Prose:
    """Source text with non-prose characters blanked, so matches stay in prose."""

    def __init__(self, doc: Document):
        self.doc = doc
        chars = ["\n" if c == "\n" else "\0" for c in doc.text]
        for b in doc.blocks:
            for s, e in b.spans:
                chars[s:e] = doc.text[s:e]
        self.text = "".join(chars)
        self.block_starts = [b.start for b in doc.blocks]

    def block_at(self, offset: int):
        i = bisect_right(self.block_starts, offset) - 1
        return self.doc.blocks[max(i, 0)]


def _matches(regexes, prose: Prose, rule: str, label: str) -> Iterator[Finding]:
    for rx in regexes:
        for m in rx.finditer(prose.text):
            yield Finding(m.start(), m.end(), rule, f"{label} '{m.group().strip()}'")


def _extra(config: Config) -> list[re.Pattern[str]]:
    out = []
    for phrase in config.extra_banned:
        body = r"\s+".join(re.escape(w) for w in phrase.split())
        lead = r"\b" if phrase[:1].isalnum() else ""
        tail = r"\b" if phrase[-1:].isalnum() else ""
        out.append(re.compile(lead + body + tail, IGNORECASE))
    return out


def _dash(prose: Prose, config: Config) -> Iterator[Finding]:
    for b in prose.doc.blocks:
        hits = []
        for s, e in b.spans:
            for m in re.finditer(r"\u2014|(?<=\s)--(?=\s)", prose.text[s:e]):
                hits.append(s + m.start())
        if len(hits) > config.max_em_dashes:
            n = config.max_em_dashes
            yield Finding(hits[n], hits[n] + 1, "dash", f"{len(hits)} em dashes in one paragraph")


def _backticks(prose: Prose, config: Config) -> Iterator[Finding]:
    text = prose.text
    for b in prose.doc.blocks:
        if not b.code:
            continue
        bounds = [b.start]
        for m in re.finditer(r"[.!?](?=\s|$)", text[b.start : b.end]):
            bounds.append(b.start + m.end())
        bounds.append(b.end)
        for lo, hi in zip(bounds, bounds[1:], strict=False):
            spans = [c for c in b.code if lo <= c[0] < hi]
            if len(spans) > config.max_inline_code:
                s = spans[0][0]
                yield Finding(s, s + 1, "backticks", f"{len(spans)} inline code spans in one sentence")


def _triad(prose: Prose) -> Iterator[Finding]:
    for m in TRIAD.finditer(prose.text):
        words = [m.group(i).lower() for i in (1, 2, 3)]
        if all(w in _TRIAD_WORDS for w in words):
            yield Finding(m.start(), m.end(), "triad", f"rule-of-three list '{m.group()}'")


def _labels(prose: Prose) -> Iterator[Finding]:
    text = prose.doc.text
    for items in prose.doc.lists:
        if len(items) < 3:
            continue
        labeled = [o for o in items if _LABEL.match(text, o)]
        if len(labeled) * 2 > len(items):
            o = labeled[0]
            yield Finding(
                o,
                o + 2,
                "labels",
                f"{len(labeled)} of {len(items)} bullets start with a bold label",
            )


def check(doc: Document, config: Config) -> list[Finding]:
    prose = Prose(doc)
    found: list[Finding] = []
    active = config.enabled()
    if "sha" in active:
        found += _matches([_SHA_RE], prose, "sha", "raw commit SHA")
    if "banned" in active:
        found += _matches(_BANNED_RE + _extra(config), prose, "banned", "banned phrase")
    if "contrast" in active:
        found += _matches(_CONTRAST_RE, prose, "contrast", "false contrast")
    if "filler" in active:
        found += _matches(_FILLER_RE, prose, "filler", "filler")
    if "dash" in active:
        found += _dash(prose, config)
    if "backticks" in active:
        found += _backticks(prose, config)
    if "triad" in active:
        found += _triad(prose)
    if "labels" in active:
        found += _labels(prose)
    # Longest match first, so an overlapping match from another pattern is dropped.
    found.sort(key=lambda f: (f.start, -(f.end - f.start), f.rule))
    out: list[Finding] = []
    for f in found:
        if any(g.rule == f.rule and g.start < f.end and f.start < g.end for g in out[-3:]):
            continue
        out.append(f)
    return out


def score(findings: int, words: int) -> float:
    if words == 0:
        return 0.0 if findings == 0 else float(findings * 100)
    return round(findings * 100 / words, 2)
