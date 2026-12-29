from sunrises.config import Config
from sunrises.document import parse
from sunrises.fixer import fix_text
from sunrises.rules import check

SKIP_DOC = """---
title: delve
commit: abc1234
---
# Heading with `delve`

Prose before `abc1234 delve` and after.

```python
# In summary, delve into abc1234
```

    indented delve abc1234

<div>
html block delve abc1234
</div>

A [link](https://example.com/delve/abc1234 "delve") and <https://example.com/delve>.

Bare https://example.com/abc1234/delve here.

Inline HTML <span title="delve">shown</span> text.

[ref]: https://example.com/delve/abc1234
"""


def test_skip_zones_not_flagged():
    found = check(parse(SKIP_DOC), Config())
    assert found == [], [(f.rule, f.message) for f in found]


def test_skip_zones_not_modified():
    doc = SKIP_DOC + "\nIn summary, the fix is abc1234.\n"
    fixed, _ = fix_text(doc, Config())
    assert fixed == SKIP_DOC + "\nThe fix is.\n"


def test_link_text_is_prose():
    found = check(parse("See [delve here](https://example.com).\n"), Config())
    assert [f.rule for f in found] == ["banned"]


def test_front_matter_only_at_start():
    found = check(parse("Text.\n\n---\n\ndelve\n"), Config())
    assert [f.rule for f in found] == ["banned"]
