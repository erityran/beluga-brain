"""Remind the agent at write time, when opening guidance may be out of context."""

from brainery.hooks import session, tool_file


def remind(data):
    if data.get("tool_name") not in ("Edit", "Write"):
        return
    path = tool_file(data)
    if not path or path.suffix.lower() != ".md":
        return
    if path.name.upper() not in ("AGENTS.MD", "CLAUDE.MD", "SKILL.MD") and (
            path.parts[0].lower() not in ("brain", "knowledge")):
        return
    with session(data, "writing") as status:
        if not status.get("shown"):
            status["shown"] = True
            return "Use the chosen note language (plain English by default). Preserve paths, trigger headers and links."
