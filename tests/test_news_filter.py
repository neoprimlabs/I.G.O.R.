"""The digest kept sending the same news cycle, and exclusions did nothing.

Run: python tests/test_news_filter.py   (repo root, stdlib only, no API calls)

Measured over the six digests stored in context.db on 2026-09-17: five of six were
dominated by AI safety discourse - slowdown calls, a hoax claim, a rogue-agent
warning, an oversight plan - because the query is "artificial intelligence news",
the top 5 results are whatever the cycle is chewing on, and nothing compares today's
results against what was already sent. The user's words: "I'm sick of seeing 3
headlines on ai safety every morning. They are not productive."

`digest_config.md` already had an Exclusions section. It was annotated
"pending code implementation" and never wired to anything, so what it listed was
ignored. These tests cover the three parts: parsing that section, filtering results
against it and against what was already sent, and remembering what went out.
"""

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config

_failures: list[str] = []


def _check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  pass  {name}")
    else:
        print(f"  FAIL  {name}  {detail}")
        _failures.append(name)


NOW = datetime(2026, 9, 17, 13, 0, tzinfo=timezone.utc)

CONFIG_TEXT = """# Digest Config

## Sections
- tasks
- ai_news
- daily_forecast

## Exclusions
- Apple/iOS focused news
- AI safety debate, slowdown calls, regulation commentary
"""

# Shapes taken from real digests: the first two are what the user is tired of, the
# last two are the kind of thing they said they wanted instead.
SAFETY = {"url": "https://www.bloomberg.com/news/articles/2026-09-14/ai-bosses-safety-call",
          "title": "AI bosses risk clash with Wall Street over safety call",
          "summary": "Altman and Amodei call for a slower pace of frontier AI development."}
HOAX = {"url": "https://www.bbc.com/news/articles/cw980n0nd0qjo",
        "title": "Trump calls AI safety fears a hoax",
        "summary": "The president rejected calls for greater safeguards."}
RELEASE = {"url": "https://groq.com/blog/new-model",
           "title": "Groq serves a new 27B reasoning model",
           "summary": "Throughput and pricing details for the new endpoint."}
TOOLING = {"url": "https://github.blog/2026-09-16-agent-tooling",
           "title": "A smaller tool schema format for agents",
           "summary": "Cuts per-request token overhead for tool definitions."}
APPLE = {"url": "https://www.macrumors.com/2026/09/16/ios-ai",
         "title": "iOS 27 adds on-device summarisation",
         "summary": "Apple ships a new Neural Engine feature."}


def test_parse_exclusions() -> None:
    from agents import monitor

    terms = monitor._parse_exclusions(CONFIG_TEXT)
    _check("apple is excluded", "apple" in terms, str(terms))
    _check("ios is excluded", "ios" in terms, str(terms))
    _check("safety is excluded", "safety" in terms, str(terms))
    _check("slowdown is excluded", "slowdown" in terms, str(terms))
    _check("regulation is excluded", "regulation" in terms, str(terms))
    # "news", "ai" and friends would match every story ever fetched.
    for generic in ("news", "ai", "artificial", "intelligence", "focused", "commentary"):
        _check(f"the generic word {generic!r} is not a filter", generic not in terms, str(terms))
    _check("no Sections entries leak in as exclusions",
           "tasks" not in terms and "ai_news" not in terms, str(terms))


def test_filter() -> None:
    from agents import monitor

    terms = monitor._parse_exclusions(CONFIG_TEXT)
    kept = monitor._filter_news_results([SAFETY, HOAX, RELEASE, TOOLING, APPLE], set(), terms)
    urls = [r["url"] for r in kept]
    _check("the safety story is dropped", SAFETY["url"] not in urls, str(urls))
    _check("the hoax story is dropped", HOAX["url"] not in urls, str(urls))
    _check("the Apple story is dropped", APPLE["url"] not in urls, str(urls))
    _check("the model release is kept", RELEASE["url"] in urls, str(urls))
    _check("the tooling story is kept", TOOLING["url"] in urls, str(urls))

    kept = monitor._filter_news_results([RELEASE, TOOLING], {RELEASE["url"]}, terms)
    _check("a story already sent is not sent again",
           [r["url"] for r in kept] == [TOOLING["url"]], str([r["url"] for r in kept]))

    same_domain = [RELEASE, dict(RELEASE, url="https://groq.com/blog/other", title="Another Groq post")]
    kept = monitor._filter_news_results(same_domain, set(), terms)
    _check("two stories from one domain become one", len(kept) == 1, str(kept))

    _check("with no exclusions configured, nothing is filtered on that basis",
           len(monitor._filter_news_results([SAFETY, HOAX], set(), [])) == 2)

    # 2026-10-28 and 10-29 the digest summarised a listing page as one story.
    listings = [dict(RELEASE, url=u) for u in (
        "https://www.inferama.com/en/news/models", "https://siliconainews.com/topics/ai-models",
        "https://research.example.com/labs/kettle/projects/", "https://research.example.com/labs/kettle/publications/",
        "https://example.com/category/llm/", "https://example.com/", "https://example.com/blog?page=2")]
    listings += [dict(RELEASE, url=u) for u in (
        "https://aistackcrunch.com/new/",
        "https://www.aimadetools.com/blog/ai-dev-weekly-032-gpt-61-terra-gemini-carbon-kimi-copilot-fusion/",
        "https://af.net/realtime/ai-model-releases-october-2026/",
        "https://siloadout.com/releases/week-of-2026-10-26/")]
    _check("listing pages and roundups are not stories", monitor._filter_news_results(listings, set(), []) == [],
           str([r["url"] for r in monitor._filter_news_results(listings, set(), [])]))
    # 2026-11-05 to 11-08, four of seven digest items came from a day's briefing page.
    daily = [dict(RELEASE, url=u) for u in (
        "https://briefing.example/en/briefing/2026-11-08", "https://papers.example/en/papers/2026-11-05",
        "https://kettle.example/news/2026-10-24/", "https://tldr.example/p/2026-11-06-tldr-ai",
        "https://blog.example/ai-compass/2026/10/20/", "https://recap.example/Blog/ai-news-november-03-2026",
        "https://week.example/p/top-ai-news-of-the-week-33-october", "https://today.example/en/daily",
        "https://ticks.example/weekly/2026-W45/")]
    _check("a day's briefing is not a story either", monitor._filter_news_results(daily, set(), []) == [],
           str([r["url"] for r in monitor._filter_news_results(daily, set(), [])]))
    stories = [dict(RELEASE, url=u) for u in (
        "https://openai.com/index/introducing-gpt-6-1-terra/", "https://particle.ai/blog/introducing-particle-1",
        "https://deepmind.google/blog/genie-4-a-new-generation-of-world-simulation/",
        "https://kettle.example/blog/2026-10-23-kettle-k3-flash", "https://news.example/2026/10/19/kettle-launches-k4/",
        "https://docs.example/changelog/post/2026-10-01-kettle-workers/")]
    _check("articles under an index or blog path, or with a date before their name, still count",
           len(monitor._filter_news_results(stories, set(), [])) == 6,
           str([r["url"] for r in monitor._filter_news_results(stories, set(), [])]))


def test_a_story_is_not_told_twice() -> None:
    """2026-10-30: both stories in the digest had gone out within two days, by way of other
    sites. Remembering URLs cannot see that: one story has many."""
    import asyncio
    from agents import monitor, research

    same = monitor._same_story
    _check("a longer name for one story is that story", same("Gemini 4 Carbon", "Google DeepMind Gemini 4 Carbon"))
    _check("however the name is punctuated", same("GPT-6.1 Terra", "GPT 6.1 Terra release"))
    _check("another model is another story", not same("Gemini 4 Carbon", "Gemini 4 Lumen"))
    _check("one shared word is not a story", not same("Gemini", "Gemini 4 Carbon"))
    _check("nor is a generic name", not same("New AI model release", "Particle-1 model release"))

    text = ("- **Gemini 4 Carbon**: The strongest model yet. Source: [1]\n"
            "- [Particle-1]: A small model. Source: [2]\n"
            "- GPT-6.1 Terra: Better visual reasoning. Source: [3]")
    _check("the names are read off the bullets",
           monitor._bullet_topics(text) == ["Gemini 4 Carbon", "Particle-1", "GPT-6.1 Terra"],
           str(monitor._bullet_topics(text)))
    kept = monitor._drop_repeats(text, ["Google DeepMind Gemini 4 Carbon", "GPT 6.1 Terra"])
    _check("what was told goes, what was not stays",
           "Particle-1" in kept and "Gemini" not in kept and "Terra" not in kept, kept)
    # 2026-11-04 and 11-06: no bullet had its label, so neither day's stories were kept.
    bare = ("- Kettle Labs releases Brew-2, a 40B model for tea. Source: https://a.example/brew\n"
            "- Steam 3 Mini is a 7B model that runs on a phone. Source: https://b.example/steam\n"
            "- OpenAI has announced GPT-7 Kettle, a model for kitchens. Source: [3]")
    _check("a bullet with no label is named by its opening words",
           monitor._bullet_topics(bare) == ["Kettle Labs releases Brew-2", "Steam 3 Mini", "OpenAI has announced GPT-7 Kettle"],
           str(monitor._bullet_topics(bare)))
    _check("so the same story told later, labelled or not, is caught",
           monitor._drop_repeats("- GPT-7 Kettle: Kitchens again. Source: [1]\n- Kettle Labs Brew-2: Tea again. Source: [2]"
                                 "\n- Mug Works Saucer 5: A new one. Source: [3]",
                                 monitor._bullet_topics(bare)) == "- Mug Works Saucer 5: A new one. Source: [3]")
    _check("a short bullet's own sentence is not taken as its label",
           monitor._story_name("- Steam 3 Mini ships today. Source: [2]") == "Steam 3 Mini ships today")

    config.MEMORY_DIR = Path(tempfile.mkdtemp())
    today = NOW.strftime("%Y-%m-%d")
    results = [dict(RELEASE, published=today, url=f"https://site{n}.example/stories/story-{n}",
                    title=f"Lab{n} ships Particle{n} engine{n} build{n}") for n in range(3)]
    replies, prompts, asked = [], [], {}

    async def search(query, **kwargs):
        asked.update(kwargs)
        return results

    async def page(url, max_chars):
        return "The article itself."

    async def complete(client, model, system, user, **kwargs):
        prompts.append(user)
        return replies.pop(0)

    def renew(host):
        results[:] = [dict(r, url=f"https://{host}{n}.example/stories/story-{n}") for n, r in enumerate(results)]

    def no_feeds(url):
        raise OSError("offline")

    async def fetch():
        return await monitor._fetch_and_synthesize_ai_news(now=NOW, fetch=no_feeds)

    real = research._run_search, research._page_text, monitor.llm.complete, monitor._client
    try:
        research._run_search, research._page_text, monitor.llm.complete, monitor._client = search, page, complete, object()
        replies += ["1", "- [Gemini 4 Carbon]: The strongest model yet. Source: [1]"]
        first = asyncio.run(fetch()) or ""
        _check("the first telling goes out, with its link", "Gemini 4 Carbon" in first and ".example/stories" in first, first)
        _check("with nothing told yet, no list is sent", "Already told" not in prompts[0], prompts[0][:80])
        _check("the line is written from the article", "The article itself." in prompts[1], prompts[1][:120])
        _check("the search asks for articles, not index pages", asked.get("category") == "news", str(asked))

        renew("other")
        replies.append("NONE")
        _check("the model saying nothing new leaves no section", asyncio.run(fetch()) is None)
        _check("and it was told what the user has heard",
               "Already told them" in prompts[-1] and "- Gemini 4 Carbon" in prompts[-1], prompts[-1][:120])

        renew("third")
        replies += ["1", "- [Google's Gemini 4 Carbon]: Told anyway. Source: [1]"]
        _check("a repeat it writes anyway is dropped by code", asyncio.run(fetch()) is None)

        renew("fourth")
        replies += ["1, 2", "- [Gemini 4 Carbon]: Told anyway. Source: [1]\n- [Particle-1 mini]: A small model. Source: [2]"]
        mixed = asyncio.run(fetch()) or ""
        _check("the rest of that digest still goes", "Particle-1" in mixed and "Carbon" not in mixed, mixed)
        _check("and a story sent is remembered by name",
               "Particle-1 mini" in monitor.watchers.load_seen(monitor._NEWS_TOPICS))

        async def broken(*args, **kwargs):
            raise RuntimeError("model down")
        renew("fifth")
        monitor.llm.complete = broken
        failed = asyncio.run(fetch()) or ""
        _check("a failure says so, and does not pass for a quiet day", "could not be fetched" in failed, failed)
    finally:
        research._run_search, research._page_text, monitor.llm.complete, monitor._client = real


def test_exclusions_are_read_from_the_file() -> None:
    """The fetch path reads the file itself.

    The first version called prod_memory._read_config by a bare name that does not
    exist in monitor. py_compile cannot see a missing name inside a function and the
    unit tests called _parse_exclusions directly, so the digest would have lost its
    AI section at 13:00 with nothing but a log line. Found by running it.
    """
    from agents import monitor

    config.MEMORY_DIR = Path(tempfile.mkdtemp())
    _check("no config file means no exclusions, not a crash",
           monitor._digest_exclusions() == [])

    (config.MEMORY_DIR / "digest_config.md").write_text(CONFIG_TEXT, encoding="utf-8")
    terms = monitor._digest_exclusions()
    _check("terms are read off disk", "safety" in terms and "apple" in terms, str(terms))


def test_seen_store() -> None:
    from agents import monitor

    config.MEMORY_DIR = Path(tempfile.mkdtemp())
    _check("an absent store reads as empty", monitor._load_seen_news() == {})

    monitor._remember_news([RELEASE["url"], TOOLING["url"]], now=NOW)
    seen = monitor._load_seen_news()
    _check("what went out is remembered", set(seen) == {RELEASE["url"], TOOLING["url"]}, str(seen))

    # Two weeks on, the cycle has moved; an old story is allowed back rather than
    # being blocked forever by a file that only grows.
    old = NOW - timedelta(days=20)
    (config.MEMORY_DIR / "news_seen.json").write_text(
        json.dumps({SAFETY["url"]: old.isoformat(), RELEASE["url"]: NOW.isoformat()}),
        encoding="utf-8")
    monitor._remember_news([TOOLING["url"]], now=NOW)
    seen = monitor._load_seen_news()
    _check("entries older than the window are pruned", SAFETY["url"] not in seen, str(seen))
    _check("recent entries survive the prune", RELEASE["url"] in seen, str(seen))

    (config.MEMORY_DIR / "news_seen.json").write_text("{not json", encoding="utf-8")
    _check("an unreadable store reads as empty rather than raising",
           monitor._load_seen_news() == {})
    monitor._remember_news([RELEASE["url"]], now=NOW)
    _check("and is rewritten cleanly", RELEASE["url"] in monitor._load_seen_news())


if __name__ == "__main__":
    print("exclusions parsing")
    test_parse_exclusions()
    print("\nfiltering")
    test_filter()
    print("\na story is not told twice")
    test_a_story_is_not_told_twice()
    print("\nreading the file")
    test_exclusions_are_read_from_the_file()
    print("\nthe seen store")
    test_seen_store()

    if _failures:
        print(f"\n{len(_failures)} FAILED: {', '.join(_failures)}")
        sys.exit(1)
    print("\nall pass")
