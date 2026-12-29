import pytest

from sunrises.config import Config
from sunrises.document import parse
from sunrises.fixer import fix_text
from sunrises.rules import FIXABLE, check

BT = chr(96)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Fixed in abc1234.\n", "Fixed in.\n"),
        ("See (def5678) for details.\n", "See for details.\n"),
        ("The commit abc1234 fixed it.\n", "The commit fixed it.\n"),
        ("In summary, it works.\n", "It works.\n"),
        ("Great question! Here it is.\n", "Here it is.\n"),
        ("It works. In conclusion, done.\n", "It works. Done.\n"),
        ("- In summary, it works.\n", "- It works.\n"),
        ("Done. Let me know if you'd like me to add tests.\n", "Done.\n"),
        ("Ultimately, we chose SQLite.\n", "We chose SQLite.\n"),
    ],
)
def test_fix_cases(text, expected):
    fixed, _ = fix_text(text, Config())
    assert fixed == expected


SAMPLES = [
    "In summary, we delve into abc1234 (def5678).\n",
    "Great question! Let's dive in.\n\nUse `abc1234` and [x](http://a/abc1234).\n",
    "---\nabc1234: In summary\n---\nAbsolutely! It works — well — yes — no.\n",
    "```\nabc1234\nIn summary\n```\n\nFixed in abc1234.\n",
    "Plain text with nothing to change.\n",
    "# Title\n\nImportantly, the change landed in 3f2a9c1.\n",
]
SAMPLES = [s.replace("`", BT) for s in SAMPLES]


@pytest.mark.parametrize("text", SAMPLES)
def test_fix_idempotent(text):
    once, _ = fix_text(text, Config())
    twice, _ = fix_text(once, Config())
    assert twice == once


@pytest.mark.parametrize("text", SAMPLES)
def test_fix_leaves_no_fixable_findings(text):
    fixed, remaining = fix_text(text, Config())
    assert [f.rule for f in check(parse(fixed), Config()) if f.rule in FIXABLE] == []
    assert all(f.rule not in FIXABLE for f in remaining)


def protected(text):
    doc = parse(text)
    return list(doc.code_blocks) + [text[s:e] for b in doc.blocks for s, e in b.code]


@pytest.mark.parametrize("text", SAMPLES)
def test_fix_keeps_code(text):
    fixed, _ = fix_text(text, Config())
    assert protected(fixed) == protected(text)


def test_fix_keeps_links_and_front_matter():
    text = "---\nsha: abc1234\n---\nSee [abc1234](http://x/abc1234) and abc1234.\n"
    fixed, _ = fix_text(text, Config())
    assert fixed == "---\nsha: abc1234\n---\nSee [abc1234](http://x/abc1234) and.\n"
