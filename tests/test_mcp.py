import asyncio
from types import SimpleNamespace

from sunrises import mcp_server as m


class SamplingFails:
    class session:
        @staticmethod
        async def create_message(*args, **kwargs):
            raise RuntimeError("sampling not supported")


class SamplingReturns:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        outer = self

        class session:
            @staticmethod
            async def create_message(messages, **kwargs):
                outer.calls.append(messages)
                text = outer.replies.pop(0)
                return SimpleNamespace(content=SimpleNamespace(type="text", text=text))

        self.session = session


def run(coro):
    return asyncio.run(coro)


def test_lint_and_fix_tools():
    result = m.lint_markdown("In summary, fixed in abc1234. We delve.")
    assert [f["rule"] for f in result["findings"]] == ["filler", "sha", "banned"]
    assert result["score"] > 0
    fixed = m.fix_markdown("In summary, fixed in abc1234. We delve.")
    assert fixed["text"] == "Fixed in. We delve."
    assert [f["rule"] for f in fixed["findings"]] == ["banned"]


def test_rewrite_falls_back_to_prompt_when_sampling_fails():
    result = run(m.rewrite_markdown("We delve into it.", ctx=SamplingFails()))
    assert result["status"] == "prompt"
    assert "Voice: hemingway" in result["prompt"]
    assert "lint_markdown" in result["instruction"]


def test_rewrite_falls_back_without_context():
    result = run(m.rewrite_markdown("Text."))
    assert result["status"] == "prompt"


def test_rewrite_uses_sampling_and_guard():
    ctx = SamplingReturns(["Short text."])
    result = run(m.rewrite_markdown("Some longer text.", ctx=ctx))
    assert result == {"status": "ok", "text": "Short text.", "attempts": 1}


def test_rewrite_sampling_retries_then_fails():
    ctx = SamplingReturns(["We delve.", "We delve."])
    result = run(m.rewrite_markdown("Text.", ctx=ctx))
    assert result["status"] == "failed"
    assert len(ctx.calls) == 2
    assert len(ctx.calls[1]) == 2
