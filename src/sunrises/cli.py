"""Command-line interface."""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

from . import __version__
from .config import Config, ConfigError, load_config
from .document import parse
from .fixer import fix_text
from .rewrite import ModelError, call_model, rewrite_with
from .rules import check, score
from .voices import VoiceError, available, build_prompt, load_voice


class UsageError(Exception):
    pass


def _read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise UsageError(f"{path}: {e}") from e


def _write(path: str, text: str) -> None:
    try:
        Path(path).write_text(text, encoding="utf-8")
    except OSError as e:
        raise UsageError(f"{path}: {e}") from e


def _name(path: str) -> str:
    return "<stdin>" if path == "-" else path


def _analyze(path: str, config: Config) -> dict:
    doc = parse(_read(path))
    findings = check(doc, config)
    words = doc.prose_words()
    return {
        "path": _name(path),
        "words": words,
        "score": score(len(findings), words),
        "findings": [
            dict(
                zip(("line", "col"), doc.line_col(f.start), strict=True),
                rule=f.rule,
                message=f.message,
            )
            for f in findings
        ],
    }


def cmd_check(args, config: Config) -> int:
    results = [_analyze(p, config) for p in args.files]
    if args.json:
        print(json.dumps({"files": results}, indent=2))
    else:
        for r in results:
            for f in r["findings"]:
                print(f"{r['path']}:{f['line']}:{f['col']} {f['rule']} {f['message']}")
            n = len(r["findings"])
            print(
                f"{r['path']}: score {r['score']:.2f} ({n} finding{'s' if n != 1 else ''}, {r['words']} prose words)",
                file=sys.stderr,
            )
    if args.max_score is not None:
        return 1 if any(r["score"] > args.max_score for r in results) else 0
    return 1 if any(r["findings"] for r in results) else 0


def cmd_fix(args, config: Config) -> int:
    if "-" in args.files and len(args.files) > 1:
        raise UsageError("'-' cannot be combined with other files")
    changed = False
    for path in args.files:
        text = _read(path)
        fixed, remaining = fix_text(text, config)
        if path == "-":
            if args.check:
                changed |= fixed != text
            else:
                sys.stdout.write(fixed)
        elif fixed != text:
            changed = True
            if args.check:
                sys.stdout.writelines(
                    difflib.unified_diff(
                        text.splitlines(True),
                        fixed.splitlines(True),
                        f"a/{path}",
                        f"b/{path}",
                    )
                )
            else:
                _write(path, fixed)
        doc = parse(fixed)
        for f in remaining:
            line, col = doc.line_col(f.start)
            print(f"{_name(path)}:{line}:{col} {f.rule} {f.message}", file=sys.stderr)
    return 1 if args.check and changed else 0


def _one_input(files: list[str]) -> str:
    if len(files) != 1:
        raise UsageError("expected exactly one file, or '-' for stdin")
    return files[0]


def _voice(args):
    return load_voice(args.voice, args.voice_file)


def cmd_prompt(args, config: Config) -> int:
    path = _one_input(args.files)
    sys.stdout.write(build_prompt(_read(path), _voice(args), config))
    return 0


def cmd_rewrite(args, config: Config) -> int:
    path = _one_input(args.files)
    if args.output and path == "-" and args.output == "-":
        raise UsageError("cannot read and write '-'")
    text = _read(path)
    voice = _voice(args)

    def generate(prompt, feedback):
        return call_model(prompt, feedback, model=args.model, timeout=args.timeout)

    result, attempts = rewrite_with(text, voice, config, generate)
    if result is None:
        for i, reasons in enumerate(attempts, 1):
            print(f"sunrises: rewrite attempt {i} failed:", file=sys.stderr)
            for r in reasons:
                print(f"  {r}", file=sys.stderr)
        print("sunrises: no output written", file=sys.stderr)
        return 1
    if not result.endswith("\n") and text.endswith("\n"):
        result += "\n"
    if args.output and args.output != "-":
        _write(args.output, result)
    elif path == "-" or args.output == "-":
        sys.stdout.write(result)
    else:
        _write(path, result)
    return 0


def cmd_voices(args, config: Config) -> int:
    for name in available():
        print(name)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sunrises", description="Lint, fix, and rewrite Markdown to remove AI-speak.")
    p.add_argument("--version", action="version", version=f"sunrises {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("check", help="report findings and a slop score")
    c.add_argument("files", nargs="+", metavar="FILE")
    c.add_argument("--json", action="store_true", help="machine-readable output")
    c.add_argument(
        "--max-score",
        type=float,
        metavar="N",
        help="exit 1 only if a file's score exceeds N",
    )
    c.set_defaults(func=cmd_check)

    f = sub.add_parser("fix", help="remove bare SHAs and filler phrases")
    f.add_argument("files", nargs="+", metavar="FILE")
    f.add_argument("--check", action="store_true", help="show changes without writing")
    f.set_defaults(func=cmd_fix)

    for name, func, help_ in (
        ("prompt", cmd_prompt, "print a rewrite prompt for a calling agent"),
        ("rewrite", cmd_rewrite, "rewrite with a model through an OpenAI-compatible endpoint"),
    ):
        s = sub.add_parser(name, help=help_)
        s.add_argument("files", nargs="+", metavar="FILE")
        s.add_argument("--voice", default="hemingway", help="packaged voice name")
        s.add_argument("--voice-file", metavar="PATH", help="custom voice TOML file")
        if name == "rewrite":
            s.add_argument("-o", "--output", metavar="FILE", help="write here instead of in place")
            s.add_argument("--model", help="model name (default: SUNRISES_MODEL)")
            s.add_argument("--timeout", type=float, default=120.0, help="seconds (default 120)")
        s.set_defaults(func=func)

    v = sub.add_parser("voices", help="list packaged voices")
    v.set_defaults(func=cmd_voices)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config()
        return args.func(args, config)
    except (UsageError, ConfigError, VoiceError) as e:
        print(f"sunrises: {e}", file=sys.stderr)
        return 2
    except ModelError as e:
        print(f"sunrises: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 2
