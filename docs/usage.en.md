# How to use BookmarXiv, by situation

[한국어](usage.md) · [English](usage.en.md) · [日本語](usage.ja.md) · [简体中文](usage.zh.md)

[README](../README.en.md) · [User guide](guide.en.md) · [Setup steps for agents (Korean only)](../SETUP.md)

Short recipes for the things you'll do most often. Not installed yet? Start with [choosing how to collect](../README.en.md#collect).

| What you want to do | How |
| --- | --- |
| **Collect** · [Leave it to Grok Bot](#grokbot) | Connect the X plugin to Grok Bot and ask it to organize your bookmarks. |
| **Collect** · [Collect automatically with the X API](#auto) | Connect once with `bmxv --lang en auto connect`. |
| **Collect** · [Paste a single post](#add) | Give your AI the link and text, and ask it to save the post. |
| **Collect** · [Process many posts at once](#batch) | Put them in a file and review it with `bmxv sync`. |
| **Collect** · [Filter by your own rules](#rules) | `bmxv rules --set` |
| **Use** · [Get suggestions while you work](#work) | Run `bmxv --lang en skill install` once, then work as usual. |
| **Use** · [Browse your saved tips](#browse) | `bmxv topics` → `bmxv show TOPIC_ID` |
| **Use** · [Record how a tip worked out](#decide) | `bmxv decide pass TIP_ID` or `fail` |

> Enter commands marked **Terminal** in your terminal app. Paste text marked **Ask your AI** into a chat with the AI that set up BookmarXiv for you. If the `bmxv` command isn't found, run `uv tool update-shell` and reopen your terminal.
>
> Output is in Korean by default. For English, add `--lang en` right after `bmxv`, or set the environment variable `BMXV_LANG=en`.

## Collect

Whichever method you use, tips go into the same private archive, `BookmarXiv-archive`. What you need for each is in the [README](../README.en.md#collect).

<a name="grokbot"></a>

### Leave it to Grok Bot

You need an X subscription that includes Grok Bot, and may need X API credits. The first time, paste the setup prompt from the [Grok Bot guide (Korean only)](grokbot.md) to have it handle everything from installation to a trial with 5 posts. You can hand the prompt to Grok Bot as is, or ask it to reply in English. Then continue in the same conversation like this.

**Ask Grok Bot**

```text
Review just 5 more new bookmarks the same way and save them to my archive.
Do not change my bookmarks or post to X.
Tell me how many posts were kept, skipped, and deferred, then stop.
```

The prompt for a routine that does this automatically every day is also in the [Grok Bot guide (Korean only)](grokbot.md). The full process hasn't been tested in Grok Bot with the current version yet.

<a name="auto"></a>

### Collect automatically with the X API

This method works without Grok Bot. Connect once, and GitHub reads new bookmarks every 6 hours and Claude reviews and saves them. You need an X developer app with API credits, plus a Claude subscription or API key. The feature isn't in the v0.4.0 package, so you need to [install the development version](../README.en.md#x-api). It hasn't been tested with a real account yet.

**Terminal**

```sh
bmxv --lang en auto connect
```

To stop, run `bmxv auto off`. To turn it back on, run `bmxv auto on`. [Details (Korean only)](auto.md)

<a name="add"></a>

### Paste a single post

This method doesn't use the X API. You copy the link and text yourself and hand them over.

**Ask your AI**

```text
Save this post to my archive.

Post link =
Post text =
```

[Install the skills](#work) first so the AI knows what this means. When it finishes, it tells you which tips it kept and what it left out. If you paste the same post again, it is reviewed again and uses more of your AI quota. Only `bmxv sync` skips posts it has already reviewed. If you don't use the skills, start with `Read SETUP.md in github.com/agdal1125/BookmarXiv and add this post to my archive.` and include your X handle. SETUP.md is written in Korean only, so ask the AI to reply in English if needed.

<a name="batch"></a>

### Process many posts at once

If you have a lot of posts, put them in one file and review them 5 at a time. To collect them, follow [how to make the file](guide.en.md#import). Automatically scraping X pages requires prior written permission from X, even for your own account. [Automatic collection](#auto), which uses the official API, works differently.

**Ask your AI**

```text
Run bmxv --lang en curator in the terminal and read how to review,
then review the posts in this file 5 at a time and save them to my archive.
File location =
After every 5 posts, tell me how many posts were kept, skipped, and deferred, then stop.
```

Check progress in the terminal with `bmxv sync --status`. `in_progress` means there are posts left, and `partial` means some posts had errors or were deferred. To repeat this at a set interval, see [Update regularly](guide.en.md#sync).

<a name="rules"></a>

### Filter by your own rules

Write down what to keep and what to leave out, and it applies from the next review.

**Terminal**

```sh
bmxv rules --set
```

Type your rules, enter a single period (`.`) on a new line, and press Enter. For example:

> Keep steps I can follow right away and the original prompt text. Leave out launch promotions and unsupported performance numbers.

Check your rules with `bmxv rules` and clear them with `bmxv rules --clear`. `--set` replaces all existing rules. After you change or clear your rules, the next `bmxv sync` reviews the bookmarks you provide again from the beginning, so AI usage may go up. Tips you've already saved aren't removed automatically, even if they don't fit the new rules.

## Use from any AI

It doesn't matter which AI collected the tips. The steps below are for Claude Code and Codex. Other apps that support MCP can be [registered manually](guide.en.md#clients).

<a name="work"></a>

### Get suggestions while you work

Run this once in a terminal. You need v0.4.0 or later, an existing archive, and Claude Code or Codex. If you have an older version, [update it](guide.en.md#start) first.

**Terminal**

```sh
bmxv --lang en skill install
```

From then on, open `claude` or `codex` as usual and ask for work. When a tip would improve your request, the connected AI is instructed to show you the source and a suggested prompt, then wait for you to choose **accept, edit, or keep original**. If there's no relevant tip, or your request already covers it, the AI starts right away. For simple questions, it answers with the source and status attached.

- A skill is a set of instructions that tells the AI how to use your archive. The AI decides when to use it, so it may sometimes skip it. If so, ask it to "check my saved tips too."
- To install for one app only, add `--app claude` or `--app codex`. To uninstall, run `bmxv skill remove`.
- To connect a single conversation without the skills, start with `bmxv --lang en claude` or `bmxv --lang en codex`.
- Even without an archive, you can try `bmxv --lang en claude --demo` to connect fictional tips. Your own archive isn't connected in this mode.
- We haven't yet tested whether the skills start on their own in real, signed-in Claude Code and Codex conversations.

<a name="browse"></a>

### Browse your saved tips

The easiest way is to open `BookmarXiv.md` in your private `BookmarXiv-archive` repository on GitHub. In the terminal, list the topics first, then pick one.

**Terminal**

```sh
bmxv topics
bmxv show interview-notes
```

Replace `interview-notes` with a topic ID from the list. With `--lang en`, the result looks like this.

```text
# interview-notes

- **untested** (checked 2026-12-28): Record each customer quote verbatim with its speaker and source. Write "not stated" instead of inventing missing details.
  - Tip ID: `trace-quotes`
  - Source: <https://example.invalid/bookmark/3>
```

Saved tips are not translated automatically. They stay in the language they were saved in.

The label in front of each tip tells you how far to trust it.

| Label | Meaning |
| --- | --- |
| **verified** | The reviewing AI found support in independent public sources. `bmxv` only checks the format of the evidence links, so this is neither a guarantee nor a sign that the tip was tested hands-on. Open the links for anything important. |
| **untested** | The method is specific, but it hasn't been tested yet. |
| **tested** | You tried it and recorded that it worked. |

Tips whose sources disagree are left out of suggestions and appear only in `bmxv review`.

<a name="decide"></a>

### Record how a tip worked out

First, run `bmxv review` to see tips that are untested or in dispute. The first line for each tip shows `topic / status / tip ID`, in that order. For tips in dispute, a conflict name appears in place of the status, so compare the tips that share the same name.

**Terminal**

| Situation | Command |
| --- | --- |
| Tried an **untested** tip and it worked | `bmxv decide pass TIP_ID` |
| Tried it and it didn't work | `bmxv decide fail TIP_ID` |
| Picking one of several conflicting tips | `bmxv decide choose TIP_ID` |
| Don't need this topic | `bmxv decide remove-topic TOPIC_ID` |

`fail` removes that tip, `choose` removes the ones you didn't pick, and `remove-topic` removes every tip in the topic. All of them are blocked from coming back in. A similar tip in different wording can still be added after a `fail`, though. **None of these three can be undone with a command**, so check the ID before you run one.

<a name="next"></a>

## Coming in the next release

These features and [automatic collection with the X API](#auto) are not in the v0.4.0 package. They will be available from the next release. To try them sooner, [install the development version](../README.en.md#x-api).

- **Collect and sort** · `bmxv clip` gathers copied posts into a file, and `bmxv triage` moves the more useful-looking posts to the top before you send them to an AI. The order is a guess based on words, not a fact check.
- **Search your archive** · Search tips with `bmxv find` and see an overview with `bmxv stats`.

## When you're stuck

- **I can't see my tips** · Check that they were saved with `bmxv sync --status`, then see [Troubleshooting](guide.en.md#help).
- **What is stored where?** · See [Archive and privacy](guide.en.md#faq).
- **Does it cost anything?** · BookmarXiv is free. Reviews use your AI quota, and automatic collection also uses X API credits. Grok Bot needs a subscription and may use credits. [Estimate the cost](guide.en.md#cost)
- **I want to use it on another computer** · Install `bmxv` and the GitHub CLI (`gh`) there, sign in with the same GitHub account, and run `bmxv topics`.
