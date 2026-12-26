"""Reminders, set, corrected and cancelled in code, with no model call.

Every one-off reminder the user asked for up to 2026-12-26 went through a model that worked out the day,
and the record was poor. Asked at 1:23am and again at 12:16am, "tomorrow" became the day after the one the
user was about to wake into, so both came a day late. "Pm" had to be said twice. "It's been taken care of"
was answered "no longer needed" and cancelled nothing. One with no time given was put at an hour the user
never saw coming.

So the words are read here. What this cannot read with certainty - a repeating message, a condition,
anything to be written fresh when it sends - returns None and goes to the tool agent as before. The reply
names the weekday, the date and the time that were stored, and nothing is said to be done that was not.
"""

import json
import logging
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

import clock
import config

logger = logging.getLogger(__name__)

_DEFAULT = time(10, 0)
_PARTS = {"morning": time(9, 0), "afternoon": time(14, 0), "evening": time(19, 0), "night": time(21, 0)}
_FIXABLE_FOR = timedelta(minutes=20)
_MAX_WHAT = 400

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY_SHORT = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_NUMBER = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10,
           "fifteen": 15, "twenty": 20, "thirty": 30, "a couple of": 2, "a few": 3}

_LEAD = r"^\W*(?:(?:hey|ok|okay|yo|igor|please|also|and|actually|can you|could you|will you|would you|i need you to|i want you to)[,\s]+)*"
_ASK = re.compile(_LEAD + r"(?:remind me|set (?:me )?(?:an? )?reminder(?: for me)?|(?:new )?reminder(?=\s*:))[\s,:-]*(.*)$", re.IGNORECASE | re.DOTALL)
# "Ping me at 5 about the oven", "remember to call at noon": a reminder only when a time is given, and
# "message me at 1am with something to think about" is a post to write, not a reminder.
_ALSO_ASK = re.compile(
    _LEAD + r"(?:(?:ping|message|text|nudge|alert) me\b(?=.*\b(?:to|about|that)\b)(?!.*\bwith\b)|(?:remember|don'?t (?:let me )?forget)(?= to\b))"
    r"[\s,:-]*(.*)$", re.IGNORECASE | re.DOTALL)
# Not a single moment, or words to be written later: the tool agent's work.
_NOT_SIMPLE = re.compile(
    r"\b(every|each|daily|weekly|weekdays?|weekends?|hourly|monthly|until|unless|whenever|when|once|if|before|after|"
    r"random|sometime|later|week|weeks|month|months)\b", re.IGNORECASE)

_RELATIVE = re.compile(
    r"\bin\s+(?:about\s+)?(half an hour|(\d+\.\d+|\d+ and a half|(?:an?|one) hour and a half|\d+|a couple of|a few|an?|one|two|three|four|five|six|ten|fifteen|twenty|thirty)"
    r"\s*(minutes?|mins?|m|hours?|hrs?|h|days?|(?<=and a half)))(?:\s*(?:and\s+)?(\d+)\s*(?:minutes?|mins?|m))?\b(?:\s+from now)?",
    re.IGNORECASE)
# A limit, not a moment; and an amount of time that was not understood must never be dropped into the words.
_LIMIT = re.compile(r"\b(?:before|after|until|till|between|from)\s+(?:\d|noon|midnight|today|tonight|tomorrow|(?:mon|tues|wednes|thurs|"
                    r"fri|satur|sun)day)", re.IGNORECASE)
_UNREAD = re.compile(r"^(?:in|on|at|for)\s+(?:the\s+|an?\s+|about\s+)?\d|\b\d+(?:\.\d+)?\s*(?:mins?|minutes?|hrs?|hours?)\s+from\b|^a half\b",
                     re.IGNORECASE)
_MERIDIEM = r"\s*([ap])\.?\s?m\b\.?"
# "100am" is how the user types 1:00am.
_CLOCK = re.compile(
    r"(?:\b(?:at|around|about|by|for)\s+|@\s*)?\b(?:(\d{1,2}):(\d{2})|(\d{1,2})(\d{2})|(\d{1,2}))" + _MERIDIEM
    + r"|(?:\b(?:at|around|by)\s+|@\s*)(\d{1,2})(?::(\d{2}))?(?:\s*o'?clock)?(?![\d:/-])(?!\s*(?:%|dollars|people))"
    + r"|(?:\b(?:at|around|by)\s+)?\b(noon|midnight)\b", re.IGNORECASE)
_PART = re.compile(r"\b(?:in the |this )?(morning|afternoon|evening|night)\b", re.IGNORECASE)
_DAY = re.compile(
    r"\b(?:on\s+|this\s+|for\s+)?(?:(today|tonight|tomorrow|tmrw|tmr|tomorow|tommorow|tommorrow)"
    r"|(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues?|wed|thurs?|thur|fri|sat|sun)"
    r"|(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|"
    r"aug|sept?|oct|nov|dec)\.?\s+(\d{1,2})(?:st|nd|rd|th)?|(\d{1,2})/(\d{1,2})|(?<=on )the (\d{1,2})(?:st|nd|rd|th))\b", re.IGNORECASE)


def _path():
    return config.MEMORY_DIR / "reminders_state.json"


def _state() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember(entry_id: str, what: str, now: datetime) -> None:
    try:
        tmp = _path().with_name("reminders_state.json.tmp")
        tmp.write_text(json.dumps({"id": entry_id, "what": what, "at": now.isoformat()}), encoding="utf-8")
        os.replace(tmp, _path())
    except OSError as e:
        logger.error("Could not note the last reminder - %s: %s", type(e).__name__, e)


class _When:
    """What a message says about time. Each part is None when it was not said."""

    def __init__(self) -> None:
        self.after: Optional[timedelta] = None
        self.day: Optional[date] = None
        self.at: Optional[time] = None
        self.sure = True            # False when am or pm was not said
        self.part = ""

    def __bool__(self) -> bool:
        return bool(self.after or self.day or self.at or self.part)


def _day_named(m: re.Match, today: date, night: bool) -> tuple[Optional[date], str]:
    word = (m.group(1) or "").lower()
    if word == "tonight":
        return today, "evening"
    if word == "today":
        return today, ""
    if word:
        return today if night else today + timedelta(days=1), ""
    if m.group(3):
        name = m.group(3).lower()
        index = _DAYS.index(name) if name in _DAYS else _DAY_SHORT[name]
        ahead = (index - today.weekday()) % 7
        if m.group(2) or (ahead == 0 and not night):
            ahead = ahead or 7
        return today + timedelta(days=ahead), ""
    try:
        if m.group(8):
            month = today.replace(day=1)
            for _ in range(12):
                try:
                    if month.replace(day=int(m.group(8))) >= today:
                        return month.replace(day=int(m.group(8))), ""
                except ValueError:
                    pass
                month = (month + timedelta(days=32)).replace(day=1)
            return None, ""
        if m.group(4):
            month = next(i for i, full in enumerate(_MONTHS, 1) if full.startswith(m.group(4).lower()[:3]))
            found = date(today.year, month, int(m.group(5)))
        else:
            found = date(today.year, int(m.group(6)), int(m.group(7)))
        return (found if found >= today else found.replace(year=today.year + 1)), ""
    except ValueError:
        return None, ""


def read_when(text: str, now: datetime) -> tuple[_When, str]:
    """What text says about time, and the text with that taken out."""
    local = now.astimezone(clock.USER_TZ)
    when, rest = _When(), text

    m = _RELATIVE.search(rest)
    if m:
        if m.group(1).lower() == "half an hour":
            when.after = timedelta(minutes=30)
        else:
            count, half = m.group(2).lower(), "and a half" in m.group(2).lower()
            count = re.sub(r"(?: hour)? and a half$", "", count)
            count = (float(count) if count[0].isdigit() else _NUMBER[count]) + (0.5 if half else 0)
            unit = (m.group(3) or "h").lower()[0]
            when.after = (timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[unit]: count})
                          + timedelta(minutes=int(m.group(4) or 0)))
        return when, rest[:m.start()] + " " + rest[m.end():]

    m = _CLOCK.search(rest)
    if m:
        if m.group(9):
            when.at = time(12, 0) if m.group(9).lower() == "noon" else time(0, 0)
        else:
            hour = next(int(g) for g in (m.group(1), m.group(3), m.group(5), m.group(7)) if g)
            minute = int(m.group(2) or m.group(4) or m.group(8) or 0)
            half = (m.group(6) or "").lower()
            if minute > 59 or hour > 23 or (half and not 1 <= hour <= 12):
                return _When(), text
            if half:
                hour = hour % 12 + (12 if half == "p" else 0)
            else:
                when.sure = hour > 12 or hour == 0
            when.at = time(hour, minute)
        rest = rest[:m.start()] + " " + rest[m.end():]

    m = _DAY.search(rest)
    if m:
        when.day, when.part = _day_named(m, local.date(), local.hour < clock.NIGHT_ENDS)
        rest = rest[:m.start()] + " " + rest[m.end():]
    m = _PART.search(rest) if when.day or when.at else re.search(
        r"\b(?:in the|this) (morning|afternoon|evening)\b", rest, re.IGNORECASE)
    if m:
        when.part = m.group(1).lower()
        rest = rest[:m.start()] + " " + rest[m.end():]
    if when.at and not when.sure and when.part:
        if when.part != "morning" and when.at.hour < 12:
            when.at = when.at.replace(hour=when.at.hour + 12)
        when.sure = True
    return when, rest


def _moment(when: _When, now: datetime) -> tuple[Optional[datetime], str]:
    """The local moment meant, and a note on anything that had to be assumed. None if it is past."""
    local = now.astimezone(clock.USER_TZ)
    if when.after:
        return local + when.after, ""
    today, night = local.date(), local.hour < clock.NIGHT_ENDS

    def on(day: date, at: time) -> datetime:
        return datetime.combine(day, at, tzinfo=clock.USER_TZ)

    if when.at is None:
        at = _PARTS.get(when.part, _DEFAULT)
        day = when.day or today
        due = on(day, at)
        if due <= local and when.day is None:
            due = on(day + timedelta(days=1), at)
        if due <= local:
            return None, ""
        return due, "" if when.part else "You gave no time, so I picked 10 AM. Say a time to change it."

    if when.sure:
        if when.day is None:
            due = on(today, when.at)
            return (due if due > local else on(today + timedelta(days=1), when.at)), ""
        due = on(when.day, when.at)
        if due <= local and night and when.day == today and when.at.hour < clock.NIGHT_ENDS:
            # 12:30am, "tomorrow at 12:15am": the night after the coming day.
            due = on(today + timedelta(days=1), when.at)
        return (due if due > local else None), ""

    # am or pm was not said. The next time the clock reads it when no other day was named; on another
    # day, 7 to 11 is the morning and 12 to 6 the afternoon.
    first = when.at.replace(hour=when.at.hour % 12)
    second = first.replace(hour=first.hour + 12)
    if when.day is None or (when.day == today and not night):
        base = when.day or today
        choices = [on(base, first), on(base, second)] + ([on(base + timedelta(days=1), first)] if when.day is None else [])
        due = next((c for c in choices if c > local), None)
    else:
        due = on(when.day, first if 7 <= first.hour <= 11 else second)
        due = due if due > local else on(when.day, second)
    if due is None or due <= local:
        return None, ""
    other = "PM" if due.hour < 12 else "AM"
    return due, f"Say {other.lower()} if you meant {_clock(due.replace(hour=(due.hour + 12) % 24))}."


def _clock(due: datetime) -> str:
    return f"{due.hour % 12 or 12}:{due.minute:02d} {'AM' if due.hour < 12 else 'PM'}"


def said(due: datetime, now: datetime) -> str:
    """"today, Thursday, November 12 at 10:00 AM". Always the date: "tomorrow" is the word that went wrong."""
    local, today = due.astimezone(clock.USER_TZ), now.astimezone(clock.USER_TZ).date()
    near = "today, " if local.date() == today else ""
    return f"{near}{local:%A}, {local:%B} {local.day} at {_clock(local)}"


_FILLER = re.compile(r"^(?:\s*(?:to|about|that|of|for|and|,|-|:)\s+)+", re.IGNORECASE)


def _what(rest: str) -> str:
    text = " ".join(rest.split()).strip(" ,.-:;!")
    text = _FILLER.sub("", text + " ").strip(" ,.-:;!")
    return re.sub(r"\s+(?:at|on|by|for|around)$", "", text, flags=re.IGNORECASE)


def _pending() -> list[dict]:
    """What will still be sent to the user, soonest first. Scripts are IGOR's own jobs, not reminders."""
    from agents import scheduled
    return sorted((e for e in scheduled._load()
                   if not e.get("script") and not e.get("failed") and not e.get("keep_only")
                   and (e.get("content") or e.get("brief"))), key=lambda e: e["due"])


def _about(entry: dict) -> str:
    return entry.get("reminder") or entry.get("brief") or entry.get("content") or ""


def _store(what: str, due: datetime, now: datetime) -> Optional[str]:
    """Why it could not be stored, or None. Checked by reading it back."""
    from agents import scheduled
    before = {e["id"] for e in scheduled._load()}
    answer = scheduled.add(content=f"Reminder: {what}", at=due.strftime("%Y-%m-%d %H:%M"), now=now)
    entries = scheduled._load()
    new = next((e for e in entries if e["id"] not in before), None)
    if new is None:
        return re.sub(r"^Not scheduled:\s*", "", answer.split("\n")[0])
    new["reminder"] = what
    scheduled._save(entries)
    _remember(new["id"], what, now)
    return None


_SENT = re.compile(r"^(?:\[sent proactively\]\s*)?(?:\(Scheduled for [^)]*\)\s*)?Reminder: (.+)$", re.DOTALL)
_SNOOZE = re.compile(_LEAD + r"snooze\b(?:\s+(?:it|that|this))?(?:\s+(?:for|until|till|to))?\s*(.*)$", re.IGNORECASE)


def _set(content: str, now: datetime, last_reply: Optional[str] = None) -> Optional[str]:
    m = _SNOOZE.match(content)
    if m:
        length = m.group(1).strip(" .") or "30 minutes"
        # "snooze an hour" is in an hour; "snooze until 5pm" is at 5pm.
        content = f"remind me again {'in ' + length if _RELATIVE.search('in ' + length) else 'at ' + length}"
    m = _ASK.match(content)
    if not m:
        m = _ALSO_ASK.match(content)
        if not m or not read_when(m.group(1), now)[0]:
            return None
    if len(content) > _MAX_WHAT or "\n\n" in content.strip():
        return None
    if re.match(r"(?:of |about )?(?:what|who|where|why|how|which)\b", m.group(1), re.IGNORECASE):
        return None     # A question about something already said.
    if _LIMIT.search(m.group(1)):
        return None
    when, rest = read_when(m.group(1), now)
    what = _what(rest)
    if _UNREAD.search(what) or _UNREAD.search(" ".join(rest.split())):
        return None
    if what.lower() in ("", "again", "that", "it", "this", "me", "again about that"):
        sent = _SENT.search(last_reply or "")
        what = sent.group(1).strip() if sent else _state().get("what") or ""
        if not what:
            return None
    # Only the part that is about time: "to call before I go" is a condition, "after-school club" is not one.
    if _NOT_SIMPLE.search(rest if not when else re.split(r"\b(?:to|about|that)\b", rest, maxsplit=1)[0]):
        return None
    if not when and _NOT_SIMPLE.search(what):
        return None
    if read_when(what, now)[0]:
        return None     # A second time in it: not certain which one is meant.
    due, note = _moment(when, now)
    if due is None:
        return "That time has already passed, so nothing is set. When should I remind you?"
    problem = _store(what, due, now)
    if problem:
        return f"I could not set that: {problem}"
    return f"Set for {said(due, now)}: {what}." + (f"\n{note}" if note else "")


_FIX_WORDS = {"no", "nope", "i", "said", "say", "make", "it", "actually", "change", "that", "to", "meant", "mean",
              "instead", "the", "reminder", "for", "at", "move", "sorry", "please", "igor", "oh", "wait", "should", "be",
              "in", "on", "not", "and", "of", "do", "set", "ok", "yes", "is", "its", "it's"}
_ONLY_HALF = re.compile(r"\b([ap])\.?\s?m\b\.?", re.IGNORECASE)


_OURS = ("Set for ", "Moved to ", "It is set for ", "That time has already passed")
_FIX_NAMED = re.compile(r"\b(change|move|make it|meant|said|reminder)\b", re.IGNORECASE)


def _fix(content: str, now: datetime, last_reply: Optional[str] = None) -> Optional[str]:
    """"Pm", "I said pm", "make it 11": a correction to the reminder set moments ago."""
    from agents import scheduled
    state = _state()
    try:
        if not state or now - datetime.fromisoformat(state["at"]) > _FIXABLE_FOR or len(content) > 60:
            return None
    except (KeyError, ValueError):
        return None
    if last_reply is not None and not last_reply.startswith(_OURS) and not _FIX_NAMED.search(content):
        return None     # "friday" may be the answer to something else asked since.
    entries = scheduled._load()
    entry = next((e for e in entries if e["id"] == state.get("id")), None)
    if entry is None:
        return None
    held = datetime.fromisoformat(entry["due"]).astimezone(clock.USER_TZ)

    # "make it 11" gives the hour no "at" to be found by.
    text = re.sub(r"\b(it|to|for|said|meant)\s+(\d{1,2}(?::\d{2})?)\b(?!\s*[ap/]|\d)", r"\1 at \2", content, flags=re.IGNORECASE)
    when, rest = read_when(text, now)
    half = None
    if not when:
        m = _ONLY_HALF.search(content)
        if not m:
            return None
        half, rest = m.group(1).lower(), _ONLY_HALF.sub(" ", content)
    if set(re.findall(r"[a-z']+", rest.lower())) - _FIX_WORDS or re.search(r"\d", rest):
        return None
    if half:
        due = held.replace(hour=held.hour % 12 + (12 if half == "p" else 0))
        if due <= now:
            due += timedelta(days=1)
        note = ""
    else:
        if when.at is None and not when.after and not when.part:
            when.at, when.sure = held.time().replace(tzinfo=None), True
        elif when.at is not None and not when.sure:
            # The half of the day it was already in.
            when.at = when.at.replace(hour=when.at.hour % 12 + (12 if held.hour >= 12 else 0))
            when.sure = True
        if when.day is None and not when.after:
            when.day = held.date()
        due, note = _moment(when, now)
        if due is None:
            return f"That time has already passed. It stays set for {said(held, now)}."
    if due == held:
        return f"It is set for {said(held, now)}."
    entry["due"] = due.astimezone(timezone.utc).replace(second=0, microsecond=0).isoformat()
    scheduled._save(entries)
    _remember(entry["id"], _about(entry), now)
    return f"Moved to {said(due, now)}: {_about(entry)}." + (f"\n{note}" if note else "")


_REMINDER_WORD = re.compile(r"\bremind(?:er|ers|ing)?\b", re.IGNORECASE)
_DROP = re.compile(
    r"\b(cancel|delete|remove|drop|clear|stop|forget|scrap|(?:don'?t|do not|no longer|didn'?t) need|not needed|"
    r"taken care of|took care of|already (?:did|done|got|have|sent|bought|called|went)|(?:did|got|sent|bought|called|paid)\b.{1,40}\balready|"
    r"it'?s done|that'?s done|all done|handled|sorted)\b", re.IGNORECASE)
# Without the word reminder: an order that opens the message, or something said to be finished.
_DROP_UNNAMED = re.compile(
    _LEAD + r"(?:cancel|delete|remove|drop|scrap|forget)\b|\b(?:(?:don'?t|do not|no longer) need|taken care of|took care of|"
    r"already (?:did|done|got|have|sent|bought|called|went)|(?:did|got|sent|bought|called|paid)\b.{1,40}\balready|(?:is|are|it'?s) (?:all )?(?:done|handled|sorted))\b", re.IGNORECASE)
_NEW_ASK = re.compile(r"\b(instead|every|remind me (?:to|at|in|on|tomorrow|about))\b", re.IGNORECASE)
_COMMON = set("the a an to of for and or my your i me it that this is was are be been in on at with from about up some any "
              "have has had do did done don't need needed dont not no longer reminder reminders remind cancel delete remove "
              "drop clear stop forget taken took care already got igor please day days week last yesterday today earlier ago "
              "time times now thanks thank just all other over it's that's i've".split())


def _words(text: str) -> set:
    return {re.sub(r"(?<=\w{3})s$", "", w) for w in re.findall(r"[a-z0-9']+", text.lower())} - _COMMON


_DONE = re.compile(_LEAD + r"(?:(?:it'?s |that'?s |all |i'?m )?done|did it|i did(?: it| that)?(?: already)?|(?:i )?(?:already )?(?:did|got|took care of|"
                   r"handled) (?:it|that|them)(?: already)?|(?:it'?s |already )?(?:been )?(?:taken care of|handled|sorted))\W*$", re.IGNORECASE)
_CANCEL_THAT = re.compile(_LEAD + r"(?:cancel|delete|remove|scrap|forget|never ?mind)(?:\s+(?:that|it|this|about (?:it|that)))?(?: one)?\W*$",
                          re.IGNORECASE)


def _cancel(content: str, now: datetime, last_reply: Optional[str] = None, newer: Optional[datetime] = None) -> Optional[str]:
    """newer: when something was last saved, which "delete that" means if it came after the reminder."""
    from agents import scheduled
    sent = _SENT.search(last_reply or "")
    if sent and _DONE.match(content):
        return f"Good. That one is finished: {sent.group(1).strip()[:160]}"
    if _ASK.match(content):
        return None         # "remind me after work to stop at the shop" is not an order to stop.
    if _CANCEL_THAT.match(content):
        state = _state()
        try:
            at = datetime.fromisoformat(state["at"])
        except (KeyError, ValueError):
            return None
        entry = next((e for e in _pending() if e["id"] == state.get("id")), None)
        if entry is None or now - at > _FIXABLE_FOR or (newer and newer > at):
            return None
        if last_reply is not None and not last_reply.startswith(_OURS) and not re.search(r"\bcancel\b", content, re.IGNORECASE):
            return None     # "never mind" is about whatever was said last.
        return _remove([entry])
    if len(content) > 300 or content.strip().endswith("?") or not _DROP.search(content) or _NEW_ASK.search(content):
        return None
    named = bool(_REMINDER_WORD.search(content))
    pending = _pending()
    # A repeating post is something set up on purpose: only by name, never by being the only one there.
    single = [e for e in pending if not e.get("repeat")]
    about = _words(content)
    hits = [e for e in pending if _words(_about(e)) & about]
    if named and re.search(r"\b(all|every|both)\b[^.]*\breminders\b", content, re.IGNORECASE):
        hits = single
    elif not hits and named and len(single) == 1 and not about - {"already", "thank", "thanks"}:
        hits = single
    elif not named and not _DROP_UNNAMED.search(content):
        return None
    if not hits:
        if not named:
            return None
        if not single:
            return "There is no reminder waiting, so there was nothing to cancel."
        rows = "\n".join(f"- {_about(e)} ({said(datetime.fromisoformat(e['due']), now)})" for e in single)
        return f"Which one? These are waiting:\n{rows}"
    if not named and len(hits) > 1:
        return None
    return _remove(hits)


def _remove(hits: list[dict]) -> str:
    from agents import scheduled
    gone = {e["id"] for e in hits}
    scheduled._save([e for e in scheduled._load() if e["id"] not in gone])
    left = {e["id"] for e in scheduled._load()} & gone
    if left:
        return "I could not cancel that. It is still set."
    for e in hits:
        logger.info("Reminder %s cancelled", e["id"])
    return "Cancelled, it will not come: " + "; ".join(_about(e) for e in hits) + "."


_LIST = re.compile(r"^\W*(?:igor[,\s]+)?(?:(?:what|which|any|show|list|do i have|are there|give me|see)\b[^?.!]{0,30})?"
                   r"\breminders\b(?:\s+(?:do i have|are (?:set|pending|there|waiting)|i have|set|pending|coming up|waiting|today|tomorrow|this week))?\s*\W*$",
                   re.IGNORECASE)


# 2026-12: "Whats scheduled?" was answered with IGOR's own jobs. Status still lists those.
_PLANS = re.compile(r"^\W*(?:igor[,\s]+)?(?:what(?:'?s| is| do i have| have i got)|anything|do i have anything)\s+"
                    r"(?:scheduled|coming up|on my (?:schedule|calendar|plate))(?:\s+(?:today|tomorrow|this week))?\W*$", re.IGNORECASE)


def _list(content: str, now: datetime) -> Optional[str]:
    if not _LIST.match(content) and not _PLANS.match(content):
        return None
    pending = _pending()
    if not pending:
        return "No reminders are waiting."
    return "Waiting:\n" + "\n".join(
        f"- {said(datetime.fromisoformat(e['due']), now)}: {_about(e)[:160]}"
        + (f" (repeats {e['repeat']})" if e.get("repeat") else "") for e in pending)


def answer(content: str, now: Optional[datetime] = None, last_reply: Optional[str] = None,
           newer: Optional[datetime] = None) -> Optional[str]:
    """The reply when the message is about a reminder this can handle with certainty, else None."""
    from agents import scheduled
    now = now or datetime.now(timezone.utc)
    content = (content or "").strip()
    try:
        for step in (_list, lambda c, n: _set(c, n, last_reply), lambda c, n: _fix(c, n, last_reply), lambda c, n: _cancel(c, n, last_reply, newer)):
            reply = step(content, now)
            if reply is not None:
                return reply
    except scheduled._Unreadable as e:
        logger.error("Reminders: the store is unreadable - %s", e)
        return "I cannot read my reminder list right now, so nothing was changed. This needs fixing before I can set one."
    return None

