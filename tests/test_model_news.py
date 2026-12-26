"""The digest's news about the models IGOR runs on (model_news.py).

Run: python tests/test_model_news.py   (repo root, no API calls)

2026-12-26 the user asked for any news or patch notes about the model IGOR runs on. The fixtures copy the
shape of Groq's own pages as read that day.
"""

import asyncio
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
import model_news

_failures: list[str] = []
NOW = datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)
MODELS = {"chat": "openai/gpt-oss-120b", "router": "qwen/qwen3.8-27b", "summary": "openai/gpt-oss-20b"}


def _check(name: str, condition: bool, detail: str = "") -> None:
    print(f"  {'pass' if condition else 'FAIL'}  {name}" + ("" if condition else f"  {detail}"))
    if not condition:
        _failures.append(name)


CHANGELOG = """# Changelog

---

Sep 21

### Deprecated[Qwen 3.6 27B](#qwen-36-27b)

`qwen/qwen3.6-27b` is deprecated. We recommend [openai/gpt-oss-120b](https://x.example/a).

---

Jan 30

### Added[OpenAI GPT-OSS-Safeguard 20B](#safeguard)

A safety model.
"""
NEW_ENTRIES = """# Changelog

---

Dec 27

### Changed[Reasoning Fix for GPT-OSS 120B](#reasoning-fix)

[openai/gpt-oss-120b](https://x.example/b) no longer returns empty content with tool\\_use. Requests need no change. A third sentence.

### Added[Free Tier Rate Limits Raised](#limits)

The free plan now allows more tokens a day.

### Added[Kestrel 9B](#kestrel)

A new small model. It can replace gpt-oss-120b.
""" + CHANGELOG.split("# Changelog\n", 1)[1]


def _shutdowns(*rows) -> str:
    lines = ["## Deprecation History", "", "| Deprecated Model | Shutdown Date | Recommended Replacement Model ID |",
             "| ---------------- | ------------- | -------------------------------- |",
             "| qwen/qwen3-32b   | 07/17/26      | openai/gpt-oss-120b              |"]
    return "\n".join(lines + [f"| {m} | {d} | {r} |" for m, d, r in rows])


def _status(*items) -> str:
    body = "".join(f"<item><title><![CDATA[{t}]]></title><link>https://status.example/{i}</link>"
                   f"<pubDate>{when:%a, %d %b %Y %H:%M:%S} GMT</pubDate><description><![CDATA[{d}]]></description></item>"
                   for i, (t, when, d) in enumerate(items))
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>Status</title>{body}</channel></rss>'


def _commits(*titles) -> str:
    return json.dumps([{"id": t, "title": t, "date": "2026-12-27T01:00:00.000Z"} for t in titles])


def _hn(*stories) -> str:
    return json.dumps({"hits": [{"title": t, "points": 90, "objectID": str(i), "created_at": when.isoformat(),
                                 **({"url": u} if u else {})} for i, (t, u, when) in enumerate(stories)]})


def _pages(changelog=CHANGELOG, shutdowns=None, status=None, commits=None, hn=None):
    pages = {"changelog": changelog, "deprecations": shutdowns or _shutdowns(), "status": status or _status(),
             "huggingface": commits or _commits("Update README.md"), "hn.algolia": hn or _hn()}

    def fetch(url: str) -> bytes:
        for part, text in pages.items():
            if part in url:
                if isinstance(text, Exception):
                    raise text
                return text.encode()
        raise AssertionError(url)
    return fetch


def _run(fetch, available=("openai/gpt-oss-120b",), now=NOW, seen_urls=(), keep=True) -> str:
    async def models():
        if isinstance(available, Exception):
            raise available
        return list(available)
    text, done = asyncio.run(model_news.section(MODELS, models, seen_urls, now=now, fetch=fetch))
    if keep:
        done()
    return text


def _fresh() -> None:
    config.MEMORY_DIR = Path(tempfile.mkdtemp())


def test_first_run() -> None:
    print("first run")
    _fresh()
    _check("the back catalogue is not news", _run(_pages()) == "")
    _check("and nothing the morning after", _run(_pages()) == "")
    _fresh()
    text = _run(_pages(shutdowns=_shutdowns(("openai/gpt-oss-120b", "02/01/27", "acme/kestrel-9b"))))
    _check("a shutdown ahead is told even on the first run", "Feb 1, 2027" in text and "acme/kestrel-9b" in text, text)


def test_changelog() -> None:
    print("changelog")
    _fresh()
    _run(_pages())
    text = _run(_pages(changelog=NEW_ENTRIES))
    _check("an entry about our model", "Reasoning Fix for GPT-OSS 120B" in text, text)
    _check("limits touch every model", "Free Tier Rate Limits Raised" in text, text)
    _check("another model, mentioning ours in passing, is not", "Kestrel" not in text, text)
    _check("links and escapes are plain, two sentences", "with tool_use. Requests need no change." in text
           and "third sentence" not in text and "x.example" not in text, text)
    _check("told once", _run(_pages(changelog=NEW_ENTRIES)) == "")


def test_shutdown() -> None:
    print("shutdown")
    _fresh()
    ours = _shutdowns(("qwen/qwen3.8-27b", "01/20/27", "acme/kestrel-9b"))
    text = _run(_pages(shutdowns=ours))
    _check("names the model, the day and how long", "qwen/qwen3.8-27b" in text and "in 24 days" in text, text)
    _check("quiet in between", _run(_pages(shutdowns=ours), now=NOW + timedelta(days=5)) == "")
    _check("back in the last week", "in 6 days" in _run(_pages(shutdowns=ours), now=NOW + timedelta(days=18)))
    _check("silent once past", _run(_pages(shutdowns=ours), now=NOW + timedelta(days=30)) == "")
    moved = _shutdowns(("qwen/qwen3.8-27b", "03/20/27", "acme/kestrel-9b"))
    _check("a moved date is news", "Mar 20, 2027" in _run(_pages(shutdowns=moved)))
    _check("a model named only as a replacement is not", _run(_pages(shutdowns=_shutdowns(
        ("acme/old", "02/02/27", "openai/gpt-oss-120b")))) == "")


def test_status() -> None:
    print("status")
    _fresh()
    ours = ("Model Issue", NOW - timedelta(hours=5), "<b>Status: Resolved</b><br/>openai/gpt-oss-120b returned errors.")
    other = ("Model Issue", NOW - timedelta(hours=5), "acme/kestrel-9b returned errors.")
    old = ("Model Issue", NOW - timedelta(days=9), "openai/gpt-oss-20b was slow.")
    text = _run(_pages(status=_status(ours, other, old)))
    _check("ours, recent, on the first run too", text.count("\n- ") + 1 == 1 and "gpt-oss-120b returned errors" in text, text)
    _check("no markup", "<b>" not in text and "<br" not in text, text)
    _check("told once", _run(_pages(status=_status(ours, other, old))) == "")


def test_the_rest() -> None:
    print("new models, weights and stories")
    _fresh()
    _run(_pages())
    text = _run(_pages(), available=("openai/gpt-oss-120b", "acme/kestrel-9b"))
    _check("a model this account can now use", "acme/kestrel-9b" in text, text)
    _check("told once", _run(_pages(), available=("openai/gpt-oss-120b", "acme/kestrel-9b")) == "")
    _run(_pages(), available=("openai/gpt-oss-120b",))
    _check("away and back is not new", _run(_pages(), available=("openai/gpt-oss-120b", "acme/kestrel-9b")) == "")

    text = _run(_pages(commits=_commits("Fix chat template", "Update README")))
    _check("a change to the published model", "Fix chat template" in text and "README" not in text, text)

    day = NOW - timedelta(hours=8)
    hn = _hn(("GPT-OSS 2 is out", "https://lab.example/oss2", day), ("A desktop helper", "https://dev.example/x", day),
             ("Groq raises free limits", None, day), ("gpt-oss a year on", "https://dev.example/old", NOW - timedelta(days=9)),
             ("Running GPT-OSS at home", "https://dev.example/told", day))
    text = _run(_pages(hn=hn), seen_urls={"https://dev.example/told"})
    _check("stories naming the model or Groq", "GPT-OSS 2 is out" in text and "Groq raises" in text, text)
    _check("a story with no link of its own", "news.ycombinator.com/item?id=2" in text, text)
    _check("not the rest", not any(t in text for t in ("desktop helper", "a year on", "at home")), text)


def test_failures() -> None:
    print("failures")
    _fresh()
    _run(_pages(changelog=OSError("down")))
    _check("a source first read later is not all news", _run(_pages(changelog=NEW_ENTRIES)) == "")
    _fresh()
    _run(_pages())
    text = _run(_pages(shutdowns=OSError("down"), changelog=NEW_ENTRIES))
    _check("says the shutdown list was not read, and still tells the rest",
           "could not be read" in text and "Reasoning Fix" in text, text)
    _check("a page that lost its table is a failure, not good news",
           "could not be read" in _run(_pages(shutdowns="# We moved")))
    _check("the model list failing is quiet", _run(_pages(), available=RuntimeError("429")) == "")
    _fresh()
    _run(_pages())
    _run(_pages(changelog=NEW_ENTRIES), keep=False)
    _check("not marked told until it was sent", "Reasoning Fix" in _run(_pages(changelog=NEW_ENTRIES)))
    (config.MEMORY_DIR / model_news.STATE).write_text("{not json", encoding="utf-8")
    _check("a broken state file starts over quietly", _run(_pages()) == "")
    _check("status line", "2026-12-27" in model_news.status(), model_news.status())


def test_digest() -> None:
    print("in the digest")
    from agents import monitor, prod_memory
    _fresh()
    (config.MEMORY_DIR / "digest_config.md").write_text("# Digest Config\n\n## Sections\n- model_news\n", encoding="utf-8")
    sent = []

    async def send(text):
        sent.append(text)

    async def broken(text):
        raise OSError("discord down")

    marked = []
    real, real_send, real_off = model_news.section, monitor._send_fn, monitor._off

    async def section(*a, **k):
        return "- **Shutdown:** soon", lambda: marked.append(1)

    async def nothing(*a, **k):
        return "", lambda: marked.append(1)

    async def raises(*a, **k):
        raise ValueError("boom")
    try:
        monitor._off = lambda name: False
        model_news.section, monitor._send_fn = section, broken
        asyncio.run(monitor._morning_digest(now=NOW))
        _check("a digest that did not send marks nothing", marked == [])
        monitor._send_fn = send
        asyncio.run(monitor._morning_digest(now=NOW))
        _check("sent under its heading, then marked", "**IGOR's Model:**\n- **Shutdown:** soon" in sent[-1] and marked == [1], sent[-1])
        model_news.section = nothing
        asyncio.run(monitor._morning_digest(now=NOW))
        _check("no heading on a day with nothing", "IGOR's Model" not in sent[-1], sent[-1])
        model_news.section = raises
        asyncio.run(monitor._morning_digest(now=NOW))
        _check("a fault there does not stop the digest", "Morning Digest" in sent[-1] and len(sent) == 3, str(len(sent)))
    finally:
        model_news.section, monitor._send_fn, monitor._off = real, real_send, real_off
    _check("can be switched by chat", "model_news" in prod_memory._VALID_DIGEST_SECTIONS
           and "model_news" in prod_memory._CONFIG_SYSTEM_PROMPT)


if __name__ == "__main__":
    real_dir = config.MEMORY_DIR
    try:
        for test in (test_first_run, test_changelog, test_shutdown, test_status, test_the_rest, test_failures, test_digest):
            test()
    finally:
        config.MEMORY_DIR = real_dir
    print(f"\n{len(_failures)} failed" if _failures else "\nall passed")
    sys.exit(1 if _failures else 0)
