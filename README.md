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

Use Python 3.10 or newer with SQLite FTS5 on Windows, macOS or Linux. The tools use only the standard library. Run these commands from the repository root with `BRAINERY_ROOT` unset. The copy command expects a new folder named `vault`.

```sh
python -c "import shutil; shutil.copytree('template', 'vault'); shutil.copytree('brainery', 'vault/brainery')"
cd vault
python -m brainery.ask --refresh
python -m brainery.ask yedekleme ne zaman
```

Look for `knowledge/backup.md` and the sample backup time of **02:00 UTC**. Try `python -m brainery.ask release checklist` next. Each search checks for changed, added and removed files. It prints up to six excerpts with file names and starting lines, then up to four more paths.

If your interpreter is called `python3`, use that name in the commands and in `.claude/settings.json`. Open Claude Code in the new `vault` folder so the relative commands resolve. Review the project hooks before enabling them. Try asking about a deployment plan to load `brain/Rules/Release.md`. For an agent without hooks, start at [AGENTS.md](template/AGENTS.md).

The default vault is the folder containing the `brainery/` package. Set `BRAINERY_ROOT` to an absolute folder path to point the tools elsewhere. You can then run `python -m brainery.ask` from the repository root. The setting changes the data location, so keep the package and hook commands available to the interpreter.

## Keep context small

- Put stable background in `brain/Core.md` and general instructions in `brain/Rules.md`. Separate startup hooks supply both at the vault root. A subproject gets only the core at startup.
- Add a Markdown branch under `brain/Rules/` or an area under `brain/Threads/`. Put comma-separated headers in the first 12 lines, as in [the release branch](template/brain/Rules/Release.md).
- One `Trigger:` word gives a hint. Two distinct matching words, a phrase, a `Strong:` term or a whole-message `Exact:` match load the branch. `Exclude:` filters misleading prefixes. Terms of three characters or fewer match whole words. A nested branch also loads its parent first.
- Matching branches normally load once per chat. Later matches point to the file. The router caps context at 9,500 characters and retries overflow once on the next prompt if it has no strong topic.
- Start an active topic with `- **Topic**` in its area file. The startup hook refreshes the marked section of `brain/Threads.md`. Run `python -m brainery.hooks.threads` to inspect it or add `--write` to update it.
- Give knowledge notes a `Parent:` link near the top. The write hooks remind agents about style and missing links. They do not enforce edits.

## Add a language

Search uses the original words and any translations from `brainery/dictionary.*-en.txt`. To add Spanish, for example, create `brainery/dictionary.es-en.txt` with a line such as `respaldo copia : backup snapshot`. Each word on the left adds the words on the right. No dictionary is required. Search folds accents and compares the first five letters, so unrelated words can match. Words longer than six letters also count as a whole, which keeps rare names easy to find.

## Record and undo a change

Only changes recorded through `Batch` have a history. Try this inside the starter vault. It moves a sample note and prints the batch ID.

```sh
python -c "from brainery.undo import Batch; b = Batch('draft'); b.move('knowledge/release.md', 'knowledge/draft.md'); print(b.id)"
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

These results came from the original private vault. The public starter uses different notes and a smaller dictionary. Its test suite checks behavior and does not reproduce these measurements.

| Check | Observation in the original vault |
| --- | --- |
| Undo attack cases | 6 failed out of 28 on the first version. After the fix, 33 of 33 were clean. |
| Ledger under 12 parallel jobs | About 10 % of log lines were lost before the fix and 0 after. |
| Search on 44 hard questions | Another model saw the notes but had to avoid their words. The right note appeared in the top six for 19 questions before the dictionary and 30 after. |
| Search with agents | 20 questions, 10 for Claude Opus 5.6 and 10 for Claude Sonnet 5.6. All 20 answers were right. |
| Five questions, one run each | With search, 2-5 lookups and about 30 s. Without it, 10-20 lookups and 44-105 s. These timings are rough. |
| Rule text in a chat | Total rule text fell from about 45,000 to 27,800 tokens. Only the matching branch is loaded. |

## Limits and privacy

- Search reads the first 400,000 characters of each UTF-8 Markdown file. It uses file size and modification time to detect edits. If both stay unchanged, remove `.brainery/search.db` while search is idle and run `--refresh`.
- Dot-prefixed paths, linked folders and common generated folders are skipped, including `private`, `logs` and `backups`. These filters are no security boundary. Check the notes you expose to an agent.
- Keep `.brainery/` private. It contains a local index, hook state, the ledger and file copies. Backups can contain deleted secrets. They persist until you remove them. Never discard the ledger or backups you still need.
- Use a trusted local vault on one filesystem. The lock protects ledger writes. Concurrent edits to the same file and crashes between a change and its log entry can still lose work. Undo can replace later edits and leave empty directories. Keep independent backups.
- Hooks depend on the agent running the configured commands. Search and undo work independently of Claude Code.

Run `python -m unittest` from the repository root to check the port in disposable vaults.

## License

The owner has not chosen a license yet.

## Türkçe özet

Brainery, kodlama ajanlarının kararları ve notları Markdown dosyalarında tutmasına yardımcı olur. Türkçe bir soruyla İngilizce notları arayabilir, Claude Code ile yalnızca ilgili kuralları yükleyebilir ve kayda aldığınız toplu değişiklikleri geri alabilirsiniz. Başlamak için yukarıdaki komutlarla örnek kasayı oluşturun. `.brainery/` klasörünü paylaşmayın.
