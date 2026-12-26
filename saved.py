"""What the user hands IGOR to hold: ideas, links, photos and files, in folders, given back as they came.

Until 2026-12-26 a photo sent "for reference" was kept only as a model's description of it, a link only as
a line of conversation, and "putting this here" got a chat reply. Nothing could be asked for later.

It is code from end to end: what was sent is stored as sent, the reply says which folder it went to only
after the file and the index have been read back, and a search looks at what is stored and says so when
there is nothing. The one model involved is the vision model that already describes a photo on arrival,
and its words are kept beside the photo so that it can be found by what is in it.

memory/saved/index.json lists everything, memory/saved/files/ holds the originals, and each folder has a
readable <Folder>.md, which the hourly notes backup carries. The daily archive carries all of it. Page
titles, descriptions and file names are other people's words, so the folder is one of react's untrusted ones.
"""

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import clock
import config

logger = logging.getLogger(__name__)

_MB = 1024 * 1024
_MAX_FILE = 8 * _MB              # What a bot may send back in a DM, as in deliver.py.
_MAX_STORE = 200 * _MB           # The PC keeps a full copy a day.
_MAX_TEXT = 6000
_RECENT = timedelta(minutes=20)
_KEEP_DELETED = timedelta(days=30)
_SHOWN = 15

IDEAS, LINKS, PHOTOS, FILES = "Ideas", "Links", "Photos", "Files"
_KIND_FOLDER = {"idea": IDEAS, "link": LINKS, "photo": PHOTOS, "file": FILES}
_ALIAS = {"idea": "idea", "ideas": "idea", "inspiration": "idea", "inspirations": "idea", "thought": "idea",
          "thoughts": "idea", "link": "link", "links": "link", "photo": "photo", "photos": "photo", "picture": "photo",
          "pictures": "photo", "pic": "photo", "pics": "photo", "image": "photo", "images": "photo",
          "screenshot": "photo", "screenshots": "photo", "file": "file", "files": "file", "document": "file",
          "documents": "file", "pdf": "file", "pdfs": "file"}

_URL = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
_LEAD = r"^\W*(?:(?:hey|ok|okay|igor|please|just|also|and|actually|can you|could you|i'?m|i am)[,\s]+)*"

# IGOR's own notes and lists have their own tools; "save that to my watchlist" is not a folder.
_NOT_FOLDERS = re.compile(
    r"\b(watch ?list|tasks?|to-?do|goals?|preferences|memory|profile|resume|board|digest|schedule|calendar|reminders?|"
    r"skills?|projects|notes|job search|price watch|stock watch|drafts?|proposals?|config)\b", re.IGNORECASE)
_NOT_A_NAME = re.compile(
    r"^(?:case|mind|order|look|read|watch|copy|use|try|show|do|buy|make|get|check|remember|come|go|see|be|have|send|"
    r"share|build|work|think|me|you|it|here|there|later|this|that|the (?:side|end)|phone|computer)\b", re.IGNORECASE)

_PHRASE = re.compile(
    r"\b(?:sav(?:e|ing)|stor(?:e|ing)|stash(?:ing)?|park(?:ing)?|keep(?:ing)?|hold(?:ing)? on to|fil(?:e|ing)|"
    r"(?:put|putting|dropp?|dropping|leave|leaving)(?= (?:this|that|these|it|them|the \w+) (?:here|in|to|under)\b))"
    r"\s+(?:this|that|these|it|them|here|to|in|under|for|the|my)\b"
    r"|\bfor (?:reference|later|safe ?keeping|my records|inspiration|inspo)\b|\bnote to self\b|\bjot(?:ting)? (?:this |that )?down\b"
    r"|^\W*(?:save|keep|store|ideas?|inspiration|inspo|reference)\W*$|^\W*(?:save|ideas?|inspiration|inspo)\s*:", re.IGNORECASE)

_IDEA = re.compile(
    _LEAD + r"(?:here'?s\s+)?(?:an?\s+|my\s+|another\s+|new\s+|random\s+|quick\s+)*"
    r"(?:idea|inspiration|inspo|thought|note to self)s?(?:\s+(?:for|in|to)\s+(?:the\s+|my\s+)?([\w' -]{2,30}?)(?:\s+folder)?)?"
    r"\s*(?::|\s-\s|\n)\s*(\S.*)$", re.IGNORECASE | re.DOTALL)
# "video idea: ...", "I just thought of something: ...", "New idea. ...": kept whole.
_IDEA_TOO = re.compile(
    _LEAD + r"(?:(?!that|it|this|what|no|not|good|bad|great|nice|any|your|the|best|worst|only|one|save|i\b)[\w']+\s+){1,2}idea\s*(?::|\s-\s)\s*\S"
    r"|" + _LEAD + r"(?:(?:new|another)\s+)?idea\.\s+\S|" + _LEAD + r"i\s+(?:just\s+)?(?:thought of|had)\s+(?:something|an? (?:\w+ )?idea)\s*:\s*\S",
    re.IGNORECASE)
_ADD_TO = re.compile(
    _LEAD + r"(?:add|put|file)\s+(?:(?:this|that)\s+)?(?:to|in|into|under)\s+(?:the\s+|my\s+)?([\w' -]{2,30}?)(\s+folder)?\s*:\s*(\S.*)$",
    re.IGNORECASE | re.DOTALL)
_ADD_X_TO = re.compile(
    _LEAD + r"(?:add|put|save|file)\s+(\S.{2,}?)\s+(?:to|in|into|under)\s+(?:the\s+|my\s+)([\w' -]{2,30}?)(\s+folder)?\W*$",
    re.IGNORECASE | re.DOTALL)
_SAVE_TEXT = re.compile(
    _LEAD + r"(?:save|saving|store|storing|stash|park|jot|jotting|putting|keep|dropping)\b([^:\n]{0,60})(?::|\n)\s*(\S.*)$",
    re.IGNORECASE | re.DOTALL)
_JOT = re.compile(_LEAD + r"(?:jot down|note to self[,:]?|save (?:this|the|my) (?=idea|thought))\s*(\S.{5,})$", re.IGNORECASE | re.DOTALL)
_SAVE_THAT = re.compile(
    _LEAD + r"(?:save|store|stash|keep|hold on to|file)\s+(?:this|that|it|these|them|those|the last (?:one|thing))"
    r"(?:\s+(idea|thought|link|photo|picture|pic|image|screenshot|file|document|one)s?)?"
    r"((?:\s+(?:for (?:me|later|reference)|please|too|as well))*)"
    r"(?:\s+(?:to|in|into|under)\s+(?:the\s+|my\s+|a\s+)?(?:new\s+)?(?:folder (?:called|named)\s+)?([\w' -]{2,30}?)(?:\s+folder)?)?"
    r"(?:\s+(?:for (?:me|later|reference)|please))*\W*$", re.IGNORECASE)
_INTO = re.compile(
    r"\b(?:to|in|into|under)\s+(?:the\s+|my\s+|a\s+)?(?:new\s+)?(?:folder (?:called|named)\s+)?([\w'][\w' -]{1,29}?)"
    r"(\s+folder)?(?=\s*(?:[:.,!\n]|$|please|for (?:me|later|reference)|https?:))", re.IGNORECASE)
_RENAME = re.compile(_LEAD + r"rename\s+(?:the\s+|my\s+)?(?:folder\s+)?([\w' -]{2,30}?)(?:\s+folder)?\s+(?:to|as)\s+([\w' -]{2,30}?)\W*$",
                     re.IGNORECASE)
_DROP_FOLDER = re.compile(_LEAD + r"(?:delete|remove)\s+(?:the\s+|my\s+)?(?:folder\s+([\w' -]{2,30}?)|([\w' -]{2,30}?)\s+folder)\W*$", re.IGNORECASE)
_BY_WORDS = re.compile(
    _LEAD + r"(delete|remove|move)\s+(?:the|my|that)\s+(\S.{0,80}?)\s+(idea|link|photo|picture|pic|image|screenshot|file)"
    r"(?:\s+(about .{2,60}?|of .{2,60}?))?(?:\s+(?:to|in|into)\s+(?:the\s+|my\s+)?([\w' -]{2,30}?)(?:\s+folder)?)?\W*$", re.IGNORECASE)
_BARE = re.compile(r"^\W*(?:my\s+)?(ideas|links|photos|pictures|files|folders|saved(?: (?:things|stuff|items))?)\s*[.!]?\s*$", re.IGNORECASE)
_NEW_FOLDER = re.compile(
    _LEAD + r"(?:make|create|add|start|new)\s+(?:me\s+)?(?:an?\s+)?(?:new\s+)?(?:folder\s+(?:called|named|for)?\s*:?\s*([\w' -]{2,30}?)"
    r"|([\w' -]{2,30}?)\s+folder)\W*$", re.IGNORECASE)
_TALKED = re.compile(r"\bi(?:'ve| have| had|'ve had| just had| got| just got)(?: just)?(?: had| got)? an(?:other)? (?:\w+ )?idea\b",
                     re.IGNORECASE)

_FIND = re.compile(
    _LEAD + r"(find|show|send|get|give|pull up|bring up|open|look (?:for|up|in)|search|list|see|where(?:'?s| is| are| did)|"
    r"what(?:'?s| is| was| were| are| did| do| have)?|which|do i have|did i save|have i saved|any)\b(.*)$", re.IGNORECASE)
_STORED = re.compile(r"\b(?:saved?|stored|folders?|you(?:'re| are) (?:holding|keeping))\b", re.IGNORECASE)
_COMMON = set("a an the of for and or my your me i it that this those these is was are were be in on at with from about to up "
              "some any all have has had did do find show send get give pull bring open look search list see where what which "
              "saved save stored store put sent kept folder folders one ones please igor you back again ago related "
              "ive weve everything anything stuff thing things last latest newest recent wheres whats here there so far when can".split())
_NUMBERED = re.compile(
    _LEAD + r"(?:(show|send|open|get|give me|pull up|delete|remove|move|put)\s+(?:me\s+)?)?(?:number\s+|saved\s+)?(#?)(\d{1,5})"
    r"(?:\s+(?:to|in|into|under)\s+(?:the\s+|my\s+)?(?:new\s+)?([\w' -]{2,30}?)(?:\s+folder)?)?(?:\s+please)?\W*$", re.IGNORECASE)
_THAT = re.compile(
    _LEAD + r"(delete|remove|move|put|bring|restore|send|show|open)\s+(?:me\s+)?(?:that|it|this|that one)(?: (?:idea|link|photo|picture|file|one))?"
    r"(\s+back)?(?:\s+(?:to|in|into|under)\s+(?:the\s+|my\s+)?(?:new\s+)?([\w' -]{2,30}?)(?:\s+folder)?)?(?:\s+please)?\W*$",
    re.IGNORECASE)

_ONLY_SAVING = set("save saving keep keeping store storing put putting this that it these link links here just for later reference "
                   "please my the to igor me".split())

_held: dict = {}        # The last files sent, so "save that" a minute later still has the original.
_last: dict = {}        # The item last saved or shown, and the words of the last reply.


class _Unreadable(Exception):
    pass


def _dir():
    return config.MEMORY_DIR / "saved"


def _load() -> dict:
    try:
        data = json.loads((_dir() / "index.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"next": 1, "folders": [IDEAS, LINKS, PHOTOS, FILES], "items": []}
    except (OSError, ValueError) as e:
        raise _Unreadable(f"{type(e).__name__}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise _Unreadable("not a list of saved things")
    return data


def _write(path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _store(data: dict, now: datetime) -> None:
    """The index, then the readable page for each folder. Deleted things go for good after a month."""
    root = _dir()
    root.mkdir(parents=True, exist_ok=True)
    gone = [i for i in data["items"] if i.get("deleted") and now - datetime.fromisoformat(i["deleted"]) > _KEEP_DELETED]
    data["items"] = [i for i in data["items"] if i not in gone]
    _write(root / "index.json", json.dumps(data, indent=1, ensure_ascii=False))
    for item in gone:
        if item.get("file"):
            (root / "files" / item["file"]).unlink(missing_ok=True)
    for folder in data["folders"]:
        rows = [i for i in _live(data) if i["folder"] == folder]
        lines = [f"# {folder}", ""] + ["- " + _row(i, 2000) + (f" (files/{i['file']})" if i.get("file") else "")
                                       + (f"\n  Shows: {' '.join(i['about'].split())[:600]}" if i.get("about") else "")
                                       for i in reversed(rows)]
        _write(root / f"{folder}.md", "\n".join(lines) + "\n")


def _live(data: dict) -> list[dict]:
    return [i for i in data["items"] if not i.get("deleted")]


def _day(item: dict) -> str:
    local = datetime.fromisoformat(item["at"]).astimezone(clock.USER_TZ)
    return f"{local:%b} {local.day}"


def _label(item: dict, cap: int = 200) -> str:
    text = " ".join((item.get("text") or "").split())
    if item.get("url"):
        text = " - ".join(p for p in (item.get("title"), text) if p) or item["url"]
    elif item.get("file"):
        text = text or " ".join((item.get("about") or "").split())[:120] or item.get("name", "")
    return text if len(text) <= cap else text[:cap].rsplit(" ", 1)[0] + "..."


def _row(item: dict, cap: int = 200) -> str:
    label = _label(item, cap)
    return f"#{item['id']} {label}" + (f" {item['url']}" if item.get("url") and item["url"] not in label else "") + f" ({_day(item)})"


def _plural_free(word: str) -> str:
    return re.sub(r"(?<=\w{3})s$", "", word)


def _folder(name: str, data: dict) -> Optional[str]:
    """The folder that exists under this name, whatever its case or number."""
    key = _plural_free(re.sub(r"\s*folder$", "", name.strip().lower()))
    if name.strip().lower() in _ALIAS:
        return _KIND_FOLDER[_ALIAS[name.strip().lower()]]
    return next((f for f in data["folders"] if _plural_free(f.lower()) == key), None)


def _named(name: str, data: dict, certain: bool = False) -> Optional[str]:
    """A folder to put something in: one that exists, or a new one if this reads like a folder's name."""
    name = re.sub(r"[^\w' -]", "", name or "").strip(" -'")
    if not name:
        return None
    found = _folder(name, data)
    if found:
        return found
    if len(name) > 30 or name.isdigit() or _NOT_FOLDERS.search(name) or _NOT_A_NAME.match(name):
        return None
    if not certain and len(name.split()) > 2:
        return None
    new = name[0].upper() + name[1:]
    data["folders"].append(new)
    return new


def _add(data: dict, kind: str, folder: Optional[str], now: datetime, **fields) -> dict:
    item = {"id": data["next"], "kind": kind, "folder": folder or _KIND_FOLDER[kind], "at": now.isoformat(),
            **{k: v for k, v in fields.items() if v}}
    data["next"] += 1
    data["items"].append(item)
    return item


def _confirmed(items: list[dict]) -> bool:
    """Read back from disk: "Saved" is only said about something that is there."""
    try:
        there = {i["id"]: i for i in _live(_load())}
    except _Unreadable:
        return False
    for item in items:
        if item["id"] not in there:
            return False
        if item.get("file") and (_dir() / "files" / item["file"]).stat().st_size != item["size"]:
            return False
    return True


def _saved_line(items: list[dict]) -> str:
    folders = list(dict.fromkeys(i["folder"] for i in items))
    if len(items) == 1:
        return f"Saved to {folders[0]}, #{items[0]['id']}: {_label(items[0], 160)}"
    return f"Saved {len(items)} to {' and '.join(folders)}:\n" + "\n".join(f"- #{i['id']} {_label(i, 120)}" for i in items)


def _finish(data: dict, items: list[dict], now: datetime) -> str:
    _store(data, now)
    if not _confirmed(items):
        logger.error("Saved: %s could not be read back", [i["id"] for i in items])
        return "I could not save that: it was not there when I checked. Please send it again."
    _touch(items[-1], now)
    return _saved_line(items)


def _touch(item: dict, now: datetime) -> None:
    _last.update(id=item["id"], at=now)


def touched() -> Optional[datetime]:
    """When something here was last saved or shown, so "cancel that" can go to whichever came last."""
    return _last.get("at")


# --- links -------------------------------------------------------------------------------------------

async def _title(url: str) -> str:
    """What a page calls itself, so a bare link can be found by words later. Empty if it will not say."""
    import html
    import urllib.request
    from urllib.parse import quote, urlsplit
    import heartbeats
    import url_safety

    host = (urlsplit(url).hostname or "").lower()
    video = host.endswith(("youtube.com", "youtu.be"))
    ask = f"https://www.youtube.com/oembed?format=json&url={quote(url, safe='')}" if video else url

    def _sync() -> str:
        if url_safety.problem(ask):
            return ""
        request = urllib.request.Request(ask, headers={"User-Agent": heartbeats._AGENT})
        with urllib.request.build_opener(heartbeats._CheckedRedirects).open(request, timeout=8) as resp:
            body = resp.read(400_000).decode(resp.headers.get_content_charset() or "utf-8", "replace")
        if video:
            found = json.loads(body)
            return f"{found.get('title', '')} ({found.get('author_name', '')})"
        m = (re.search(r"<meta[^>]+property=[\"']og:title[\"'][^>]+content=\"([^\"]+)\"", body, re.IGNORECASE)
             or re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL))
        return m.group(1) if m else ""

    try:
        said = await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(None, _sync), 12)
    except Exception as e:
        logger.info("No title for a saved link - %s", type(e).__name__)
        return ""
    return " ".join(html.unescape(said).split())[:160]


async def _keep_links(content: str, folder: str, now: datetime, note: str = "") -> str:
    """folder is what the user called it, "" when they did not."""
    urls = list(dict.fromkeys(u.rstrip(".,;:!?)*_") for u in _URL.findall(content)))[:5]
    titles = await asyncio.gather(*(_title(u) for u in urls))
    data = _load()          # After the wait: something else may have been saved meanwhile.
    where = _named(folder, data) if folder else None
    new, old = [], []
    for url, title in zip(urls, titles):
        held = next((i for i in _live(data) if i.get("url") == url), None)
        if held:
            old.append(held)
        else:
            new.append(_add(data, "link", where, now, url=url, title=title, text=note[:_MAX_TEXT]))
    if not new:
        _touch(old[-1], now)
        return "\n".join(f"Already in {i['folder']} since {_day(i)}, #{i['id']}: {_label(i, 160)}" for i in old)
    return _finish(data, new, now)


# --- photos and files --------------------------------------------------------------------------------

async def hold(attachments, now: Optional[datetime] = None) -> None:
    """Take the originals as they arrive. Voice notes are words, and are already read as such."""
    from agents import inbound
    held, missed = [], []
    for a in list(attachments)[:10]:
        kind = inbound._kind(a.filename, a.content_type)
        if kind == "voice":
            continue
        if (a.size or 0) > _MAX_FILE or sum(len(h["data"]) for h in held) > 3 * _MAX_FILE:
            missed.append(f"{a.filename} is {inbound._size(a.size or 0)}, over the 8 MB I can send back, so it is not kept")
            continue
        try:
            held.append({"name": a.filename, "kind": "photo" if kind == "image" else "file", "data": await a.read()})
        except Exception as e:
            logger.error("Could not take a sent file - %s: %s", type(e).__name__, e)
            missed.append(f"{a.filename} did not download, so it is not kept")
    _held.clear()
    if held or missed:
        _held.update(files=held, missed=missed, at=now or datetime.now(timezone.utc), about={})


def _descriptions(parts: list[str]) -> dict:
    from agents.react import _UNTRUSTED_CLOSE, _UNTRUSTED_OPEN
    out = {}
    for part in parts:
        m = re.match(r"\[(?:Image \d+|Document) the user sent[,:] (.+?)(?:, as described| - )", part)
        if m and _UNTRUSTED_OPEN in part:
            out[m.group(1)] = part.split(_UNTRUSTED_OPEN, 1)[1].split(_UNTRUSTED_CLOSE, 1)[0].strip()[:1500]
    return out


def _keep_held(folder: str, note: str, now: datetime) -> Optional[str]:
    files, missed = _held.get("files") or [], _held.get("missed") or []
    if not files:
        return f"I could not save that: {'; '.join(missed)}." if missed else None
    data = _load()
    where = _named(folder, data) if folder else None
    used = sum(i.get("size", 0) for i in data["items"])
    if used + sum(len(f["data"]) for f in files) > _MAX_STORE:
        return "I could not save that: the space for saved files is full. Delete some first."
    room = _dir() / "files"
    room.mkdir(parents=True, exist_ok=True)
    items = []
    for f in files:
        item = _add(data, f["kind"], where, now, name=f["name"], text=note[:_MAX_TEXT],
                    about=_held.get("about", {}).get(f["name"], ""))
        item["file"] = f"{item['id']}-" + (re.sub(r"[^\w.-]+", "_", f["name"]).strip("._")[-80:] or "file")
        item["size"] = len(f["data"])
        (room / item["file"]).write_bytes(f["data"])
        items.append(item)
    said = _finish(data, items, now)
    if said.startswith("Saved"):
        _held["kept"] = True
    return said + (f"\n{'; '.join(missed)}." if missed else "")


async def arrived(said: str, parts: list[str], now: Optional[datetime] = None) -> tuple[Optional[str], str]:
    """A message with files on it, already held: (the whole reply, "") when it was sent to be kept, or
    (None, a line for the end of the reply) when it was also sent to be read."""
    now = now or datetime.now(timezone.utc)
    if not _held or (not _held.get("files") and not _held.get("missed")):
        return None, ""
    _held["about"] = _descriptions(parts)
    said = (said or "").strip()
    try:
        if said.endswith("?"):
            return None, ""
        if _PHRASE.search(said) or _IDEA.match(said):
            return _keep_held(_folder_in(said), said, now), ""
        if said:
            return None, ""
        files = _held.get("files") or []
        if not files:
            return None, f"-# {'; '.join(_held['missed'])}."
        if all(f["kind"] == "photo" for f in files):
            return _keep_held("", "", now), ""
        # Discord turns a long paste into message.txt: that is a message to read, not a file to hold.
        if not any(f["name"].lower() == "message.txt" for f in files):
            reply = _keep_held("", "", now) or ""
            return None, "-# " + reply.replace("\n", "\n-# ")
    except (_Unreadable, OSError) as e:
        return _broken(e), ""
    return None, ""


def _broken(e: Exception) -> str:
    logger.error("Saved things cannot be reached - %s: %s", type(e).__name__, e)
    return "I cannot reach your saved things right now, so nothing was changed. This needs fixing."


# --- text --------------------------------------------------------------------------------------------

def _folder_in(text: str) -> str:
    """The folder a "save this" names, or ""."""
    m = _INTO.search(_URL.sub(" ", text))
    if not m or _NOT_A_NAME.match(m.group(1)) or _NOT_FOLDERS.search(m.group(1)):
        return ""
    return m.group(1)


def _keep_text(text: str, folder: str, now: datetime, about: str = "") -> str:
    data = _load()
    where = _named(folder, data) if folder else None
    return _finish(data, [_add(data, "idea", where, now, text=text.strip()[:_MAX_TEXT], about=about[:_MAX_TEXT])], now)


async def _save(content: str, exchange: tuple[str, str], now: datetime) -> Optional[str]:
    if re.search(r"\bas an?\b|\b(?:file|document) (?:called|named)\b", content[:80], re.IGNORECASE):
        return None         # "save that as a PDF", "as a skill"
    urls = _URL.findall(content)
    words = _URL.sub(" ", content).strip()
    if urls:
        if not re.search(r"\w", words):
            reply = await _keep_links(content, "", now)
            return reply + ("\nSay summarize it if you want it read." if len(urls) == 1 and reply.startswith("Saved") else "")
        about_an_idea = len(words) <= 80 and re.search(r"\b(?:idea|inspiration|inspo)\b", words, re.IGNORECASE)
        if words.endswith("?") or len(words) > 400 or not (_PHRASE.search(words) or _IDEA.match(content) or about_an_idea):
            return None
        bare = set(re.findall(r"[a-z']+", words.lower())) <= _ONLY_SAVING
        return await _keep_links(content, _folder_in(content), now, note="" if bare else " ".join(words.split()))

    m = _SAVE_THAT.match(content)
    if m:
        if m.group(3) and (_NOT_FOLDERS.search(m.group(3)) or _NOT_A_NAME.match(m.group(3))):
            return None
        folder, noun = m.group(3) or "", _ALIAS.get((m.group(1) or "").lower(), "")
        fresh = _held and now - _held["at"] < _RECENT
        if fresh and not _held.get("kept") and noun in ("", "photo", "file"):
            return _keep_held(folder, "", now)
        if noun in ("photo", "file"):
            return "I no longer have the original of that. Send it again and I will keep it."
        asked, answered = exchange
        if not asked:
            return None
        links = _URL.findall(asked)
        if links and noun in ("", "link"):
            return await _keep_links(asked, folder, now)
        if noun == "link":
            links = _URL.findall(answered)
            return await _keep_links(answered, folder, now) if links else None
        return _keep_text(asked, folder, now, about=answered)

    if _IDEA_TOO.match(content) and not _IDEA.match(content):
        return _keep_text(content, "", now)
    m = _ADD_TO.match(content)
    if m:
        folder, text = m.group(1) if m.group(2) or _folder(m.group(1), _load()) else "", m.group(3)
        return _keep_text(text, folder, now) if folder and not _NOT_FOLDERS.search(folder) else None
    m = _ADD_X_TO.match(content)
    if m and (m.group(3) or _folder(m.group(2), _load())) and not _NOT_FOLDERS.search(m.group(2)):
        if m.group(1).lower() not in ("this", "that", "it", "these", "them", "those"):
            return _keep_text(m.group(1), m.group(2), now)
    m = _IDEA.match(content)
    if m:
        named, text = m.group(1), m.group(2)
        folder = _folder(named, _load()) if named else ""
        return _keep_text(text if folder or not named else f"For {named}: {text}", folder or "", now)
    m = _SAVE_TEXT.match(content)
    if m and (_PHRASE.search(content[:len(content) - len(m.group(2))]) or not m.group(1).strip()):
        if _NOT_FOLDERS.search(m.group(1)):
            return None
        return _keep_text(m.group(2), _folder_in(m.group(1) + ":"), now)
    m = _JOT.match(content)
    if m and not content.endswith("?"):
        return _keep_text(m.group(1), "", now)
    return None


def idea_in(content: str, now: Optional[datetime] = None) -> str:
    """ "I had an idea for ..." is talk, and gets its answer. It is kept as well, with a line saying so."""
    if not _TALKED.search(content) or not 30 <= len(content) <= _MAX_TEXT:
        return ""
    try:
        return "-# " + _keep_text(content, "", now or datetime.now(timezone.utc)).split(":")[0]
    except (_Unreadable, OSError) as e:
        return "-# " + _broken(e)


# --- finding and changing ----------------------------------------------------------------------------

def _tokens(text: str) -> set:
    return {_plural_free(w) for w in re.findall(r"[a-z0-9]+", text.lower().replace("'", ""))}


def _overview(data: dict) -> str:
    rows = [f"- {f}: {n}" for f in data["folders"]
            if (n := sum(i["folder"] == f for i in _live(data))) or f not in _KIND_FOLDER.values()]
    return "Your folders:\n" + "\n".join(rows) if rows else "Nothing is saved yet."


def _listing(title: str, items: list[dict]) -> str:
    newest = sorted(items, key=lambda i: i["id"], reverse=True)
    rows = "\n".join("- " + _row(i, 140) for i in newest[:_SHOWN])
    more = f"\nand {len(items) - _SHOWN} older. Add a word to narrow it." if len(items) > _SHOWN else ""
    return f"{title}\n{rows}{more}\nSay show and a number for any of these."


async def _give(item: dict, now: datetime) -> str:
    """One thing, as it came."""
    _touch(item, now)
    where = f"From {item['folder']}, saved {_day(item)}, #{item['id']}"
    if item.get("file"):
        import deliver
        path = _dir() / "files" / item["file"]
        try:
            data = path.read_bytes()
        except OSError as e:
            logger.error("Saved file %s is missing - %s", item["file"], type(e).__name__)
            return f"{where}, but the file itself is missing. I am sorry; that one is lost."
        if deliver._sender is None or not await deliver._sender(data, item["name"]):
            return f"{where}. It is here, but it would not send just now."
        note = " ".join((item.get("text") or "").split())
        return f"{where}{': ' + note[:300] if note else '.'}"
    if item.get("url"):
        return f"{where}: {_label(item, 400)}" + ("" if item["url"] in _label(item, 400) else f"\n{item['url']}")
    body = f"{where}:\n{item['text']}"
    return body + (f"\n\nWhat I said about it:\n{item['about'][:1500]}" if item.get("about") else "")


def _matching(words: str, kind: str, data: dict) -> list[dict]:
    query = _tokens(words) - {_plural_free(c) for c in _COMMON}
    return [i for i in _live(data) if query and query <= _searched(i) and (i["kind"] == kind or i["folder"] == _KIND_FOLDER[kind])]


def _searched(item: dict) -> set:
    return _tokens(" ".join(str(item.get(k, "")) for k in ("text", "title", "about", "name", "url", "folder")))


async def _tidy(content: str, now: datetime) -> Optional[str]:
    """Folders made, renamed and removed, and things deleted or moved by what they are called."""
    m = _RENAME.match(content)
    data = _load()
    if m:
        old, new = _folder(m.group(1), data), re.sub(r"[^\w' -]", "", m.group(2)).strip(" -'")
        if old is None or not new:
            return None
        if old in _KIND_FOLDER.values():
            return f"{old} is where I put things by default, so its name stays. I can make another folder beside it."
        if _folder(new, data) not in (None, old):
            return f"There is already a folder {_folder(new, data)}."
        new = new[0].upper() + new[1:]
        data["folders"][data["folders"].index(old)] = new
        for item in data["items"]:
            item["folder"] = new if item["folder"] == old else item["folder"]
        (_dir() / f"{old}.md").unlink(missing_ok=True)
        _store(data, now)
        return f"{old} is now {new}."
    m = _DROP_FOLDER.match(content)
    if m:
        name = _folder(m.group(1) or m.group(2), data)
        if name is None:
            return None
        inside = sum(i["folder"] == name for i in _live(data))
        if name in _KIND_FOLDER.values() or inside:
            return (f"{name} has {inside} in it. Move or delete those first, so nothing goes that you want." if inside
                    else f"{name} is where I put things by default, so it stays.")
        data["folders"].remove(name)
        for item in data["items"]:      # Deleted things that could still be brought back.
            item["folder"] = _KIND_FOLDER[item["kind"]] if item["folder"] == name else item["folder"]
        (_dir() / f"{name}.md").unlink(missing_ok=True)
        _store(data, now)
        return f"The folder {name} is gone. It was empty."
    m = _BY_WORDS.match(content)
    if m:
        found = _matching(f"{m.group(2)} {m.group(4) or ''}", _ALIAS[m.group(3).lower()], data)
        if len(found) == 1:
            return await _change(m.group(1).lower(), found[0], m.group(5) or "", data, now)
        return _listing(f"{len(found)} match, so say which number:", found) if found else None
    m = _NEW_FOLDER.match(content)
    if m:
        before = len(data["folders"])
        where = _named(m.group(1) or m.group(2), data, certain=True)
        if where:
            _store(data, now)
            return f"Made the folder {where}." if len(data["folders"]) > before else f"There is already a folder {where}."
    return None


async def _find(content: str, now: datetime) -> Optional[str]:
    if _BARE.match(content):
        content = f"show my saved {_BARE.match(content).group(1)}"
    m = _FIND.match(content)
    if not m or len(content) > 200 or "\n" in content:
        return None
    verb, rest = m.group(1).lower(), m.group(2)
    data = _load()
    lower = rest.lower()
    folder = next((f for f in sorted(data["folders"], key=len, reverse=True) if f not in _KIND_FOLDER.values()
                   and re.search(rf"\b{re.escape(f.lower())}\b", lower)
                   and (re.search(r"\bfolder\b|\bsaved\b", lower) or re.search(rf"\b(?:my|in)\s+(?:the\s+|my\s+)?{re.escape(f.lower())}\W*$", lower))), None)
    noun = next((w for w in re.findall(r"[a-z]+", lower) if w in _ALIAS), None)
    kind = _ALIAS.get(noun) if noun else None
    stored = bool(_STORED.search(verb + " " + rest)) and not re.search(r"\bsave (?:money|time|me)\b", lower)
    mine = bool(noun and re.search(rf"\bmy\b(?:\s+\w+){{0,3}}\s+{noun}\b|\b{noun} (?:do|have) i (?:have|got)\W*$", lower))
    pointed = bool(noun and re.search(rf"\b(?:the|that)\b(?:\s+\w+){{0,3}}\s+{noun}\b", lower))
    if not (folder or stored or mine or pointed) or re.search(r"\byou (?:found|sent|wrote|made|save)\b", lower):
        return None

    pool = _live(data)
    if folder:
        pool = [i for i in pool if i["folder"] == folder]
    elif kind:
        pool = [i for i in pool if i["kind"] == kind or i["folder"] == _KIND_FOLDER[kind]]
    query = _tokens(rest) - {_plural_free(c) for c in _COMMON} - {_plural_free(a) for a in _ALIAS}
    if folder:
        query -= _tokens(folder)
    if re.search(r"\b(?:last|latest|newest|most recent)\b", lower) and not query and (stored or mine or "i sent" in lower):
        return await _give(max(pool, key=lambda i: i["id"]), now) if pool else "Nothing is saved there yet."
    if not query:
        if folder or kind and (stored or mine):
            title = folder or _KIND_FOLDER[kind]
            return _listing(f"In {title}:", pool) if pool else f"Nothing in {title} yet."
        return _overview(data) if stored and not kind else None

    scored = [(len(query & _searched(i)), i) for i in pool]
    full = [i for n, i in scored if n == len(query)]
    if full:
        return await _give(full[0], now) if len(full) == 1 else _listing(f"{len(full)} match:", full)
    if not stored and not (mine and kind != "file" and not verb.startswith("wh")):
        return None
    best = max((n for n, _ in scored), default=0)
    if best:
        return _listing("Nothing matches all of that. The nearest:", [i for n, i in scored if n == best])
    return "Nothing I have saved matches that. " + _overview(data)


async def _change(verb: str, item: dict, folder: str, data: dict, now: datetime) -> Optional[str]:
    if verb in ("delete", "remove"):
        item["deleted"] = now.isoformat()
        _store(data, now)
        _touch(item, now)
        return f"Deleted #{item['id']}: {_label(item, 120)}\nSay bring it back if that was wrong. It is gone for good in 30 days."
    if verb in ("move", "put"):
        where = _named(folder, data, certain=True) if folder else None
        if where is None:
            return None
        item["folder"] = where
        _store(data, now)
        _touch(item, now)
        return f"Moved #{item['id']} to {where}: {_label(item, 120)}"
    return await _give(item, now)


async def _act(content: str, last_reply: str, now: datetime) -> Optional[str]:
    """Something said about an item already on the table: its number, or "that"."""
    ours = bool(_last.get("said")) and (last_reply or "").startswith(_last["said"][:80])
    m = _NUMBERED.match(content)
    if m and (ours or m.group(2)):
        data = _load()
        item = next((i for i in _live(data) if i["id"] == int(m.group(3))), None)
        if item is None:
            return f"There is no #{m.group(3)} saved."
        return await _change((m.group(1) or "show").lower(), item, m.group(4) or "", data, now)
    m = _THAT.match(content)
    if not m or not _last.get("at") or now - _last["at"] > _RECENT:
        return None
    verb = m.group(1).lower()
    data = _load()
    item = next((i for i in data["items"] if i["id"] == _last.get("id")), None)
    if item is None:
        return None
    if verb == "restore" or m.group(2):
        if not item.pop("deleted", None):
            return None
        _store(data, now)
        return f"It is back in {item['folder']}, #{item['id']}: {_label(item, 120)}"
    if item.get("deleted") or verb == "bring" or not ours and verb in ("send", "show", "open"):
        return None
    return await _change(verb, item, m.group(3) or "", data, now)


async def answer(content: str, exchange: tuple[str, str] = ("", ""), now: Optional[datetime] = None) -> Optional[str]:
    """The reply when the message keeps, finds or changes a saved thing, else None.

    exchange: the user's last message and IGOR's last reply, which is what "save that" means."""
    now = now or datetime.now(timezone.utc)
    content = (content or "").strip()
    if not content:
        return None
    try:
        reply = await _act(content, exchange[1], now)
        if reply is None:
            reply = await _tidy(content, now)
        if reply is None:
            reply = await _save(content, exchange, now)
        if reply is None:
            reply = await _find(content, now)
    except (_Unreadable, OSError) as e:
        return _broken(e)
    if reply is not None:
        _last["said"] = reply
    return reply
