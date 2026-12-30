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
            choice = {"message": {"content": reply}}
            if isinstance(reply, tuple):
                choice = {"message": {"content": reply[0]}, "finish_reason": reply[1]}
            data = json.dumps({"choices": [choice]}).encode()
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


def test_rewrite_can_remove_raw_commit_shas(stub, doc):
    original = f"The fix is in 3f2a9c1. It reads 3 files.\n\nKeep {BT}abc1234{BT} in the code.\n"
    rewritten = f"It reads 3 files.\n\nKeep {BT}abc1234{BT} in the code.\n"
    doc.write_text(original)
    stub.replies = [rewritten]
    assert main(["rewrite", "doc.md"]) == 0
    assert doc.read_text() == rewritten
    assert len(stub.requests) == 1


def test_sha_removal_does_not_allow_other_number_changes():
    from sunrises.config import Config
    from sunrises.rewrite import guard

    assert guard("See 3f2a9c1 for 3 files.\n", "See 4 files.\n", Config()) == ["numbers changed"]
    assert guard(
        f"See {BT}3f2a9c1{BT} and 3f2a9c1.\n",
        f"See {BT}abc1234{BT}.\n",
        Config(),
    ) == ["inline code changed", "numbers changed"]
    assert guard("See 3f2a9c1.\n", "See this.\n", Config(disable=["sha"])) == ["numbers changed"]


@pytest.mark.parametrize("reply", ["", " \n\t"])
def test_empty_rewrite_does_not_overwrite_file(stub, doc, capsys, reply):
    original = "The tool reads files.\n"
    doc.write_text(original)
    stub.replies = [reply, reply]
    assert main(["rewrite", "doc.md"]) == 1
    assert doc.read_text() == original
    assert "empty rewrite" in capsys.readouterr().err


def test_prompt_requests_removal_of_prose_shas_only():
    from sunrises.config import Config
    from sunrises.voices import build_prompt, load_voice

    voice = load_voice()
    text = f"See 3f2a9c1 and {BT}abc1234{BT}.\n"
    marker = "- Remove these raw git commit SHAs from the prose:"
    assert marker + " 3f2a9c1.\n" in build_prompt(text, voice, Config())
    assert marker not in build_prompt(text, voice, Config(disable=["sha"]))
    assert marker not in build_prompt(f"See {BT}abc1234{BT}.\n", voice, Config())


def test_heading_text_change_detected(stub, doc, capsys):
    original = """# Tool

## Install

Use it.
"""
    changed = original.replace("## Install", "## Setup")
    doc.write_text(original)
    stub.replies = [changed, changed]
    assert main(["rewrite", "doc.md"]) == 1
    assert doc.read_text() == original
    err = capsys.readouterr().err
    assert "heading 2 text changed: 'Install' -> 'Setup'" in err
    assert len(stub.requests) == 2


@pytest.mark.parametrize(
    "original,rewritten",
    [
        (
            """# Tool

## Usage

Use it.
""",
            """#   Tool   #

##  Usage

Run it.
""",
        ),
        (
            """Tool
====

Use it.
""",
            """# Tool

Run it.
""",
        ),
        (
            f"""> # Tool

{BT * 3}
# Old
{BT * 3}
""",
            f"""> # Tool

{BT * 3}
# Old
{BT * 3}
""",
        ),
    ],
)
def test_heading_text_unchanged(stub, doc, original, rewritten):
    doc.write_text(original)
    stub.replies = [rewritten]
    assert main(["rewrite", "doc.md"]) == 0
    assert doc.read_text() == rewritten
    assert len(stub.requests) == 1


@pytest.mark.parametrize("partial", [GOOD, None])
def test_truncated_reply_does_not_write_file(stub, doc, capsys, partial):
    stub.replies = [(partial, "length"), (partial, "length")]
    assert main(["rewrite", "doc.md"]) == 1
    assert doc.read_text() == ORIGINAL
    err = capsys.readouterr().err
    reason = "model reply was truncated (finish_reason=length)"
    assert "attempt 1 failed" in err and "attempt 2 failed" in err
    assert reason in err
    assert "no output written" in err
    assert len(stub.requests) == 2
    assert reason in stub.requests[1]["messages"][1]["content"]


def test_truncated_reply_retry_succeeds(stub, doc):
    stub.replies = [(GOOD, "length"), (GOOD, "stop")]
    assert main(["rewrite", "doc.md"]) == 0
    assert doc.read_text() == GOOD
    assert len(stub.requests) == 2
    assert "finish_reason=length" in stub.requests[1]["messages"][1]["content"]


@pytest.mark.parametrize("reason", ["stop", None])
def test_complete_reply_is_written(stub, doc, reason):
    stub.replies = [(GOOD, reason)]
    assert main(["rewrite", "doc.md"]) == 0
    assert doc.read_text() == GOOD
    assert len(stub.requests) == 1
