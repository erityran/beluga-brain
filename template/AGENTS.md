# Working in this vault

Read [Core](brain/Core.md) and [Rules](brain/Rules.md) at the start of a task if they are absent from context. Look at the trigger headers in `brain/Rules/` and `brain/Threads/` and read the files that apply. When a hook already supplied a file, use that copy.

Start with [the knowledge index](knowledge/index.md). For a specific fact, run `python -m brainery.ask` with a few words from the question. Check the passage in its source before relying on it.

Put reusable facts in `knowledge/` and active work in `brain/Threads/`. Keep the generated section of [the thread index](brain/Threads.md) intact. Run `python -m brainery.hooks.threads --write` after changing an area.

Before a batch change, use `brainery.undo.Batch` to record the affected files. Save its ID in the task report. Ordinary edits have no automatic undo history.
