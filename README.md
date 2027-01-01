# sunrises

sunrises lints, fixes, and rewrites Markdown to remove AI-speak from prose. The name comes from "The Sun Also Rises". The default rewrite voice is Hemingway.

It parses each file with markdown-it-py and checks prose only. Fenced and indented code, inline code, URLs, autolinks, link targets, HTML blocks, and YAML front matter are skipped.

## Example

A pull request description written by an agent, saved as `pr.md`:

```markdown
## Summary

Great question! This PR delivers a robust, seamless, and comprehensive overhaul of the retry logic. It's worth noting that the change landed in 3f2a9c1 and leverages exponential backoff to unlock better reliability. The goal isn't just fewer errors, it's a better experience for everyone. Ultimately, this sets us up for success.

Run `make test` to verify. Retries stop after 5 attempts.
```

`sunrises check pr.md` reports 10 findings in 60 prose words, a score of 16.67:

```text
pr.md:3:1 filler filler 'Great question'
pr.md:3:36 triad rule-of-three list 'robust, seamless, and comprehensive'
pr.md:3:36 banned banned phrase 'robust'
pr.md:3:44 banned banned phrase 'seamless'
pr.md:3:101 banned banned phrase 'It's worth noting'
pr.md:3:128 banned banned phrase 'change landed'
pr.md:3:145 sha raw commit SHA '3f2a9c1'
pr.md:3:157 banned banned phrase 'leverages exponential'
pr.md:3:226 contrast false contrast 'isn't just fewer errors, it's'
pr.md:3:290 filler filler 'Ultimately,'
```

The Hemingway rewrite below came from the `prompt` path: an agent rewrote the text from the output of `sunrises prompt --voice hemingway pr.md`. The result passes the same preservation checks that `rewrite` applies, and `sunrises check` reports no findings.

```markdown
## Summary

This PR rewrites the retry logic. It uses exponential backoff, so it should fail less often.

Run `make test` to verify. Retries stop after 5 attempts.
```

The command, the inline code, and the number 5 are unchanged. The commit SHA and the praise are gone.

## Install

    pip install sunrises
    pip install 'sunrises[mcp]'   # adds the MCP server

Python 3.10 or later.

## Usage

    sunrises check README.md docs/*.md
    sunrises check --json README.md
    sunrises check --max-score 2 README.md
    cat draft.md | sunrises check -

`check` prints one line per finding:

    README.md:12:5 banned banned phrase 'delve'

Exit codes: 0 for no findings, 1 for findings, 2 for a usage or IO error. Each file also gets a slop score, the number of findings per 100 prose words, printed to stderr. With `--max-score N`, the exit code is 1 only when a file's score is above N.

    sunrises fix --check README.md   # show what would change
    sunrises fix README.md           # edit in place
    cat draft.md | sunrises fix -    # stdin to stdout

`fix` makes only mechanical edits: it removes bare commit SHAs and parenthesized SHAs, and deletes fixed filler phrases, then cleans up spaces and capitalization. Other findings need a judgment call, so `fix` reports them on stderr and leaves them. `fix --check` exits 1 if it would change a file. Link text, link targets, code, and front matter are left as written.

## Rules

Rule ids and what each one flags:

    sha        raw git SHAs of 7 to 40 hex characters with at least one digit and one letter
    banned     AI-speak phrases such as "delve", "seamless", "it's worth noting", "load-bearing"
    contrast   "not X, but Y", "isn't just X, it's Y", "it's not X, it's Y", "not only X but also Y"
    filler     openers and closers such as "In summary", "Let's dive in", "Great question!", "Ultimately,"
    dash       more than 2 em dashes in one paragraph
    backticks  more than 3 inline code spans in one sentence
    triad      "X, Y, and Z" where all three are single adjectives or abstract nouns,
               as in "fast, simple, and reliable"
    labels     a list of 3 or more bullets where most start with a bold label such as "**Install:**"

The built-in phrase list comes from the "sunrises: Starter AI-Speak Blocklist". Words with ordinary meanings are matched only in their figurative uses. For example, a sentence about a plane landing or a test harness is not flagged, while the agent idioms for a merged change or for using something are.

## Configuration

sunrises reads `[tool.sunrises]` from the nearest `pyproject.toml` in the current directory or its parents.

    [tool.sunrises]
    disable = ["triad"]
    extra-banned = ["circle back", "synergy"]
    max-em-dashes = 2
    max-inline-code = 3

## Rewrite and voices

A voice is a TOML file with instructions, style rules, and before-and-after examples. Three voices ship with the package: `hemingway` (short, plain sentences), `mccarthy` (spare, rhythmic sentences joined with "and"), and `hitchens` (precise, periodic sentences with dry irony). To add a voice, add a TOML file with the same keys, and pass it with `--voice-file`. `sunrises voices` lists the packaged voices.

    sunrises prompt --voice hemingway draft.md
    sunrises prompt --voice-file my-voice.toml draft.md

`prompt` prints the voice instructions, the preservation rules, and the text. A calling agent can do the rewrite itself and then run `check` on the result.

    sunrises rewrite --voice hemingway draft.md
    sunrises rewrite --model llama3.1 -o out.md draft.md
    cat draft.md | sunrises rewrite - > out.md

`rewrite` calls an OpenAI-compatible `/chat/completions` endpoint.

    SUNRISES_BASE_URL  endpoint base URL, default https://api.openai.com/v1
    SUNRISES_MODEL     model name, or pass --model
    SUNRISES_API_KEY   API key; falls back to OPENAI_API_KEY; optional for local servers
                       such as Ollama

The timeout is 120 seconds by default and can be changed with `--timeout`.

After the model replies, sunrises rejects an empty or truncated reply and checks that these are unchanged: fenced and indented code blocks, inline code, URLs and link targets, numbers, heading levels and text, and front matter. Digits in raw commit SHAs that the rewrite removes from prose are excluded from the number check. It also checks that the reply has no findings from the sha, banned, contrast, or filler rules. If a check fails, it retries once with the reasons appended. If the retry also fails, it prints the reasons, exits 1, and leaves the file unchanged.

These checks cannot detect a change in meaning. Review the diff before keeping a rewrite.

## MCP server

`sunrises-mcp` runs a stdio MCP server with three tools:

- `lint_markdown(text)` returns findings and the score.
- `fix_markdown(text)` returns the fixed text and the remaining findings.
- `rewrite_markdown(text, voice="hemingway")` asks the client's own model to rewrite through MCP sampling, and applies the same checks as `rewrite`. If the client does not support sampling, it returns the prompt from `prompt` with an instruction to rewrite the text and verify it with `lint_markdown`.

## Development

From the repository root, install the package and run the tests and lint checks locally:

    pip install -e '.[mcp]' pytest ruff
    pytest
    ruff check .
    ruff format --check .

## License

Apache-2.0. Copyright Red Shale Labs.
