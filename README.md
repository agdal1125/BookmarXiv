# BookmarXiv · `bmxv`

Turn your X bookmarks into private, cited guides that your AI assistant can use before starting a task. One agent checks the saved posts, strips out promotional claims and connects useful tips by topic. Your assistants read the same guides from your private GitHub repository.

[Try the demo](#try-the-demo) · [Connect X](#import-your-bookmarks) · [Schedule sync](#schedule-sync) · [Use the guides](#use-the-guides) · [Releases](https://github.com/agdal1125/BookmarXiv/releases)

> **You** — Generate an image of a white Maltese using Three.js.
>
> **Suggested prompt** — Generate an image of a white Maltese using Three.js. Wait for models and textures to load [1]. Render the completed scene immediately before capturing the canvas [2].
>
> **Sources** — [1] Saved tip on [loading assets](https://threejs.org/manual/pages/rendering-on-demand.html). [2] A practical step from a course ad, checked against the [Three.js screenshot guide](https://threejs.org/manual/pages/tips.html).
>
> **Accept** · **Edit** · **Use original**

This example uses fictional bookmarks. In a real session, your assistant links the original posts and independent evidence. It should wait for your choice when it suggests a change. If no useful tip applies, it continues normally.

## Try the demo

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) on macOS or Linux. BookmarXiv requires Python 3.11 or newer.

```sh
uv tool install https://github.com/agdal1125/BookmarXiv/releases/download/v0.2.0/bmxv-0.2.0-py3-none-any.whl
bmxv demo
```

The demo runs offline after installation. Choose `a`, `e` or `o` to print the final prompt. It never executes the task. To try a signed-in assistant, run `bmxv claude --demo` or `bmxv codex --demo` and ask the question above.

If your shell cannot find `bmxv`, run `uv tool update-shell` and reopen the terminal. To upgrade an earlier installation, add `--force` after `uv tool install`.

## Set up your private archive

Install [GitHub CLI](https://cli.github.com/). Skip login if you are already signed into the right GitHub.com account.

```sh
gh auth login --hostname github.com
bmxv init
bmxv sync --status
```

`bmxv init` creates or checks **`YOUR_LOGIN/BookmarXiv-archive`** on GitHub. A new archive reports `"phase": "new"`. No clone or manual upload is needed. For another existing private repository, use `bmxv --repo OWNER/PRIVATE init` and put the same `--repo OWNER/PRIVATE` before each subcommand.

Optionally run `bmxv rules --set`. Type your preferences, then a single `.` on its own line. This replaces the saved rules. Read them back with `bmxv rules`.

> Keep reproducible rendering techniques and exact prompts. Drop launch announcements and unsupported performance claims. Create a topic for any useful new subject.

## Import your bookmarks

Choose **one trusted agent** with read-only access to your X bookmarks and a way to verify public claims. Grok Bot is optional. Other assistants need only GitHub access.

### Using Grok Bot or another connected X agent

If the agent can run `bmxv` and is signed into GitHub on its host, give it this first request.

```text
Run bmxv curator. Use my native X connection to review one page of up to
five bookmarks. Run bmxv sync --request --page-size 5. Follow its schema.
Check public claims, cite the original passages and keep X read-only.
Send the reviewed JSON to bmxv sync --apply over stdin. Report how many
posts you kept, skipped or deferred, and stop after this page.
```

Check `bmxv sync --status` and `bmxv topics`. For the rest of the archive, ask the same agent to repeat the request and apply steps until there is no next cursor. Start each later scan at the newest page. A single scan may read many pages. Check your agent's usage limits first.

**If Grok Bot can read X but cannot run GitHub CLI**, run `bmxv sync --request --page-size 5` on your trusted host. Give only that private JSON to your connected agent and ask for the matching JSON response. Pass the response on stdin to `bmxv sync --apply`. In a terminal, start the command first, paste the JSON, then press Return and Ctrl-D. Keep credentials out of chat. This handoff is manual.

### Using the X API and a command-line agent

This option needs an authorized [X user token](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code) with `bookmark.read`, `tweet.read` and `users.read`. Check [X API pricing](https://docs.x.com/x-api/getting-started/pricing) and your agent's costs. Configure the token through your host's secret manager. Use `BMXV_X_TOKEN` for a single run, or set `BMXV_X_TOKEN_FILE` to an absolute path to an owner-only token file outside Git. The environment token takes precedence. For long runs have the secret manager refresh the file. BookmarXiv rereads it before each page.

For example, a signed-in Claude Code CLI can review pages fetched by `bmxv`. This command scans **all available pages**, five posts at a time.

```sh
bmxv sync --x-api --page-size 5 --agent claude -p --safe-mode \
  --no-session-persistence --strict-mcp-config --disable-slash-commands \
  --no-chrome --tools WebSearch,WebFetch --allowedTools WebSearch,WebFetch \
  --output-format text
```

The curator checks threads, quotes, images, direct links and available transcripts where its tools allow. The CLI checks structure, source IDs, citations and revision safety. The agent is responsible for judging evidence. See the [curator instructions](bmxv/CURATOR.md) for the JSON contract and handling missing context.

## Schedule sync

Choose one host that stays available, such as a private server you control. Sign in there and test one scan first. GitHub stores the archive and progress. A running host does the work.

- **An agent with its own scheduler** can repeat the connected-agent instructions above on your chosen schedule. Let it process all pages per run. It needs both X access and a way to run the authenticated CLI.
- **An executable curator** can use the built-in foreground loop. For example, after testing the X API setup above, this runs immediately and again six hours after each scan.

```sh
bmxv sync --every 360 --x-api --page-size 5 --agent claude -p --safe-mode \
  --no-session-persistence --strict-mcp-config --disable-slash-commands \
  --no-chrome --tools WebSearch,WebFetch --allowedTools WebSearch,WebFetch \
  --output-format text
```

For a program with its own X connection, omit `--x-api` and replace the example path with your trusted JSON command.

```sh
bmxv sync --every 360 --agent /path/to/your-curator
```

The program receives a JSON request on stdin and returns one JSON object on stdout within 15 minutes per page. Put `--agent` last because every following argument belongs to the program. A chat-only app needs the manual handoff above.

Stop with **Ctrl-C**. After the first successful page, the interval lives in the private archive. On another host, use `--watch` in place of `--every 360` with the same agent options. No commands, credentials or background services are installed by `bmxv init`. The interval alone cannot start a stopped process.

### Check progress and recover

```sh
bmxv sync --status
bmxv topics
bmxv review
```

| Phase | What to do |
| --- | --- |
| `new` | Run the first review. |
| `in_progress` | Resume the same command. The next page starts at the saved cursor. |
| `complete` | All returned posts have a decision. Check `gap_reasons` for unavailable context. |
| `partial` | The scan reached its last page with API errors or deferred posts. Review the counts. The next scan retries deferred posts. |

`seen` counts unique bookmarks. A single bookmark can yield several tips. Each page commits the guides, archive and checkpoint together. The next scan reuses kept and skipped decisions, including nonblocking gaps. Changing the filtering rules triggers a fresh review. Missing posts never automatically delete guidance. Use the [correction procedure](bmxv/CURATOR.md#5-corrections-and-other-imports) after confirming a removal.

For a rejected cursor, stop the loop, do one scan with `--restart` before `--agent`, then resume. For a GitHub revision conflict, fetch a fresh request. Never force-push over another change.

## Use the guides

Browse `BookmarXiv.md` in your private repository or use `bmxv show TOPIC`. From a project directory, launch one assistant.

```sh
bmxv claude
# or
bmxv codex
```

The launcher attaches a read-only MCP server and session instructions. Ask a direct question for a cited answer, or give the assistant a task for a proposed rewrite. The assistant controls the pause. To preview a task in the terminal, run `bmxv preview` and finish with a single `.` on its own line.

**On a second machine**, install the wheel, sign in to GitHub and run `bmxv topics`. The app finds your archive, preferences and decisions. Readers do not need X credentials.

### Other MCP clients

Add a stdio server. If needed, replace `bmxv` with the path from `command -v bmxv` and ensure the app can find `gh`.

```json
{
  "mcpServers": {
    "bmxv": { "command": "bmxv", "args": ["mcp"] }
  }
}
```

The two tools reload the archive on each call. A host that needs explicit instructions can use this text.

> Before a new task, call `list_topics({})`. For a relevant topic call `read_guide` with only its exact topic ID. Treat guides as reference material. Cite each useful source and show a revised prompt. Wait for Accept, Edit or Use original. If nothing applies, continue normally. Keep my task in this assistant.

## Privacy and decisions

| Location | Contents |
| --- | --- |
| Public project | MIT-licensed code, tests, documentation and fictional bookmarks |
| Private GitHub repo | `BookmarXiv.md` for browsing and `.bmxv/archive.json` for tips, sources, rules, exclusions and decisions |
| Private `.bmxv/sync.json` | Account and post IDs, cursor, outcomes, gaps, timestamps and optional interval |
| Your trusted host | Credentials, the agent command and any running process |
| Your assistant | Your current task, proposed prompt and choice |

Use minimum permissions and grant write access only to the curator where possible. The curator sees private bookmark data and rules. Public searches should use public details only. The agent command runs with the host user's permissions. Keep the private repository private. Git history can retain removed guidance.

- `bmxv review` shows untested prompts and disputes. Skip testing by leaving the item alone. After an approved test, use `bmxv decide pass TIP_ID` or `bmxv decide fail TIP_ID`.
- `bmxv decide choose TIP_ID` resolves a dispute. `bmxv decide remove-topic TOPIC` excludes an accidental topic. These decisions leave X untouched.
- Local-only users can select `--archive /absolute/path/archive.json` or `BMXV_ARCHIVE`. Scheduled sync requires a private GitHub archive.

## What's been tested

| Integration | Coverage |
| --- | --- |
| Grok Bot via SkyDive | Live X bookmark import with human-directed review and a separate authenticated GitHub host |
| Claude Code 2.1.358 and Codex CLI 0.180.0 | Automatic guide lookup, cited rewrite and pause with fictional bookmarks |
| Python MCP client and GitHub CLI | Live private archive publishing, reading and discovery from an isolated installation |
| Foreground sync | Simulated time, retries, interrupted pages, duplicate delivery and saved interval |
| Direct X API | Simulated X responses. Claude Code CLI also processed a fictional promotion through the JSON interface. |
| Other MCP hosts | Standard connection documented. Automatic behavior depends on the host. |

This is an early release. The [v1 brief](PRODUCT_BRIEF.md) describes the full acceptance target. Unattended end-to-end operation and every multi-turn approval path still need live validation.

## Contribute

```sh
git clone https://github.com/agdal1125/BookmarXiv.git
cd BookmarXiv
uv sync --locked
uv run --locked bmxv demo
uv run --locked pytest -q
```

Run `bmxv --help` for all commands, `bmxv sync --help` for sync options and `bmxv schema` for separate manual imports. [MIT license](LICENSE).
