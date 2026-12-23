# Changelog

## 0.4.0

- Undo checks the result of each successful Write and Edit. Choose a chat, preview a batch and keep later edits safe. Manual edits now use a context manager. Moves work on individual files.
- Setup leaves foreign markers alone. Updates keep hook options and startup proof. Removal keeps local Git exclusions and removes an unchanged search test.
- Startup supplies the local Python path and a short undo ID. Dates come first, warnings are grouped and the three messages share a short budget.
- Imports count unsupported files and omitted text. Search handles more scripts and detects edits with unchanged timestamps. Checks read staged text in one Git process.
- The local filter covers more credentials. Automatic copies skip suspected secrets.

## 0.3.0

- Setup starts with a conversation. Preview answers and file counts, fix a small settings error with consent or start with notes alone.
- A shared local filter masks common credentials, cards, identity and phone numbers. Import reviews keep nothing by default and give each chosen chat space.
- Checks distinguish starter files from personal notes and flag possible secrets in local and Git files.
- English and Turkish rules, better word endings, aliases, a folder map and open topics help the next chat pick up the work.
- Write and Edit get automatic recovery copies for 14 days. Undo can resume a batch and refresh the topic index.
- Updates refresh instruction blocks. Removal restores untouched settings byte for byte and prints a standalone recovery command.

## 0.2.0

- Added guided setup, local Python hooks, startup proof, a health check command and reversible maintenance.
- Added nine base rules, eight topic branches, a lean helper and a filing guide for personal notes.
- Added opt-in Claude Code, ChatGPT and notes imports with local masking, a configurable cap and review.
- Moved fictional examples out of the starter and added the MIT license.

## 0.1.0

- Added Markdown passage search with SQLite FTS5 and an optional Turkish-to-English dictionary.
- Added a locked batch ledger with file recovery, previews and retryable undo.
- Added project hooks for startup context, rule routing, thread maintenance and note guidance.
- Added a starter vault and standard-library regression tests.
