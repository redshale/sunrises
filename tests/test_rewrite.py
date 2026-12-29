import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sunrises.cli import main

BT = chr(96)
ORIGINAL = f"""# Tool

The tool reads 3 files from [the docs](https://example.com/docs).

{BT * 3}sh
sunrises check README.md
{BT * 3}

Use {BT}--json{BT} for JSON.
"""

GOOD = f"""# Tool

The tool reads 3 files. See [the docs](https://example.com/docs).

{BT * 3}sh
sunrises check README.md
{BT * 3}

Pass {BT}--json{BT} for JSON.
"""
CODE_CHANGED = GOOD.replace("sunrises check README.md", "sunrises check readme.md")
URL_DROPPED = GOOD.replace("[the docs](https://example.com/docs)", "the docs")
NUMBER_CHANGED = GOOD.replace("3 files", "4 files")
STILL_SLOP = GOOD.replace("The tool reads", "The robust tool reads")


class Stub:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []


@pytest.fixture
def stub(monkeypatch):
    state = Stub([])

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state.requests.append(body)
            reply = state.replies.pop(0)
            data = json.dumps({"choices": [{"message": {"content": reply}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("SUNRISES_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("SUNRISES_MODEL", "stub")
    monkeypatch.delenv("SUNRISES_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    yield state
    server.shutdown()
    server.server_close()


@pytest.fixture
def doc(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "doc.md"
    p.write_text(ORIGINAL)
    return p


def test_good_rewrite_written_in_place(stub, doc, capsys):
    stub.replies = [GOOD]
    assert main(["rewrite", "doc.md"]) == 0
    assert doc.read_text() == GOOD
    assert len(stub.requests) == 1
    assert stub.requests[0]["model"] == "stub"
    assert "Preservation rules" in stub.requests[0]["messages"][0]["content"]


def test_wrapped_reply_is_unwrapped(stub, doc):
    stub.replies = [f"{BT * 3}markdown\n{GOOD.rstrip()}\n{BT * 3}"]
    assert main(["rewrite", "-o", "out.md", "doc.md"]) == 0
    assert (doc.parent / "out.md").read_text() == GOOD
    assert doc.read_text() == ORIGINAL


@pytest.mark.parametrize(
    "reply,reason",
    [
        (CODE_CHANGED, "code blocks changed"),
        (URL_DROPPED, "URLs or link targets changed"),
        (NUMBER_CHANGED, "numbers changed"),
        (STILL_SLOP, "banned phrase 'robust'"),
    ],
)
def test_bad_rewrite_rejected_after_retry(stub, doc, capsys, reply, reason):
    stub.replies = [reply, reply]
    assert main(["rewrite", "doc.md"]) == 1
    assert doc.read_text() == ORIGINAL
    err = capsys.readouterr().err
    assert "attempt 1 failed" in err and "attempt 2 failed" in err
    assert reason in err
    assert "no output written" in err
    assert len(stub.requests) == 2


def test_retry_with_feedback_succeeds(stub, doc):
    stub.replies = [NUMBER_CHANGED, GOOD]
    assert main(["rewrite", "doc.md"]) == 0
    assert doc.read_text() == GOOD
    second = stub.requests[1]["messages"]
    assert len(second) == 2
    assert "numbers changed" in second[1]["content"]


def test_stdin_to_stdout(stub, doc, monkeypatch, capsys):
    import io

    stub.replies = [GOOD]
    monkeypatch.setattr("sys.stdin", io.StringIO(ORIGINAL))
    assert main(["rewrite", "-"]) == 0
    assert capsys.readouterr().out == GOOD


def test_missing_model_is_usage_error(stub, doc, monkeypatch, capsys):
    monkeypatch.delenv("SUNRISES_MODEL")
    assert main(["rewrite", "doc.md"]) == 2
    assert "no model" in capsys.readouterr().err
    assert doc.read_text() == ORIGINAL


def test_unreachable_endpoint(stub, doc, monkeypatch, capsys):
    monkeypatch.setenv("SUNRISES_BASE_URL", "http://127.0.0.1:9/v1")
    assert main(["rewrite", "doc.md"]) == 2
    assert doc.read_text() == ORIGINAL


def test_heading_change_detected():
    from sunrises.config import Config
    from sunrises.rewrite import guard

    assert guard("# A\n\nText.\n", "## A\n\nText.\n", Config()) == ["headings changed"]
    assert guard("# A\n\nText.\n", "# A\n\nText.\n", Config()) == []


def test_prompt_command(doc, capsys):
    assert main(["prompt", "--voice", "hemingway", "doc.md"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Voice: hemingway")
    assert "Preservation rules" in out
    assert ORIGINAL.rstrip() in out


def test_custom_voice_file(doc, tmp_path, capsys):
    vf = tmp_path / "plain.toml"
    vf.write_text('name = "plain"\ninstructions = "Use plain words."\n')
    assert main(["prompt", "--voice-file", str(vf), "doc.md"]) == 0
    assert "Use plain words." in capsys.readouterr().out


def test_unknown_voice(doc, capsys):
    assert main(["prompt", "--voice", "nope", "doc.md"]) == 2
