import io
import json

from sunrises.cli import main


def test_check_exit_codes(tmp_path, capsys):
    clean = tmp_path / "clean.md"
    clean.write_text("Plain words.\n")
    dirty = tmp_path / "dirty.md"
    dirty.write_text("We delve.\n")
    assert main(["check", str(clean)]) == 0
    assert main(["check", str(dirty)]) == 1
    assert capsys.readouterr().out == f"{dirty}:1:4 banned banned phrase 'delve'\n"
    assert main(["check", str(tmp_path / "missing.md")]) == 2


def test_max_score_gate(tmp_path):
    dirty = tmp_path / "dirty.md"
    dirty.write_text("We delve into the parser.\n")  # 1 finding, 5 words, score 20
    assert main(["check", "--max-score", "20", str(dirty)]) == 0
    assert main(["check", "--max-score", "19.9", str(dirty)]) == 1


def test_json_and_stdin(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("We delve.\n"))
    assert main(["check", "--json", "-"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["files"][0]["path"] == "<stdin>"
    assert data["files"][0]["findings"] == [{"line": 1, "col": 4, "rule": "banned", "message": "banned phrase 'delve'"}]
    assert data["files"][0]["score"] == 50.0


def test_fix_check_and_in_place(tmp_path, capsys):
    p = tmp_path / "a.md"
    p.write_text("In summary, fixed in abc1234.\n")
    assert main(["fix", "--check", str(p)]) == 1
    assert p.read_text() == "In summary, fixed in abc1234.\n"
    assert main(["fix", str(p)]) == 0
    assert p.read_text() == "Fixed in.\n"
    assert main(["fix", "--check", str(p)]) == 0


def test_config_from_pyproject(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('[tool.sunrises]\ndisable = ["sha"]\nextra-banned = ["circle back"]\n')
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.md").write_text("We delve. We circle back.\n")
    assert main(["check", "a.md"]) == 1
    out = capsys.readouterr().out
    assert "delve" in out and "circle back" in out
    (tmp_path / "pyproject.toml").write_text('[tool.sunrises]\ndisable = ["banned"]\n')
    assert main(["check", "a.md"]) == 0


def test_bad_config(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text('[tool.sunrises]\ndisable = ["nope"]\n')
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.md").write_text("Text.\n")
    assert main(["check", "a.md"]) == 2
