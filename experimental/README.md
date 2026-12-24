# Experimental

**Nothing here is proven or approved.** Setup does not install it and Brainery works without it. Try a piece only if you're curious, on work you can redo.

## Output filter

Long command output fills a chat. [output_filter.py](output_filter.py) puts the whole output in a file and shows the agent the start, the end, lines that look like errors, and the file's path. Commands that read a file stay whole, unless you add `--all`. It is one hook, with no tools and no second memory. The idea comes from [Context Mode](https://github.com/mksglu/context-mode). No code was copied.

**What we know.** We replayed it on one week of our own chats, 207 of them. It has never run in a live chat.

| | Careful (default) | `--all` |
|---|---|---|
| Long outputs shortened | 156 of 1,512 | 1,512 of 1,512 |
| Command output saved | 5% | 51% |
| Next step used a word that would have been hidden | 4% | 2% |

The last row is a lower limit. It only sees the very next step and only long words. Shorter output is not the same as a smaller bill: we estimate that even the best case saves less than 6% of a whole week's use, because most of the cost is the chat itself.

**What can go wrong.** A line you needed is hidden and the agent answers without it. The saved files can hold anything a command printed, secrets too. They stay on your computer, in `.brainery/outputs` or the system's temporary folder, and files older than two days go the next time the filter saves one.

**Try it.** Copy the file into `brainery/` in your folder. Add this to `.claude/settings.local.json`, next to the other `PostToolUse` entries. PY is the full Python path that is already in that file.

```json
{"matcher": "Bash|PowerShell", "hooks": [{"type": "command", "command": "PY", "args": ["-B", "FULL PATH/brainery/output_filter.py"]}]}
```

For the bolder version add `"--all"` at the end of `args`.

**Stop it.** Remove that entry.
