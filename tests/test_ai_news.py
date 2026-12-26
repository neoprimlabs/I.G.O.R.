"""The digest's AI news from the feeds (ai_news.py).

Run: python tests/test_ai_news.py   (repo root, no API calls)

2026-12-26 the user asked for exactly what is happening in AI as it happens: real and interesting, no
generic articles, no doom. The section had been one search over the past week.
"""

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ai_news

_failures: list[str] = []
NOW = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)


def _check(name: str, condition: bool, detail: str = "") -> None:
    print(f"  {'pass' if condition else 'FAIL'}  {name}" + ("" if condition else f"  {detail}"))
    if not condition:
        _failures.append(name)


def _story(title, hours=3, outlet="The Decoder", url=None, points=0, summary=""):
    return {"title": title, "url": url or "https://news.example/" + "-".join(title.lower().split()),
            "outlet": outlet, "posted": NOW - timedelta(hours=hours), "summary": summary, "points": points}


def _titles(stories):
    return [s["title"] for s in stories]


RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Kestrel 3 &amp;amp; tools ship</title><link>https://lab.example/kestrel-3</link>
<pubDate>Sat, 26 Dec 2026 12:00:00 GMT</pubDate><description>&lt;p&gt;A &lt;b&gt;small&lt;/b&gt; model.&lt;/p&gt;</description></item>
<item><title>No date on this one</title><link>https://lab.example/undated</link></item>
</channel></rss>"""
ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Heron API opens</title>
<link href="https://lab.example/heron"/><published>2026-12-26T09:00:00Z</published><summary>Open to all.</summary></entry></feed>"""
HN = b"""{"hits": [{"title": "Claude agent beats a game", "url": "https://dev.example/game", "points": 412,
 "created_at": "2026-12-26T10:00:00Z", "objectID": "1"},
 {"title": "Ask HN: AI at home", "url": null, "points": 150, "created_at": "2026-12-26T10:00:00Z", "objectID": "77"},
 {"title": "A history of bicycles", "url": "https://dev.example/bikes", "points": 900, "created_at": "2026-12-26T10:00:00Z", "objectID": "2"}]}"""
MEME = b"""<?xml version="1.0"?><rss><channel><item><title>OpenAI ships a thing</title><link>http://www.techmeme.com/261226/p4</link>
<pubDate>Sat, 26 Dec 2026 10:00:00 +0000</pubDate>
<description>&lt;A HREF="http://www.techmeme.com/261226/p4"&gt;x&lt;/A&gt; &lt;A HREF="https://paper.example/story"&gt;y&lt;/A&gt;</description></item></channel></rss>"""


def test_reading_feeds() -> None:
    [s] = ai_news.parse(RSS, "Lab")
    _check("rss: title and text without markup", s["title"] == "Kestrel 3 & tools ship" and s["summary"] == "A small model.", str(s))
    _check("its time", s["posted"] == datetime(2026, 12, 26, 12, tzinfo=timezone.utc))
    [s] = ai_news.parse(ATOM, "Lab")
    _check("atom: link and time", s["url"] == "https://lab.example/heron" and s["posted"].hour == 9, str(s))
    _check("hacker news points", ai_news.parse(HN, "Hacker News")[0]["points"] == 412)
    _check("techmeme's link is the article it points to",
           ai_news.parse(MEME, "Techmeme")[0]["url"] == "https://paper.example/story", str(ai_news.parse(MEME, "Techmeme")))

    def fetch(url):
        if "algolia" in url:
            return HN
        if "mistral" in url:
            return RSS
        raise OSError("down")
    found = _titles(ai_news.gather(fetch))
    _check("a feed that is down does not take the rest with it", "Kestrel 3 & tools ship" in found, str(found))
    _check("a mixed feed gives only its AI stories", "Claude agent beats a game" in found and "A history of bicycles" not in found, str(found))


def test_what_is_worth_showing() -> None:
    keep = _story("Kestrel 3 runs on a phone")
    junk = [_story(t) for t in ("70 of our most helpful tips", "Lab's 2026 year in review", "Why agents will change work",
                                "Is AI making us lonely?", "The dark side of the founder myth", "How to prompt better",
                                "AI and the existential risk of everything", "Video Friday: robots dance")]
    out = _titles(ai_news.shortlist([keep] + junk, NOW))
    _check("generic and doom pieces go, the release stays", out == [keep["title"]], str(out))
    out = ai_news.shortlist([_story("Humanity's Last Exam beaten by Kestrel 3")], NOW)
    _check("a benchmark's name is not doom", len(out) == 1)
    out = ai_news.shortlist([keep, _story("Lab talks regulation")], NOW, exclusions=["regulation"])
    _check("the user's exclusions hold", _titles(out) == [keep["title"]])
    passing = _story("Kestrel 3 deletes files", summary="A passing word on regulation.")
    _check("by headline, not a passing word", len(ai_news.shortlist([passing], NOW, exclusions=["regulation"])) == 1)
    _check("nothing already sent", ai_news.shortlist([keep], NOW, seen=[keep["url"]]) == [])
    many = [_story(f"Alpha{n} beta{n} gamma{n} ships", hours=n + 1) for n in range(9)]
    old = _story("Something older entirely happened here", hours=40)
    _check("a full day looks no further back", old["title"] not in _titles(ai_news.shortlist(many + [old], NOW)))
    _check("a thin day does", old["title"] in _titles(ai_news.shortlist(many[:2] + [old], NOW)))
    _check("never past three days", ai_news.shortlist([_story("Ancient model ships", hours=90)], NOW) == [])


def test_what_people_are_talking_about() -> None:
    stories = [_story("Quiet lab posts small update", hours=1),
               _story("Kestrel 3 deletes research data silently", outlet="The Decoder", url="https://decoder.example/k"),
               _story("Kestrel 3 silently deletes data", outlet="Hacker News", url="https://dev.example/k", points=300)]
    out = ai_news.shortlist(stories, NOW)
    _check("one story from two places is one entry", len(out) == 2, str(_titles(out)))
    _check("on top, with both outlets and its points", out[0]["outlets"] == ["The Decoder", "Hacker News"]
           and out[0]["points"] == 300, str(out[0]))
    _check("linked to the article", out[0]["url"] == "https://decoder.example/k")
    text = ai_news.menu(out, NOW)
    _check("the model sees that", "[1] Kestrel 3" in text and "300 points" in text and "3 hours ago" in text, text)


def test_picking_and_finishing() -> None:
    stories = ai_news.shortlist([_story(f"Alpha{n} beta{n} gamma{n} ships", hours=n + 1) for n in range(8)], NOW)
    _check("numbers in the model's order", ai_news.picked("3, 1", stories) == [stories[2], stories[0]])
    _check("off the list or twice is ignored", ai_news.picked("99, 2, 2, 0", stories) == [stories[1]])
    _check("never more than five", len(ai_news.picked("1,2,3,4,5,6,7", stories)) == ai_news.MAX_STORIES)
    _check("none is none", ai_news.picked("NONE", stories) == [])
    text = ai_news.finish("- [Alpha]: It shipped. Source: [1]\n- [Ghost]: Invented. Source: [9]\n- No source at all.",
                          stories, NOW)
    _check("outlet, age and link come from code", f"The Decoder, 1 hour ago: <{stories[0]['url']}>" in text, text)
    _check("a line with no article behind it is dropped", "Ghost" not in text and "No source" not in text, text)
    _check("ages", [ai_news.age(NOW - timedelta(hours=h), NOW) for h in (0, 1, 23, 30, 60)]
           == ["under an hour ago", "1 hour ago", "23 hours ago", "yesterday", "2 days ago"])


def test_however_the_model_lays_it_out() -> None:
    stories = [{**s, "outlets": [s["outlet"]]} for s in (_story("Kestrel 3 ships"), _story("Heron API opens"))]
    for name, raw in {
        "no dashes": "[Kestrel 3]: It ships. Source: [1]\n\n[Heron API]: It opens. Source: [2]",
        "numbered": "1. Kestrel 3: It ships. Source: [1]\n2. Heron API: It opens. Source: [2]",
        "bold": "- **Kestrel 3**: It ships. Source: [1]\n- **Heron API:** It opens. (Source: [2])",
        "source on its own line": "- [Kestrel 3]: It ships.\n  Source: [1]\n- [Heron API]: It opens.\n  Source: 2",
    }.items():
        text = ai_news.finish(ai_news.bullets_in(raw), stories, NOW)
        _check(name, "- **Kestrel 3:** It ships." in text and "- **Heron API:** It opens." in text
               and text.count("https://") == 2 and "Source" not in text, text)
    headline = "- [Acme Open-Sources Kestrel 3 With Major Gains And A Lot More Throughput]: Acme released a small coding model that runs on a phone. Source: [1]"
    text = ai_news.finish(headline, stories, NOW)
    _check("a headline copied as the topic is dropped", text.startswith("- Acme released a small"), text)
    _check("a version number is not a list number", "3.5 Air ships" in ai_news.bullets_in("- 3.5 Air ships. Source: [1]"),
           ai_news.bullets_in("- 3.5 Air ships. Source: [1]"))


def test_the_whole_section() -> None:
    calls = []

    async def complete(role, system, user, max_tokens):
        calls.append((role, user))
        return "1" if len(calls) == 1 else "- [Kestrel 3]: Lab says it runs on a phone. Source: [1]"

    async def page(url, limit):
        return "Kestrel 3 needs 4 GB of memory."

    async def no_page(url, limit):
        raise OSError("403")

    def fetch(url):
        if "mistral" in url:
            return RSS
        raise OSError("down")

    def run(page_text):
        calls.clear()
        return asyncio.run(ai_news.section(complete, page_text, ["Heron API"], set(), [], now=NOW, fetch=fetch))
    text, stories, _ = run(page)
    _check("a section comes out", "**Kestrel 3:**" in text and len(stories) == 1, text)
    _check("picked knowing what was told", "- Heron API" in calls[0][1], calls[0][1])
    _check("written from the page", "4 GB" in calls[1][1], calls[1][1])
    run(no_page)
    _check("a page that will not open leaves the feed's own words", "A small model." in calls[1][1], calls[1][1])
    calls.clear()
    empty = asyncio.run(ai_news.section(complete, page, [], {"https://lab.example/kestrel-3"}, [], now=NOW, fetch=fetch))
    _check("nothing new spends nothing", empty == ("", [], "") and not calls, str(empty))


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            print(name)
            test()
    print(f"\n{len(_failures)} failure(s)")
    sys.exit(1 if _failures else 0)
