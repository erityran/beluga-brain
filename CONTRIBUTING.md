# Contributing

PY means the full Python path tested in the README. Keep the tools compatible with Python 3.9+ and the standard library. Use invented examples and relative paths. Never include private notes, transcripts, local state or real identifiers.

For a bug fix, add a failing case in a temporary vault, explain the failure in a short code comment, then run `PY -B -m unittest` from the repository root. Include the platform and Python version in your change summary. Update the starter and README when a command or header changes.
