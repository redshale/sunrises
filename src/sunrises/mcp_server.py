"""MCP server exposing lint, fix, and rewrite over stdio."""

from __future__ import annotations

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import SamplingMessage, TextContent

from .config import load_config
from .document import parse
from .fixer import fix_text
from .rewrite import TruncatedReply, feedback_message, guard, strip_wrapper
from .rules import check, score
from .voices import build_prompt, load_voice

server = FastMCP("sunrises")

FALLBACK_INSTRUCTION = (
    "Sampling is unavailable. Rewrite the Markdown in 'prompt' yourself, following its "
    "rules, then call lint_markdown on your rewrite to verify it."
)


def _findings(text: str) -> dict:
    config = load_config()
    doc = parse(text)
    found = check(doc, config)
    words = doc.prose_words()
    return {
        "score": score(len(found), words),
        "words": words,
        "findings": [
            dict(
                zip(("line", "col"), doc.line_col(f.start), strict=True),
                rule=f.rule,
                message=f.message,
            )
            for f in found
        ],
    }


@server.tool()
def lint_markdown(text: str) -> dict:
    """Lint Markdown prose for AI-speak. Returns findings and a slop score."""
    return _findings(text)


@server.tool()
def fix_markdown(text: str) -> dict:
    """Remove bare SHAs and filler phrases. Returns the fixed text and remaining findings."""
    fixed, _ = fix_text(text, load_config())
    return {"text": fixed, **_findings(fixed)}


async def _sample(ctx: Context, prompt: str, feedback: str | None) -> str:
    messages = [SamplingMessage(role="user", content=TextContent(type="text", text=prompt))]
    if feedback:
        messages.append(SamplingMessage(role="user", content=TextContent(type="text", text=feedback)))
    result = await ctx.session.create_message(messages, max_tokens=8192, temperature=0)
    is_text = getattr(result.content, "type", None) == "text"
    if getattr(result, "stopReason", None) == "maxTokens":
        raise TruncatedReply(
            "model reply was truncated (stopReason=maxTokens)",
            result.content.text if is_text else "",
        )
    if not is_text:
        raise ValueError("sampling returned non-text content")
    return result.content.text


@server.tool()
async def rewrite_markdown(text: str, voice: str = "hemingway", ctx: Context = None) -> dict:
    """Rewrite Markdown in a voice using the client's model.

    Falls back to returning the rewrite prompt when sampling is unavailable.
    """
    config = load_config()
    v = load_voice(voice)
    prompt = build_prompt(text, v, config)
    attempts: list[list[str]] = []
    feedback = None
    for _ in range(2):
        try:
            raw = await _sample(ctx, prompt, feedback)
        except TruncatedReply as e:
            candidate = strip_wrapper(e.content, text)
            reasons = [str(e)]
            attempts.append(reasons)
            feedback = feedback_message(candidate, reasons)
            continue
        except Exception as e:  # client lacks sampling or the request failed
            return {
                "status": "prompt",
                "prompt": prompt,
                "instruction": FALLBACK_INSTRUCTION,
                "reason": str(e),
            }
        candidate = strip_wrapper(raw, text)
        reasons = guard(text, candidate, config)
        attempts.append(reasons)
        if not reasons:
            return {"status": "ok", "text": candidate, "attempts": len(attempts)}
        feedback = feedback_message(candidate, reasons)
    return {"status": "failed", "attempts": attempts}


def main() -> None:
    server.run("stdio")
