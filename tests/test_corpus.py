from pathlib import Path

import pytest

from sunrises.cli import main

CORPUS = Path(__file__).parent / "corpus"
SAMPLES = sorted(CORPUS.glob("*.md"))
SAMPLES = [p for p in SAMPLES if p.name != "README.md"]


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.name)
def test_corpus(path, capsys, monkeypatch):
    monkeypatch.chdir(CORPUS)
    code = main(["check", path.name])
    out = capsys.readouterr().out.replace(path.name + ":", "")
    expected = path.with_suffix(".expected").read_text()
    assert out == expected
    assert code == (1 if expected else 0)


def test_corpus_size():
    assert 4 <= len(SAMPLES) <= 6
