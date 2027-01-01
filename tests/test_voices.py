import pytest

from sunrises.config import Config
from sunrises.document import parse
from sunrises.rules import check
from sunrises.voices import available, build_prompt, load_voice


def test_packaged_voices():
    assert {"hemingway", "hitchens", "mccarthy"} <= set(available())


@pytest.mark.parametrize("name", available())
def test_voice_loads_and_builds_prompt(name):
    voice = load_voice(name)
    assert voice.name == name
    assert voice.instructions and voice.style_rules and voice.examples
    assert build_prompt("Some text.\n", voice).startswith(f"Voice: {name}")


@pytest.mark.parametrize("name", available())
def test_voice_examples_pass_check(name):
    for _, after in load_voice(name).examples:
        assert check(parse(after + "\n"), Config()) == []
