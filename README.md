# BookmarXiv · `bmxv`

Turn the useful parts of your X bookmarks into private, cited guides. When you start a task, your assistant can use those guides to suggest a better prompt and wait for your approval.

**You ask** “Generate an image of a white Maltese using Three.js.”

**Your assistant suggests** “Generate an image of a white Maltese using Three.js. Wait for models and textures to load [1]. Render the completed scene immediately before capturing the canvas [2].”

Each addition points to a saved source and its evidence, such as the Three.js guides to [loading assets](https://threejs.org/manual/pages/rendering-on-demand.html) and [capturing a canvas](https://threejs.org/manual/pages/tips.html). You can **accept**, **edit**, or **use the original**. If nothing useful matches, the assistant continues normally.

## Try it

On macOS or Linux, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run the following commands. The package requires Python 3.11 or newer.

```sh
uv tool install https://github.com/agdal1125/BookmarXiv/releases/download/v0.1.0/bmxv-0.1.0-py3-none-any.whl
bmxv demo
```

The demo uses [fictional bookmarks](bmxv/example.json), including an optional, untested lighting prompt. It runs offline after installation, prints your chosen prompt and writes nothing. Try it in a signed-in assistant with `bmxv claude --demo` or `bmxv codex --demo`. These sessions use your assistant's normal permissions and billing.

## Set up a shared private archive

1. Install [GitHub CLI](https://cli.github.com/). Run `gh auth login` for GitHub.com if you need to sign in.
2. Run `bmxv init`. It creates or checks **`YOUR_LOGIN/BookmarXiv-archive`** on GitHub. The repository must be private.
3. Optionally run `bmxv rules --set` to replace your filtering preferences. Enter one or more lines, then a single `.` on its own line. For example, “Keep reproducible 3D rendering techniques. Drop benchmark claims without a method.” Use `bmxv rules` to read them.
4. Give one trusted agent the curator request below. Other assistants only need to read the guides.

### Add your first bookmarks

Choose an agent with access to your X bookmarks, web search and the installed CLI. **Grok Bot is optional.** Give the agent this request for a first pass.

> Run `bmxv curator` and follow those instructions. Read my latest three accessible X bookmarks. Check each useful claim online using only public details. Show the proposed tips, sources and any missing context. Wait for my approval before running `bmxv import -`.

The [curator](bmxv/CURATOR.md) reads the posts, threads, quotes, images, direct links and available transcripts. It checks facts, discards pitches and unsupported claims, and labels untested prompts. The CLI validates the batch, merges duplicate tips and publishes the result. A citation still needs the curator to check what it supports.

If your agent lacks a native X connector, the optional `bmxv x --page-size 3` reader uses a user OAuth token in `BMXV_X_TOKEN`. Provide it through the curator's secret store with [bookmark, post and user read access](https://docs.x.com/x-api/users/get-bookmarks). Check [X API costs](https://docs.x.com/x-api/getting-started/pricing) first. The command prints private JSON. Keep tokens and raw bookmarks out of Git.

### Use the guides

Run `bmxv topics` to browse. Use `bmxv show TOPIC` to read one guide. From your project directory, launch the assistant you use.

```sh
bmxv claude
# or
bmxv codex
```

These commands attach the read-only MCP server and session instructions without editing the client's configuration. Ask your question normally. A direct knowledge question gets a cited answer. When an improvement would help, the assistant is instructed to pause before acting. The client controls that pause.

**On another computer**, install the same package, sign in to the same GitHub account and run `bmxv topics`, `bmxv claude` or `bmxv codex`. No manual clone, upload, configuration copy or X sign-in is required for readers. The CLI runs wherever you launch it. For recurring imports, the designated agent needs a host that runs on your chosen schedule. Installation starts no background job.

## What stays private

| Location | Contents |
| --- | --- |
| This public repository | MIT-licensed app, documentation, tests and fictional example |
| Your private GitHub repo | `BookmarXiv.md` for browsing, plus `.bmxv/archive.json` for tips, citations, rules, exclusions and decisions |
| Your assistant | Task, matching, proposed rewrite and approval |
| Your credential manager or agent host | Sign-ins, optional X token and any schedule |

The two archive files appear on the first change. Each update commits both together and checks the previous revision. Keep the repository private. Earlier versions may remain in Git history. Use credentials with the minimum access needed. Give only the designated curator write access where possible.

- `bmxv review` lists untested and disputed items. Skip a test by leaving the item alone. After an approved test, record `bmxv decide pass TIP_ID` or `bmxv decide fail TIP_ID`. Failed tips stay excluded on reimport.
- `bmxv decide choose TIP_ID` resolves a dispute. `bmxv decide remove-topic TOPIC` excludes an unwanted topic. These decisions never change X.
- For an existing initialized private repository use `bmxv --repo OWNER/PRIVATE topics`. Use the same override on each command. To opt in to local storage use `bmxv --archive /absolute/path/archive.json init` or set `BMXV_ARCHIVE`. Local files do not sync.

## Other MCP clients

Configure a stdio server with the following entry. If the app cannot find `bmxv`, use the path printed by `command -v bmxv` and make sure the server can find `gh`.

```json
{
  "mcpServers": {
    "bmxv": { "command": "bmxv", "args": ["mcp"] }
  }
}
```

The tools reload the private archive on each call. `list_topics({})` lists topic IDs and `read_guide({"topic":"rendering-stills"})` retrieves one cited guide. Send only the ID. The assistant matches the task and writes the prompt in its own session. For the fictional archive use `["mcp", "--demo"]`. Some clients need separate instructions for automatic lookup and approval.

## What's been tested

| Integration | Coverage |
| --- | --- |
| Claude Code 2.1.358 and Codex CLI 0.180.0 | Automatic lookup, cited suggestion and pause with sample data |
| Python MCP client | Live private GitHub lookup, read-only tools and rejected invalid arguments |
| GitHub CLI | Private repository creation, publishing, rule storage and rediscovery from an isolated installation |
| SkyDive and Grok Bot | Small live X import with an agent reviewing the material |
| Direct X API reader | Simulated responses for pagination, missing data and failures |
| Other MCP hosts | Connection instructions provided, automatic behavior untested |

This is an early release. The [v1 product brief](PRODUCT_BRIEF.md) describes the full acceptance target. Unattended collection, resumable reporting and the full multi-turn approval matrix still need end-to-end validation.

## Contribute

```sh
git clone https://github.com/agdal1125/BookmarXiv.git
cd BookmarXiv
uv sync --locked
uv run bmxv demo
uv run --locked pytest -q
```

Use `bmxv schema` for the import format and `bmxv --help` for all commands. [MIT license](LICENSE).
