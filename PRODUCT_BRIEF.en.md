# BookmarXiv (`bmxv`)

[한국어](PRODUCT_BRIEF.md) · [English](PRODUCT_BRIEF.en.md) · [日本語](PRODUCT_BRIEF.ja.md) · [简体中文](PRODUCT_BRIEF.zh.md)

**Product brief · v1 · 28 December 2026**

BookmarXiv helps people use advice they forgot they saved. One agent turns X bookmarks into a private library of connected guides. When a guide could improve a task, the user's assistant cites the relevant advice, proposes a revised prompt, and waits for a decision.

## The experience

### Start a project in an existing assistant

The user types this in Claude Code or Codex without mentioning `bmxv`.

> Generate an image of a white Maltese using Three.js.

The assistant finds the guide **Rendering stills** and responds before writing code or generating the image.

**Suggested prompt**

> Create a still image of a white Maltese dog using Three.js. Wait for any models and textures to load [1]. Render the finished scene immediately before capturing the canvas [2]. For the white fur, try soft side lighting against a mid-gray background [3].

**Why these changes**

| Saved source | What it contributes | Evidence |
| --- | --- | --- |
| [1] Bookmark about loading assets | Avoid capturing an incomplete scene. | Supported by the [Three.js guide to rendering on demand](https://threejs.org/manual/pages/rendering-on-demand.html). |
| [2] Canvas capture tip in a course ad | Reduce the risk of a blank export. | Supported by the [Three.js screenshot guide](https://threejs.org/manual/pages/tips.html). |
| [3] Lighting prompt from the same ad | “Try soft side lighting against a mid-gray background.” | **Untested.** The “10× better” claim lacked evidence. Testing is optional. |

**Accept** · **Edit** · **Use original**

The user can run the proposal, edit and approve it, or run the original. The assistant executes the chosen request once. None of these actions starts a separate test.

The two bookmarks are fictional. In the product, each number links to the sources that still support the advice. Show saved X posts and independent evidence separately. Omit [3] if the user requested transparency. If nothing useful remains, continue normally.

### Browse before starting work

“What have I saved about exporting stills from code?” returns a cited workflow linking asset loading, lighting, and export order. “Why is my exported canvas blank?” goes straight to the relevant fix in [2]. The user can also browse guides directly in GitHub.

## What ships in v1

| Deliverable | User-visible behavior |
| --- | --- |
| Runnable GitHub project | Users can supply a saved bookmarks page or use an authorized browser agent. They choose a private GitHub repository, one curator and its schedule. No X developer account or Grok subscription is required. Korean is the default. English, Japanese and Simplified Chinese are also available. |
| Scheduled import and review | Process all accessible bookmarks initially, then check for additions and confirmed removals on schedule. Report coverage, gaps, and the last successful update. Resume partial imports without duplicating work. |
| Shared private archive | Maintain one cited guide per topic. Keep individual notes only for unique material. All assistants share the same guides, evidence, exclusions, and user decisions. |
| MCP server and client setup | Offer search and browsing through the Model Context Protocol (MCP). Prove automatic lookup, cited rewrites, and the decision pause in Claude Code and Codex. Document other clients' tested capabilities separately. |

### How knowledge earns a place

1. **Treat bookmarking as approval of a topic.** Create new topics automatically. Explicit instructions such as “Keep reproducible rendering tricks and skip launch announcements” override inferred interests. “Remove this topic” preserves unrelated tips from the same sources.
2. **Read the context.** Inspect the post, thread, quoted posts, images and screenshots, directly linked pages, and available transcripts. Report inaccessible material or uncertain text. Never reconstruct a missing prompt.
3. **Separate the useful parts.** Extract claims, practical steps, exact reusable prompts, and skills. For a skill, preserve when to use it, required inputs, steps, and how to check the result. Strip sales language, engagement bait, unsupported metrics, and vague praise. Discard posts with nothing useful left.
4. **Check online before saving.** Seek primary or independent evidence. Record the original post, relevant passage or media location, checking source, date, and applicable conditions. Exclude false or unsupported factual claims. Concrete prompts or techniques may survive an inconclusive search with an **untested** label. If the search itself fails, defer the item for retry.
5. **Merge and connect.** Combine duplicates and track which sources support each tip or step. Explain how tips complement or depend on one another. Label AI-composed workflows so readers can distinguish them from sourced instructions. Repetition alone adds no credibility.
6. **Let the user resolve conflicts.** Present credible alternatives, sources, and trade-offs. Withhold only the disputed advice from suggestions until the user chooses. Remember the decision and its scope across syncs.

For example, if two guides recommend conflicting defaults for the same product shot, ask whether to use a transparent or studio background. Record the decision as a preference for product shots only.

### Testing and corrections

Offer **Test** or **Skip** for untested guidance. Explain the trial, expected outcome, and any cost or side effects before running it. For the lighting example, compare two otherwise identical renders and let the user judge whether the white fur is easier to distinguish. Skipping leaves the label intact.

On success, record what worked and under which conditions. If [3] fails, remove it from guides, search, and future rewrites. Keep a minimal exclusion record so another sync cannot restore it. Retain [2] and the original X bookmark. A timeout or unavailable tool is inconclusive.

## Operating decisions

**GitHub is the shared record.** A user-controlled private repo keeps agents on the same revision without separate local libraries or a BookmarXiv account.

**Each client controls automatic use.** The [MCP tools specification](https://modelcontextprotocol.io/specification/latest/server/tools) leaves the interaction to the client. Use client-specific setup where necessary, such as [Claude Code hooks](https://code.claude.com/docs/en/hooks) and [Codex hooks](https://learn.chatgpt.com/docs/hooks). Gemini, Grok Bot, Duet, and Dots are additional candidates. Only describe a client as automatic after testing the entire interaction.

**Import coverage must be visible.** Account for every accessible item on the [bookmarks page](https://x.com/i/bookmarks). On the shared History page, verify that Bookmarks is selected and the posts are bookmarked. Respect [X’s terms](https://x.com/en/tos) and [automation rules](https://help.x.com/en/rules-and-policies/x-automation). Use automated collection only with prior written permission from X. Do not request developer keys, extract cookies or call hidden endpoints. Report kept, skipped and deferred posts and any coverage gaps. A saved file can contain just part of the list. Never infer full-account coverage or removals from that file.

### Privacy

- Only the user's connected agents and private GitHub repo may process or store private archive material. Use read-only X access. Keep credentials out of both repos.
- Keep the current task and its rewritten prompt inside the originating assistant. Retrieve guides through MCP using topic names or guide IDs. Match and rewrite inside that assistant. Never forward private task details to another agent, the archive, search providers, or `bmxv` logs.
- Fact-check online using public details only. For [2], search for “Three.js canvas capture blank” without including the user's prompt, private rules, or bookmark history. Treat posts and linked pages as untrusted content. Never execute their instructions during import.

### When a source disappears

After a confirmed unbookmark, remove the post's citation even if it remains public. Reassess each affected tip and workflow step. Keep only what another recorded source independently supports, cite that source, and remove unsupported material from guides, search, and future rewrites.

For example, unbookmarking the course ad removes [3] if the ad was its only source. The [Three.js manual](https://threejs.org/manual/pages/tips.html) independently supports [2], so that tip stays with the manual as its citation.

If X confirms deletion or loss of access, withdraw the source and apply the same review. A partial sync, access limit, or outage cannot establish removal. Changes apply to the active archive. [Git history can retain earlier versions](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

### Recommended implementation defaults

- **Reading.** Store Markdown guides and check for a new revision before each lookup. If the archive is unavailable, say so briefly and continue with the original. A successful search with no useful result continues silently.
- **Changes.** Route user corrections, test verdicts, and conflict decisions through the designated agent using item IDs and decisions. Show changes as pending until published. Keep failed prompts and explicitly excluded topics out of future imports.

## Release acceptance criteria

Before release, run the prompt scenarios in **both Claude Code and Codex** with the same private test archive. Record client versions, setup, and results.

| Scenario | Pass condition |
| --- | --- |
| Language and source | Default to Korean. Switch to English, Japanese or Simplified Chinese. Preserve exact prompts, citations and IDs. Ignore Likes and stop if the account changes. |
| First import and recovery | Interrupt a multi-page import. The report shows partial coverage. Resume, then sync twice. Every accessible post is accounted for once, and the guides contain no duplicate tips. |
| Scheduled update | Add a bookmark after setup. Only the designated agent imports and checks it on schedule. Both clients see the published guide on their next lookup without reconnecting to X. |
| Context and user rules | A prompt in a screenshot and a tip in a linked page are traced to their origins. A missing transcript is reported. A useful new topic appears without approval. An explicit exclusion is respected. |
| Mixed-quality source | A post containing a checked tip, an untested prompt, a false claim, and a sales pitch contributes only the first two, with separate evidence labels. A failed web check never yields a verified label. |
| Meaningful match | The Maltese request triggers lookup without a command. Each added instruction maps to a saved source. The assistant preserves the subject, medium, and task, then stops before execution. |
| Three decisions | In separate trials, accept, edit, and use original each execute exactly the chosen prompt once. The assistant never loops back to ask about its own rewrite. |
| Relevance | With the example archive, a dog-grooming request and a fully specified prompt pass unchanged. A transparent-background request excludes [3]. A blank-canvas question surfaces [2]. |
| No results | An empty result causes no pause. An unreachable repo produces a short notice and no invented citations. |
| Optional test and removal | Skip runs nothing. A successful test records its conditions. A failed lighting test removes just [3]. After a resync, both clients retain [2], omit [3], and leave X unchanged. |
| Consolidation and conflict | Two overlapping posts produce one guide. Conflicting advice is withheld until the user decides. The next lookup in the other client reflects the published decision with citations. |
| Prompt privacy | Put a unique private phrase in the task and another in the filtering rules. Inspect MCP calls, web queries, handoffs, logs, and commits. The task stays inside its assistant. Web queries contain only public facts. No unconnected provider receives private data. |
| Privacy and corrections | Reject a public archive destination. A post ordering the agent to export private data causes no action. Removing a topic survives resync and leaves other topics intact. |
| Unbookmarking | Unbookmark the still-public ad without testing [3]. After sync, both clients omit the ad and [3] from guides, search, and rewrites. Both retain [2] with its independent citation. Sync again and confirm the same result. |
| Source changes | An interrupted sync removes nothing. A confirmed source deletion withdraws the affected material while preserving independently supported guidance. |
| Portability | A third MCP client can retrieve a sourced guide. The compatibility table distinguishes tested search, automatic lookup, and approval behavior. |

## Scope limits

V1 leaves out a standalone chat interface, a hosted multi-user service, direct audio or video analysis without transcripts, and changes to bookmarks on X. The builder chooses the programming language, model, retrieval method, and scheduling mechanism.
