import logging
from typing import Awaitable, Callable, Optional

import config

logger = logging.getLogger(__name__)

# Deliberately narrower than _ALLOWED_FILES below. ConfigEdit acts on natural
# language from a chat message, so it only reaches settings files. Task and memory
# content stays with React's memory_write, and prompt_*.md files stay editable
# only through Claude Code - a prompt rewritten from Discord is how you lose an
# agent's personality with no undo.
# schedule_config.md left 2026-11-08: when the digest and the watches run is changed live by React's
# routine_schedule (routines.py), and two writers to one file is how a setting goes missing.
_CONFIG_EDITABLE = {
    "digest_config.md": False,
}

# Monitor gates sections with an exact string match, so an invented name is
# silently ignored rather than erroring. Validate before writing.
_VALID_DIGEST_SECTIONS = frozenset({
    "tasks", "projects", "daily_forecast", "ai_news", "model_news", "unreal_news", "overnight",
})

_CONFIG_SYSTEM_PROMPT = """You edit configuration files for I.G.O.R., a personal assistant. The user describes a change in plain language and you produce the complete new file.

You may edit exactly one file:

digest_config.md - which sections appear in the morning digest.
Sections must come from this list, spelled exactly: tasks, projects, daily_forecast, ai_news, model_news, unreal_news, overnight.
model_news is news about the models IGOR itself runs on.
Any other name is silently ignored by the digest, so never invent one.

Rules:
- Change only what the user asked for. Preserve every other line exactly as it is, including headers, comments and unrelated sections.
- When something runs - the digest's time, how often a watch runs - is not set here. For that, do not edit anything: reply with a single line saying so.
- There is no watchlist file. Adding news to watch means a digest section (ai_news, model_news, unreal_news). Watching anything else - a price, a page, a channel - is not a change to this file.
- If the request is unclear, or is not a change to this file, do not invent an edit. Reply with a single line explaining the problem and nothing else.

Output format, exactly:
Line 1: the filename and nothing else.
Then a line containing only <<<FILE
Then the complete new content of that file.
Then a line containing only >>>FILE

Output nothing before the filename and nothing after >>>FILE.

Style:
- No emojis
- No em dashes - use plain hyphens
- No exclamation points
- No casual filler phrases ("Sure!", "Of course!", "Happy to help!")"""

_ALLOWED_FILES = frozenset({
    "presence_config.md",
    "tasks.md", "projects.md", "user.md", "agents.md",
    "digest_config.md",
    "prompt_prodmem.md", "prompt_monitor.md", "prompt_react.md", "prompt_evaluator.md",
    "research.md", "job_search.md",
})

_OVERWRITABLE_FILES = frozenset({
    "presence_config.md",
    "tasks.md", "projects.md", "user.md", "agents.md",
    "digest_config.md",
    "prompt_prodmem.md", "prompt_monitor.md", "prompt_react.md", "prompt_evaluator.md",
    "research.md",
})


def _write_to_memory(filename: str, content: str, mode: str = "append") -> bool:
    if filename not in _ALLOWED_FILES:
        logger.error("Memory write blocked - disallowed file: %s", filename)
        return False

    path = config.MEMORY_DIR / filename
    import checkpoints

    if mode == "overwrite":
        if filename not in _OVERWRITABLE_FILES:
            logger.error("Memory overwrite blocked - not an overwritable file: %s", filename)
            return False
        try:
            checkpoints.before_write(path)
            path.write_text(content + "\n", encoding="utf-8")
            checkpoints.after_write(path)
            return True
        except Exception as e:
            logger.error("Memory overwrite failed for %s - %s: %s", filename, type(e).__name__, e)
            return False

    if not path.exists():
        logger.error("Memory write blocked - file not found: %s", filename)
        return False

    try:
        checkpoints.before_write(path)
        with path.open("a", encoding="utf-8") as f:
            f.write("\n" + content + "\n")
        checkpoints.after_write(path)
        return True
    except Exception as e:
        logger.error("Memory write failed for %s - %s: %s", filename, type(e).__name__, e)
        return False


def _read_config(filename: str) -> str:
    path = config.MEMORY_DIR / filename
    if not path.exists():
        return "(file does not exist yet)"
    try:
        return path.read_text(encoding="utf-8").strip()
    except Exception as e:
        return f"(unreadable: {type(e).__name__})"


def _parse_reply(raw: str) -> tuple[Optional[str], Optional[str]]:
    """Pull (filename, new_content) out of the model's reply.

    Returns (None, None) if there is no filename line, or (filename, None) if the
    fenced block is missing or malformed.
    """
    lines = raw.splitlines()
    filename = None
    start = 0
    for i, line in enumerate(lines):
        if line.strip():
            filename = line.strip().strip("`").strip()
            start = i + 1
            break
    if not filename:
        return None, None

    open_idx = close_idx = None
    for i in range(start, len(lines)):
        if lines[i].strip() == "<<<FILE":
            open_idx = i
            break
    if open_idx is None:
        return filename, None
    for i in range(open_idx + 1, len(lines)):
        if lines[i].strip() == ">>>FILE":
            close_idx = i
            break
    if close_idx is None:
        return filename, None

    return filename, "\n".join(lines[open_idx + 1:close_idx]).strip()


def _invalid_digest_sections(content: str) -> list[str]:
    """Section names under a '## Sections' heading that the digest would ignore."""
    bad = []
    in_sections = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("##"):
            in_sections = stripped.lower().lstrip("#").strip() == "sections"
            continue
        if in_sections and stripped.startswith("-"):
            name = stripped.lstrip("-").strip()
            if name and name not in _VALID_DIGEST_SECTIONS:
                bad.append(name)
    return bad


# A settings file may only be written by a message that names what it is about.
#
# 2026-09-14: "Do it later.. around 11:40", a follow-up about a check-in, routed
# CONFIG and rewrote the morning digest time. ConfigEdit cannot see the previous
# message, so on its own that sentence is genuinely ambiguous - and the model
# resolved it toward the only thing it can act on. This is the control that stops
# it, in code, because a prompt rule gets re-derived wrong at the next call site.
#
# A false negative is cheap: the message goes to React instead, which is what should
# have happened on 2026-09-14. A false positive rewrote a schedule for six days.
_SUBJECT_WORDS = {
    "digest_config.md": ("digest", "section", "weather", "forecast", "news", "task",
                         "brief", "headline", "watchlist"),
}


def _mentions_subject(message: str, filename: str) -> bool:
    lowered = (message or "").lower()
    return any(word in lowered for word in _SUBJECT_WORDS.get(filename, ()))


def _describe_change(old: str, new: str) -> str:
    """The lines that changed, so a wrong write is obvious when it arrives.

    The user did see "Updated schedule_config.md" on 2026-09-14 and had no reason to
    read it as wrong. Six days later the file still said 11:40.
    """
    old_lines = [line.strip() for line in (old or "").splitlines() if line.strip()]
    new_lines = [line.strip() for line in (new or "").splitlines() if line.strip()]
    removed = [line for line in old_lines if line not in new_lines]
    added = [line for line in new_lines if line not in old_lines]
    parts = [f"-{line}" for line in removed[:4]] + [f"+{line}" for line in added[:4]]
    return "\n".join(parts)


async def handle(message: str, call_claude: Callable[..., Awaitable[str]]) -> Optional[str]:
    """Apply a natural-language configuration change to one settings file."""
    current = "\n\n".join(
        f"=== {name} ===\n{_read_config(name)}" for name in _CONFIG_EDITABLE
    )
    user_content = f"Current files:\n\n{current}\n\nRequested change:\n{message}"

    raw = await call_claude(
        _CONFIG_SYSTEM_PROMPT,
        [{"role": "user", "content": user_content}],
        max_tokens=2048,
        model=config.MODELS["chat"],
    )

    filename, new_content = _parse_reply(raw or "")

    if filename not in _CONFIG_EDITABLE:
        # Not a config change. The router is an 8B model and misroutes at the
        # margins: "I don't think I saw anything in there about PCG content" reads
        # as a file being short of something. Returning None hands the message to
        # React, which can actually answer it. Returning the raw reply instead
        # printed the model's working - including the full contents of
        # digest_config.md - at a user who had asked about a game prompt.
        logger.info("ConfigEdit declining, not a config change (got %r)", filename)
        return None

    if not new_content:
        logger.info("ConfigEdit reply for %s had no usable file block", filename)
        return None

    if not _mentions_subject(message, filename):
        logger.info("ConfigEdit declining %s: the message names no setting (%r)",
                    filename, message[:60])
        return None

    if filename == "digest_config.md":
        bad = _invalid_digest_sections(new_content)
        if bad:
            logger.warning("ConfigEdit rejected unknown digest sections: %s", bad)
            return (
                f"I did not apply that. It would have added digest sections the "
                f"digest does not recognise ({', '.join(bad)}), which would be "
                f"ignored silently. Valid sections are: "
                f"{', '.join(sorted(_VALID_DIGEST_SECTIONS))}."
            )

    # A question can reach this agent - the router is an 8B model and "what time is
    # the digest scheduled for" has classified as CONFIG. Writing an identical file
    # in response to a question is at best noise and at worst a mangled rewrite, so
    # an unchanged result is treated as "nothing was asked for" and reported instead.
    previous = _read_config(filename) or ""
    if new_content.strip() == previous.strip():
        logger.info("ConfigEdit produced no change to %s, treating as a question", filename)
        return (
            f"Nothing to change - {filename} already reads that way. "
            f"If you did want something altered, say what should be different."
        )

    # One rolling backup per file, so a bad edit is recoverable immediately rather
    # than waiting on the daily off-host backup.
    path = config.MEMORY_DIR / filename
    if path.exists():
        try:
            (config.MEMORY_DIR / f"{filename}.bak").write_text(
                path.read_text(encoding="utf-8"), encoding="utf-8"
            )
        except Exception as e:
            logger.warning("ConfigEdit could not write a backup for %s: %s", filename, e)

    if not _write_to_memory(filename, new_content, mode="overwrite"):
        return f"I could not write {filename}. The error is in the log."

    logger.info("ConfigEdit wrote %s (%d bytes)", filename, len(new_content))
    restart = _CONFIG_EDITABLE[filename]
    note = (
        " That file is read at startup, so it needs a restart to take effect."
        if restart
        else " That takes effect immediately, no restart needed."
    )
    changed = _describe_change(previous, new_content)
    body = f"Updated {filename}.{note}"
    return f"{body}\n{changed}" if changed else body
