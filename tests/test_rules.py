import pytest

from sunrises.config import Config
from sunrises.document import parse
from sunrises.rules import check


def rules_for(text, config=None):
    return [f.rule for f in check(parse(text), config or Config())]


def messages_for(text):
    return [f.message for f in check(parse(text), Config())]


@pytest.mark.parametrize(
    "text",
    [
        "Fixed in 3f2a9c1 yesterday.",
        "See d41d8cd98f00b204e9800998ecf8427e for the hash.",
        "Reverted ABC1234 on Tuesday.",
        "Commit deadbe1 broke it.",
    ],
)
def test_sha_positive(text):
    assert "sha" in rules_for(text)


@pytest.mark.parametrize(
    "text",
    [
        "The facade was defaced.",
        "We added a decade of added tests.",
        "Order a cafe latte.",
        "The deadbeef magic is all letters.",
        "Version 1234567 is all digits.",
        "Short abc12 id.",
        "The identifier a3f2a9c1b4d5e6f708192a3b4c5d6e7f8091a2b3c4d is too long.",
    ],
)
def test_sha_negative(text):
    assert "sha" not in rules_for(text)


@pytest.mark.parametrize(
    "text,phrase",
    [
        ("We delve into the parser.", "delve"),
        ("A seamless upgrade.", "seamless"),
        ("It works seamlessly.", "seamlessly"),
        ("It's worth noting that it works.", "worth noting"),
        ("This check is load-bearing.", "load-bearing"),
        ("A robust design.", "robust"),
        ("A holistic view.", "holistic"),
        ("A rich tapestry of options.", "tapestry"),
        ("In the realm of parsing.", "realm"),
        ("The tool showcases the results.", "showcases"),
        ("In today's fast-paced world, docs matter.", "fast-paced"),
        ("A game-changer for docs.", "game-changer"),
        ("Unlock the full potential of your docs.", "Unlock the full potential"),
        ("Elevate your workflow with this.", "Elevate your workflow"),
        ("Leverage the cache.", "Leverage the cache"),
        ("Leveraging the cache helps.", "Leveraging"),
        ("We harness the power of types.", "harness the power"),
        ("To harness concurrency.", "To harness"),
        ("The API seam is clean.", "API seam"),
        ("A clean seam between the modules.", "seam between the modules"),
        ("The change landed yesterday.", "change landed"),
        ("The PR landed in main.", "landed in main"),
        ("Support for tables has landed.", "has landed"),
        ("The fix shipped in v2.0.", "shipped in v2.0"),
        ("The feature was shipped on master.", "shipped on master"),
        ("The tension between speed and safety.", "tension between speed and safety"),
        ("The inherent tension in the design.", "inherent tension"),
        ("The threat landscape changed.", "threat landscape"),
        ("The landscape of tools is large.", "landscape of tools"),
        ("The Python ecosystem is large.", "Python ecosystem"),
        ("An ecosystem of plugins.", "ecosystem of plugins"),
        ("A comprehensive guide to linting.", "comprehensive guide"),
        ("Navigate the complexities of packaging.", "Navigate the complexities"),
        ("This highlights the importance of tests.", "highlights the importance"),
        ("This underscores the need for care.", "underscores the need"),
    ],
)
def test_banned_positive(text, phrase):
    assert "banned" in rules_for(text), messages_for(text)


@pytest.mark.parametrize(
    "text",
    [
        "The plane landed safely.",
        "The plane landed in Paris.",
        "The troops landed at dawn.",
        "The package shipped from Ohio.",
        "We shipped the boxes on Monday.",
        "The tailor repaired the seam between the sleeve and the body.",
        "The seamstress hemmed the seam.",
        "The cable tension between the posts is high.",
        "Surface tension holds the drop.",
        "We drove through the landscape of Utah.",
        "Set the page to landscape mode.",
        "The wetland ecosystem of the delta is recovering.",
        "The test harness runs nightly.",
        "Wear a safety harness.",
        "Use the navigation bar to navigate to settings.",
        "Use the highlight tool to highlight the selected text.",
        "Syntax highlighting is on.",
        "Separate the words with an underscore.",
        "Financial leverage rose last year.",
        "Press unlock to unlock the phone.",
        "Use the elevator to elevate the platform.",
        "Comprehensive insurance costs more.",
        "A showcase of student work.",
    ],
)
def test_banned_negative(text):
    assert "banned" not in rules_for(text), messages_for(text)


def test_robust_is_flagged_in_technical_use():
    # "robust" is on the blocklist in every use, including "robust to outliers".
    assert "banned" in rules_for("The study was robust to outliers.")


@pytest.mark.parametrize(
    "text",
    [
        "This isn't just a linter, it's a platform.",
        "It's not a bug, it's a feature.",
        "It's not just fast, but also safe.",
        "Not just a linter, but a fixer.",
        "This is not only fast but also safe.",
        "The goal is not speed, but clarity.",
        "Not a replacement, but a complement.",
    ],
)
def test_contrast_positive(text):
    assert "contrast" in rules_for(text)


@pytest.mark.parametrize(
    "text",
    [
        "Do not delete this file.",
        "It is not supported on Windows.",
        "We do not support Windows, but we support Linux.",
        "If the file is missing, do not retry, but stop.",
        "Nothing here.",
        "The knot is tight, but it holds.",
    ],
)
def test_contrast_negative(text):
    assert "contrast" not in rules_for(text), messages_for(text)


@pytest.mark.parametrize(
    "text",
    [
        "In summary, it works.",
        "In conclusion, it works.",
        "Let's dive in.",
        "Let's break it down.",
        "I hope this helps!",
        "Great question!",
        "Absolutely! That works.",
        "You're right to push back on that.",
        "Let me know if you'd like me to add more.",
        "Ultimately, the test passed.",
        "At the end of the day, it works.",
        "Importantly, the test passed.",
    ],
)
def test_filler_positive(text):
    assert "filler" in rules_for(text)


@pytest.mark.parametrize(
    "text",
    [
        "The summary is short.",
        "We dive in the lake.",
        "It is absolutely correct.",
        "He asked a great question about parsers.",
        "The conclusion of the paper is short.",
        "We ultimately chose the second option.",
    ],
)
def test_filler_negative(text):
    assert "filler" not in rules_for(text)


def test_dash_positive():
    assert "dash" in rules_for("It works — mostly — sometimes — rarely.")
    assert "dash" in rules_for("It works -- mostly -- sometimes -- rarely.")


def test_dash_negative():
    assert "dash" not in rules_for("It works — mostly — sometimes.")
    assert "dash" not in rules_for("Pages 3--5 and 7--9 and 10--12 are blank.")
    assert "dash" not in rules_for("A well-known trade-off.")


def test_dash_threshold_config():
    text = "It works — mostly — sometimes."
    assert "dash" in rules_for(text, Config(max_em_dashes=1))


def test_backticks_positive():
    assert "backticks" in rules_for("Pass `a`, `b`, `c`, and `d` to it.")


def test_backticks_negative():
    assert "backticks" not in rules_for("Pass `a`, `b`, and `c` to it.")
    assert "backticks" not in rules_for("Use `a` and `b`. Then `c` and `d`. Next `e`.")
    assert "backticks" in rules_for("Pass `a`, `b`, and `c`.", Config(max_inline_code=2))


def test_triad_positive():
    assert "triad" in rules_for("It is fast, simple, and reliable.")
    assert "triad" in rules_for("We value clarity, simplicity and speed.")


def test_triad_negative():
    assert "triad" not in rules_for("The flag is red, white, and blue.")
    assert "triad" not in rules_for("It reads, parses, and writes files.")
    assert "triad" not in rules_for("Fast and simple.")


def test_labels_positive():
    text = "- **Install:** run it\n- **Usage:** call it\n- Plain item\n- **License:** Apache\n"
    assert "labels" in rules_for(text)
    text = "1. **Install**: run it\n2. **Usage:** call it\n3. **License:** Apache\n"
    assert "labels" in rules_for(text)


def test_labels_negative():
    assert "labels" not in rules_for("- **Install:** run it\n- **Usage:** call it\n")
    assert "labels" not in rules_for("- one\n- two\n- **Note:** three\n")
    assert "labels" not in rules_for("- **bold** item\n- **bold** item\n- **bold** item\n")


def test_disable_rule():
    assert rules_for("We delve in.", Config(disable=["banned"])) == []


def test_extra_banned():
    assert "banned" in rules_for("Let us circle back.", Config(extra_banned=["circle back"]))
    assert "banned" not in rules_for("Let us circle back.")


def test_positions():
    doc = parse("Intro.\n\nSecond line has delve here.\n")
    (f,) = check(doc, Config())
    assert doc.line_col(f.start) == (3, 17)


def test_positions_multibyte_and_list():
    doc = parse("- café delve\n")
    (f,) = check(doc, Config())
    assert doc.line_col(f.start) == (1, 8)
