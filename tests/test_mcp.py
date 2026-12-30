import asyncio
from types import SimpleNamespace

import pytest
from mcp.types import CreateMessageResult, TextContent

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


def sampling_results(*replies):
    calls = []

    async def create_message(messages, **kwargs):
        calls.append(messages)
        text, reason = replies[len(calls) - 1]
        return CreateMessageResult(
            role="assistant",
            content=TextContent(type="text", text=text),
            model="stub",
            stopReason=reason,
        )

    ctx = SimpleNamespace(session=SimpleNamespace(create_message=create_message))
    return ctx, calls


@pytest.mark.parametrize("second", ["maxTokens", "endTurn"])
def test_rewrite_sampling_rejects_truncated_reply(second):
    ctx, calls = sampling_results(("Short text.", "maxTokens"), ("Short text.", second))
    result = run(m.rewrite_markdown("Some longer text.", ctx=ctx))
    reason = "model reply was truncated (stopReason=maxTokens)"
    assert len(calls) == 2
    assert reason in calls[1][1].content.text
    if second == "maxTokens":
        assert result == {"status": "failed", "attempts": [[reason], [reason]]}
    else:
        assert result == {"status": "ok", "text": "Short text.", "attempts": 2}


@pytest.mark.parametrize("reason", ["endTurn", "stopSequence", None])
def test_rewrite_sampling_accepts_complete_reply(reason):
    ctx, calls = sampling_results(("Short text.", reason))
    result = run(m.rewrite_markdown("Some longer text.", ctx=ctx))
    assert result == {"status": "ok", "text": "Short text.", "attempts": 1}
    assert len(calls) == 1
