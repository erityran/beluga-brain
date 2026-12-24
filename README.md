# Brainery

[![tests](https://github.com/erityran/brainery/actions/workflows/tests.yml/badge.svg)](https://github.com/erityran/brainery/actions/workflows/tests.yml)

Not a second brain. The whole one.

Every new chat with an AI can feel like meeting a stranger. You explain who you are, what you were doing and where you left off. Brainery was made to end that. It's a folder on your own computer where your agent keeps what it learns about you, your projects and your decisions. The next chat can pick up where you stopped.

- Plain notes you can read and change.
- Search that finds a line in your language.
- An undo helper for recent edits.
- A few good habits that travel from chat to chat.

## Start

Paste this one sentence into Claude Code.

> Get Brainery from https://github.com/erityran/brainery in a separate folder, or use my local copy, and follow its SETUP.md with me.

You need **Claude Code on this computer** and **Python 3.9 or newer** for the engine. Use a local session in the desktop app or terminal. A cloud session or web chat can't see your local folder. Want to skip Python? Start with plain notes and add the engine later.

It runs on Windows, macOS and Linux. Every change is tested on all three, with Python 3.9 and 3.14. A whole setup talk has only been tried on Windows so far, so please open an issue if something feels off on a Mac or on Linux.

The **check word** is a short phrase made just for this folder. It reaches the agent when the folder opens. Start a new chat there and ask “What do you know about me, and what is the check word?” The agent should tell you the phrase and run a check. That tells you whether the next chat picked up your notes and rules.

## What happens on its own?

Claude Code runs small local commands called hooks when it trusts the folder and allows them. They supply your background and rules, show up to five open topics and coming dates, and match English and Turkish phrases to more rules. Automatic undo covers the agent’s Write and Edit tools, not shell commands, and Claude Code has its own rewind.

**The agent decides what to write.** It has instructions to save useful facts, ask before replacing a conflicting fact and add search words after a miss. It can forget or misunderstand. Say “remember that”, “don't remember that” or “what was I working on?” Open the files to see what it kept.

Brainery sends nothing over the network. What the agent reads in a chat can go to the AI company that runs it. Keep sensitive material out. Anyone with access to this folder may see old copies too.

## Set up from a local copy

If the download is unavailable, use an unpacked release you trust. Keep it separate from your notes. Follow [the setup conversation](SETUP.md) or run the terminal interview. No extra Python packages are needed. The engine uses SQLite FTS5.

From the release folder try `py -3 -B brainery/setup.py detect --target "../my notes"` on Windows or `python3 -B brainery/setup.py detect --target "../my notes"` on macOS and Linux. Replace the destination with your folder. Keep its full path at 150 characters or less.

**PY means the full Python path printed by detect.** Replace PY with that quoted path in every example. In PowerShell put & before it. Setup keeps it in local settings. The next chat gets it at startup.

```text
PY -B brainery/setup.py --target "../my notes"
```

Enter and ok accept the displayed default. Check the preview. Ask for List for details. For a read-only preview use `plan` before `--target`. Add `--light` for notes alone. Rerun normal setup to add the engine, or after moving the folder or changing Python. It keeps your notes. Ask the agent to apply skipped answers separately.

## Try it

From the installed folder use the Python path from startup or `.claude/settings.local.json`.

```text
PY -B -m brainery.check
PY -B -m brainery.ask quartzpinewheel
PY -B -m brainery.undo list
PY -B -m brainery.undo last --chat CHAT --dry-run
PY -B -m brainery.undo undo BATCH
```

With many notes, use `--build-index` on setup or run `PY -B -m brainery.ask --refresh` after a big import. The first build can take a few seconds. Search checks for changes on each question. Look for `knowledge/setup-check.md`. The check includes startup proof, links, parents, rules and possible secrets. It names unreadable files and skips them. Link problems in your own notes get a NOTE. Possible credentials make the check fail. Review any .env or possible exposure before sharing. Filters can miss secrets and flag harmless numbers.

Say “undo the last answer” to preview this chat's latest recorded changes. CHAT is the short undo ID from startup. With no ID, `last` lists three recent answers and changes nothing. Use the BATCH printed by the preview after you agree. A later edit stays in place. Ask about a skipped file before trying `--force FILE`. Automatic copies expire after 14 days. Files that look like credentials may have no copy. Keep your own backups.

In a Git project, use a separate folder if you can. Otherwise setup adds local exclusions for your notes, projects, sources, archives, settings and backups. They stay after removal. Already tracked files can still travel. Look at the plan before you decide. Sharing ordinary notes needs a separate choice.

## Find your way around

- [The index](template/knowledge/index.md) points to your notes. Existing folders get a short map. Decisions go in `knowledge/decisions/`. Steps with dates go in `brain/Journal.md`. Start a line with YYYY-MM-DD. Put `[x]` before the date or `Done` or `Bitti` right after it to finish.
- Your background and preferences live in `brain/Core.md` and `brain/Rules.md`. Personal rules win except for [B1](brainery/rules-base.md). Add a line such as `Off: B4` to turn off one of the other defaults.
- [Add a rule](template/brain/Rules/README.md) using words you type. [The guide](brainery/guide.md) covers more languages, search, undo, privacy, updates and removal. [Small tips](brainery/tips.md) arrive one at a time. Say “no more tips” to stop them.
- The [examples](examples/knowledge/index.md) stay in the release. Other local agents can follow [AGENTS.md](template/AGENTS.md) by hand. Only an agent running the configured hooks gets automatic context and copies.

## Old notes and chats

Ask to import a notes folder, Claude Code terminal chats or a ChatGPT export. Counting stays local. Choose what the agent may see. Review five claims at a time. Enter saves none. Approved lines go in a dated note marked as unverified. Original files stay where they are.

## Update or remove

Say “update my brain” or “remove Brainery”. Check the preview. Updates refresh marked blocks and leave a .new suggestion when a release changes something you edited. Removal preserves your notes and edits. It leaves recovery data in `.brainery/` and `.brainery-removed/` and prints a restore command. Keep these folders private. They can contain a search index, old settings and copies of deleted text. Check exclusions before using Git.

## A dolphin beside your prompt (optional)

![The dolphin working, waiting for you and asleep](mod/states.png)

A small add-on for Claude Code. It sits in the free space beside the message box. In a narrow window it becomes one row above it.

- **Cache.** For about an hour after an answer Claude Code can reuse what it already read, so your next message costs less. The minutes count down.
- **Context.** Everything this chat has held, with the parts Claude Code compacted since you installed the add-on.
- **Week.** How much of your weekly limit is used. `+10` means you are 10 points ahead of an even pace, `−10` means you have 10 in hand.
- **The dolphin.** It swims while something runs and sleeps when nothing is open. A question mark over its head means the chat still waits for you, so don't archive it yet. It guesses this from the last lines of the answer.

Not a dolphin person? Ask your agent for a cat, a robot or anything else. The mascot is a few lines of letters, one for each pixel.

In a terminal chat type

```text
/plugin install brainery-band --marketplace erityran/brainery
```

In the desktop app press + next to the prompt, then Plugins, Add marketplace with `erityran/brainery`, then Add plugin. English and Turkish are built in. With an API key set the cache time to 5 minutes. The add-on is new, sends nothing anywhere and uses no model. Brainery works without it.

## Experimental

[Ideas we are still trying](experimental/README.md) live in their own folder. None is proven, and setup never installs them.

## Tests and license

Run `PY -B -m unittest` from the release root. Tests use disposable folders. [MIT](LICENSE), © 2026 erityran. Thanks to [avenoxbeyin](https://github.com/avenoxai/avenoxbeyin) for the startup idea and [brainwarden](https://github.com/nikolajhellhoeflinger/brainwarden) for asking before reading and again before saving.
