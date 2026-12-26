"""The digest's news about the models IGOR itself runs on.

Asked for by the user 2026-12-26. The weights of an open model hardly ever change (gpt-oss-120b's last did in
August 2025), so what matters is mostly around them: Groq setting a shutdown date, changing limits, having an
outage, or offering this account a model it did not have. Code reads it from the source and copies it out, with no model
call: a line about IGOR's own model is not left to that model.

The section is left out on a day with nothing new. A shutdown list that cannot be read is said, because
silence there would read as good news.
"""

import asyncio
import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional
from urllib.parse import quote

import config
import watchers
from ai_news import _get, _plain, _when

logger = logging.getLogger(__name__)

STATE = "model_news.json"
_CHANGELOG = "https://console.groq.com/docs/changelog"
_SHUTDOWNS = "https://console.groq.com/docs/deprecations"
_STATUS = "https://groqstatus.com/history.rss"
_WEIGHTS = "https://huggingface.co/api/models/{}/commits/main"
_STORIES = ("https://hn.algolia.com/api/v1/search_by_date?tags=story&numericFilters=points%3E20"
            "&hitsPerPage=30&query={}")
_RECENT = timedelta(days=3)
_LAST_WEEK = 7
_MAX_LINES = 6
_MAX_CHARS = 280
# Changes that reach every model on the account, whichever one the entry names.
_FOR_ALL = re.compile(r"\b(rate limits?|free (?:tier|plan)|token limits?|pricing)\b", re.IGNORECASE)


def _squash(text: str) -> str:
    """"GPT-OSS 120B" and "openai/gpt-oss-120b" both hold "gptoss120b"."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _names_one(text: str, ids) -> bool:
    squashed = _squash(text)
    return any(_squash(i.split("/")[-1]) in squashed for i in ids)


def _short(text: str) -> str:
    """The first two sentences, without markdown."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\\([^A-Za-z0-9\s])", r"\1", text).replace("`", "").replace("**", "")
    text = " ".join(re.split(r"(?<=[.])\s+(?=[A-Z])", " ".join(text.split()))[:2])
    return text if len(text) <= _MAX_CHARS else text[:_MAX_CHARS].rsplit(" ", 1)[0] + "..."


def _day(d: date) -> str:
    return f"{d:%b} {d.day}, {d.year}"


def _changelog(page: str, ids) -> dict:
    """{key: line, or "" for an entry that is not about these models}."""
    found, dated = {}, ""
    for block in re.split(r"\n(?=### |[A-Z][a-z]{2} \d{1,2}\n)", page):
        head = re.match(r"### (\w+)\[(.+?)\]\(#", block)
        if not head:
            day = re.match(r"([A-Z][a-z]{2} \d{1,2})\n", block)
            dated = day.group(1) if day else dated
            continue
        kind, title = head.group(1), _short(head.group(2))
        body = block.split("\n", 1)[1] if "\n" in block else ""
        about = _names_one(title, ids) or _FOR_ALL.search(title)
        found[f"{dated}|{kind}|{title}"] = (
            f"- **{kind} at Groq:** {title}. {_short(body.split(chr(10) + '---')[0])} <{_CHANGELOG}>" if about else "")
    if not found:
        raise ValueError("no entries in the changelog")
    return found


def _shutdowns(page: str, ids, today: date) -> list[tuple[str, str, int]]:
    """(key, line, days left) for each of these models with a shutdown date still ahead."""
    rows = re.findall(r"^\|\s*(\S+)\s*\|\s*(\d\d)/(\d\d)/(\d\d)\s*\|\s*(.*?)\s*\|\s*$", page, re.MULTILINE)
    if not rows:
        raise ValueError("no table in the shutdown list")
    found = []
    for model, month, day, year, instead in rows:
        when = date(2000 + int(year), int(month), int(day))
        left = (when - today).days
        if model not in ids or left < 0:
            continue
        ahead = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
        swap = f" Groq suggests {instead}." if re.search(r"\w", instead) else ""
        found.append((f"{model}|{when}", f"- **Shutdown:** Groq turns off {model}, which IGOR uses, on {_day(when)}, "
                                         f"{ahead}.{swap} <{_SHUTDOWNS}>", left))
    return found


def _incidents(page: bytes, ids, now: datetime) -> dict:
    found = {}
    for item in ET.fromstring(page).iter("item"):
        when = _when(item.findtext("pubDate") or "")
        said = _plain(item.findtext("description") or "")
        link = (item.findtext("link") or "").strip()
        if when and link and now - when <= _RECENT and _names_one(said + " " + (item.findtext("title") or ""), ids):
            found[link] = f"- **Groq status:** {_short(said.split('Affected components')[0])} <{link}>"
    return found


def _weights(page: bytes, model: str) -> dict:
    return {c["id"]: "" if "readme" in c["title"].lower() else
            f"- **Model files changed:** {model} on Hugging Face: {_short(c['title'])}. Groq may not use it yet. "
            f"<https://huggingface.co/{model}/commits/main>" for c in json.loads(page)}


def _stories(page: bytes, about: re.Pattern, now: datetime, seen_urls) -> dict:
    found = {}
    for hit in json.loads(page).get("hits", []):
        title, when = _plain(hit.get("title")), _when(hit.get("created_at"))
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        # The search matches the text of a post too; only one headed with the name is about it.
        if when and now - when <= _RECENT and about.search(title) and url not in seen_urls:
            found[url] = f"- **In the news:** {title} <{url}>"
    return found


def _load() -> dict:
    try:
        data = json.loads((config.MEMORY_DIR / STATE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def status() -> str:
    checked = _load().get("checked")
    return f"News about IGOR's own models: last checked {checked[:10]}" if checked else \
        "News about IGOR's own models: not checked yet"


async def section(models: dict, available: Callable, seen_urls=(), now: Optional[datetime] = None,
                  fetch: Optional[Callable] = None) -> tuple[str, Callable]:
    """(the lines, or "" when nothing is new; a function that marks them told, to call once they are sent).

    models is config.MODELS, and available() gives the ids this account can use now."""
    now = now or datetime.now(timezone.utc)
    fetch = fetch or _get
    ids = set(models.values())
    main = models["chat"]
    family = re.sub(r"-\d+b$", "", main.split("/")[-1])
    about = re.compile(r"\b" + r"[\s.-]?".join(map(re.escape, family.split("-"))) + r"|\bGroq(?:Cloud)?\b", re.IGNORECASE)
    state = _load()
    told = {k: list(v) for k, v in state.items() if isinstance(v, list)}
    loop = asyncio.get_running_loop()

    async def read(url: str) -> bytes:
        return await loop.run_in_executor(None, fetch, url)

    async def changelog() -> dict:
        return _changelog((await read(_CHANGELOG + ".md")).decode("utf-8", "replace"), ids)

    async def incidents() -> dict:
        return _incidents(await read(_STATUS), ids, now)

    async def weights() -> dict:
        return _weights(await read(_WEIGHTS.format(main)), main)

    async def stories() -> dict:
        return {k: v for word in (family, "Groq")
                for k, v in _stories(await read(_STORIES.format(quote(f'"{word}"'))), about, now, seen_urls).items()}

    async def offered() -> dict:
        return {m: f"- **New on Groq:** {m} can now be used on this account. If it can chat, IGOR tests it overnight. "
                   f"<https://console.groq.com/docs/model/{m}>" for m in await available()}

    lines = []
    try:
        page = (await read(_SHUTDOWNS + ".md")).decode("utf-8", "replace")
        for key, line, left in _shutdowns(page, ids, now.date()):
            if key not in told.setdefault("shutdown", []) or left <= _LAST_WEEK:
                lines.append(line)
                told["shutdown"].append(key)
    except Exception as e:
        logger.warning("Model news: shutdown list unavailable - %s: %s", type(e).__name__, e)
        lines.append(f"- Groq's list of model shutdowns could not be read this morning. <{_SHUTDOWNS}>")

    # The last item: whether the source is dated, so a first read is news too. The others are a back catalogue
    # the first time, and only what appears after it is new.
    for name, source, dated in (("offered", offered, False), ("changelog", changelog, False),
                                ("incidents", incidents, True), ("weights", weights, False), ("stories", stories, True)):
        try:
            found = await source()
        except Exception as e:
            logger.warning("Model news: %s unavailable - %s: %s", name, type(e).__name__, e)
            continue
        if dated or name in told:
            lines += [line for key, line in found.items() if line and key not in told.get(name, [])]
        told[name] = told.get(name, []) + list(found)

    def done() -> None:
        watchers._write(STATE, {"checked": now.isoformat(), **{k: list(dict.fromkeys(v)) for k, v in told.items()}})

    if len(lines) > _MAX_LINES:
        logger.info("Model news: %d lines, showing %d", len(lines), _MAX_LINES)
    return "\n".join(lines[:_MAX_LINES]), done
