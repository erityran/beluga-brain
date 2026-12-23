# Brainery

Coding agents can lose track of decisions between chats, and loading every note into each chat takes up context. Brainery keeps those decisions in Markdown, searches for the relevant passage, and gives Claude Code the rules that match the task. Other agents can follow `AGENTS.md` and use the same search and undo tools.

```mermaid
flowchart LR
    C[Claude Code] --> H[Project hooks]
    H --> S[Core and general rules]
    H --> R[Matching rules and thread areas]
    A[Agent reading AGENTS.md] --> R
    C --> Q[ask]
    A --> Q
    Q --> F[(SQLite FTS5)]
    N[Markdown notes] -->|refresh on query| F
    D[Optional dictionary] --> Q
    B[Batch] -->|change| N
    B --> L[Ledger and file copies]
    L -->|undo| N
```

## Quick start

Open **Claude Code** in the folder where you want to keep your notes. Paste this sentence.

> Download the latest Brainery release from https://github.com/erityran/brainery into a temporary folder, then follow its SETUP.md to set up a brain in this folder.

Review the changes and trust only a folder you recognize. Open a new chat there and ask “What do you know about me, and what is the check word?” Then say “Check my brain”. A web chat cannot run project hooks. Other local agents can read [AGENTS.md](template/AGENTS.md) manually.

### Terminal setup

Use Python 3.9 or newer with SQLite FTS5. From a separate release folder run one of these commands, replacing the destination with your own folder. No extra packages are needed.

```sh
# Windows
py -3 brainery/setup.py --target "../my notes"
# macOS or Linux
python3 brainery/setup.py --target "../my notes"
```

Enter accepts each default. Review the preview before you approve. For a read-only check use `detect` or `plan` before `--target`. [SETUP.md](SETUP.md) has the questions and fixes. Setup validates both project settings files and adds [exec-form hooks](https://code.claude.com/docs/en/hooks) to `.claude/settings.local.json`. The hooks use the tested interpreter’s full path. No shell is needed. Start in the installed folder. If it moves or Python changes, rerun setup.

In the installed folder, use your working Python command in place of `python` below.

```sh
python -m brainery.check
python -m brainery.ask quartzpinewheel
python -m brainery.ask --refresh
```

Look for `knowledge/setup-check.md`. Search refreshes on every query and returns up to six excerpts with line numbers and four more paths. The fictional backup and release notes live in [examples](examples/knowledge/index.md). They do not ship in your vault.

## What belongs where

[The index](template/knowledge/index.md) maps each kind of information to a file. Personal background, rules, active topics and dated steps live in `brain/`. Knowledge notes have one parent. Save decisions in `knowledge/decisions/`, unresolved problems in `knowledge/problems.md` and project-specific guidance next to the project. Keep `knowledge/private/` for the person alone. Raw sources and faithful text copies stay separate from finished work.

The release manages its code, guide, base rules, eight [rule branches](brainery/rules/), lean helper and skill. Your files stay yours. Personal rules win over defaults except B1. A line containing just `Off: B4` disables B4. Project hooks are pinned to their own vault. For search and undo from a separate code folder you can set `BRAINERY_ROOT` to an absolute vault path.

## Old material and maintenance

Old material is off by default. Before import, remember that anything shown to the agent goes to its AI provider. Masking catches common secrets but can miss others. Use `python -m brainery.setup import review --source claude` for a local interactive review. For a ChatGPT ZIP or notes folder use `--source chatgpt --path FILE` or `--source notes --path FOLDER`. Explicit selection is required. The default `import extract --cap 30000` budget estimates one token per three characters. The preview stays in memory. Confirmed items go to a dated, unverified note.

Ask “Update my brain” or “Remove Brainery”. Both have a preview. Updates leave a `.new` copy beside edited managed files. Removal moves unchanged managed files to `.brainery-removed/` and leaves personal notes in place. See [the command guide](brainery/guide.md) for manual use, retention and consent.

## Keep context small

- Put stable background in `brain/Core.md` and general instructions in `brain/Rules.md`. Separate startup hooks supply both and [the base rules](brainery/rules-base.md) at the vault root. A subproject gets only the core at startup.
- Add a Markdown branch under `brain/Rules/` or an area under `brain/Threads/`. Put comma-separated headers in the first 12 lines, as in [the release branch](examples/brain/Rules/Release.md).
- One `Trigger:` word gives a hint. Two distinct matching words, a phrase, a `Strong:` term or a whole-message `Exact:` match load the branch. `Exclude:` filters misleading prefixes. Terms of three characters or fewer match whole words. A nested branch also loads its parent first.
- Matching branches normally load once per chat. Later matches point to the file. The router caps context at 9,500 characters and retries overflow once on the next prompt if it has no strong topic.
- Start an active topic with `- **Topic**` in its area file. The startup hook refreshes the marked section of `brain/Threads.md`. Run `python -m brainery.hooks.threads` to inspect it or add `--write` to update it.
- Give knowledge notes a `Parent:` link near the top. The write hooks remind agents about style and missing links. They do not enforce edits.

## Add a language

Search uses the original words and any translations from `brainery/dictionary.*-en.txt`. To add Spanish, for example, create `brainery/dictionary.es-en.txt` with a line such as `respaldo copia : backup snapshot`. Each word on the left adds the words on the right. No dictionary is required. Search folds accents and compares the first five letters, so unrelated words can match. Words longer than six letters also count as a whole, which keeps rare names easy to find.

## Record and undo a change

Only changes recorded through `Batch` have a history. Try this inside the starter vault. It moves the search check temporarily and prints the batch ID.

```sh
python -c "from brainery.undo import Batch; b = Batch('draft'); b.move('knowledge/setup-check.md', 'knowledge/draft.md'); print(b.id)"
python -m brainery.undo list
```

Replace `BATCH_ID` with the printed value. Review the steps, preview the reverse order, then restore the note.

```sh
python -m brainery.undo show BATCH_ID
python -m brainery.undo undo BATCH_ID --dry-run
python -m brainery.undo undo BATCH_ID
```

In scripts, call `b.edit(path)` **before** editing or deleting an existing file and `b.new(path)` **after** creating a file. The methods `b.move(source, target)` and `b.prepend(path, line)` perform the change themselves. Use `b.record_move(source, target)` only for an external move to a previously unused exact path.

Undo runs backwards. It saves displaced edits and newly created files under `.brainery/undo/BATCH_ID/`. Match the `recovery` name in `show` to the original step. A dry run lists steps and warnings without predicting all filesystem conflicts. Exit code 1 means no pending work, and 2 means some steps were skipped. Resolve the conflict and rerun the same command to retry pending steps.

## What was measured

These are results from the owner's own vault. The public starter uses different notes and a smaller dictionary. Its test suite checks behavior and does not reproduce these measurements.

| Check | Observation in the original vault |
| --- | --- |
| Undo attack cases | 6 failed out of 28 on the first version. After the fix, 33 of 33 were clean. |
| Ledger under 12 parallel jobs | About 10 % of log lines were lost before the fix and 0 after. |
| Search on 44 hard questions | Another model saw the notes but had to avoid their words. The right note appeared in the top six for 19 questions before the dictionary and 30 after. |
| Search with agents | 20 questions, 10 for Claude Opus 5.6 and 10 for Claude Sonnet 5.6. All 20 answers were right. |
| Five questions, one run each | With search, 2-5 lookups and about 30 s. Without it, 10-20 lookups and 44-105 s. These timings are rough. |
| Rule text in a chat | Total rule text fell from about 45,000 to 27,800 tokens. Only the matching branch is loaded. |
| Lean helper at startup | About 19,000 tokens for the lean helper compared with 60,000 for the general helper. |

## Limits and privacy

- Search reads the first 400,000 characters of each UTF-8 Markdown file. It uses file size and modification time to detect edits. If both stay unchanged, remove `.brainery/search.db` while search is idle and run `--refresh`.
- Dot-prefixed paths, linked folders and common generated folders are skipped, including `private`, `logs` and `backups`. These filters are no security boundary. Check the notes you expose to an agent.
- Keep `.brainery/` private. It contains a local index, hook state, the ledger and file copies. Backups can contain deleted secrets. They persist until you remove them. Never discard the ledger or backups you still need.
- Use a trusted local vault on one filesystem. The lock protects ledger writes. Concurrent edits to the same file and crashes between a change and its log entry can still lose work. Undo can replace later edits and leave empty directories. Keep independent backups.
- Hooks depend on the agent running the configured commands. Search and undo work independently of Claude Code.

Run `python -m unittest` from the repository root to check the port in disposable vaults.

## License

[MIT](LICENSE). Copyright (c) 2026 erityran.

## Thanks

Thanks to [avenoxbeyin](https://github.com/avenoxai/avenoxbeyin) for startup context from a companion folder and [brainwarden](https://github.com/nikolajhellhoeflinger/brainwarden) for the import principle “nothing is read without a yes, nothing written without a second yes.”

## Türkçe özet

Brainery, kodlama ajanlarının kararları ve notları Markdown dosyalarında tutmasına yardımcı olur. Türkçe bir soruyla İngilizce notları arayabilir, Claude Code ile yalnızca ilgili kural dosyalarını yükleyebilir ve kayda aldığınız toplu değişiklikleri geri alabilirsiniz. Başlamak için Claude Code içinde yukarıdaki kurulum cümlesini kullanın. `.brainery/` klasörünü paylaşmayın.
