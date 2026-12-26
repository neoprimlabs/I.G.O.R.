"""Reminders set, corrected and cancelled in code (reminders.py).

Run: python tests/test_reminders.py   (repo root, no API calls)

The shapes are every kind the user asked for from September to December 2026, with the hours they asked at,
and the awkward ones around them. What went wrong live is named at each.
"""

import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config

config.MEMORY_DIR = Path(tempfile.mkdtemp())

import clock
import reminders
from agents import scheduled

_failures: list[str] = []


def _check(name: str, condition: bool, detail: str = "") -> None:
    print(f"  {'pass' if condition else 'FAIL'}  {name}" + ("" if condition else f"  {detail}"))
    if not condition:
        _failures.append(name)


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=clock.USER_TZ)


def _fresh() -> None:
    config.MEMORY_DIR = Path(tempfile.mkdtemp())


def _due() -> list[tuple[str, str]]:
    return [(datetime.fromisoformat(e["due"]).astimezone(clock.USER_TZ).strftime("%Y-%m-%d %H:%M"), e.get("reminder", ""))
            for e in scheduled._load()]


NIGHT = _at("2026-11-24 00:16")      # a Tuesday, sixteen minutes old
DAY = _at("2026-11-24 14:00")


def test_the_day_that_was_meant() -> None:
    for text, now, due, what in (
        # Live: set for the 25th.
        ("remind me at 10:30pm tomorrow to buy paint", NIGHT, "2026-11-24 22:30", "buy paint"),
        ("remind me tomorrow at 9am to call the bank", DAY, "2026-11-25 09:00", "call the bank"),
        ("remind me tomorrow at 9am to call the bank", _at("2026-11-24 04:59"), "2026-11-24 09:00", "call the bank"),
        ("remind me tomorrow at 9am to call the bank", _at("2026-11-24 05:00"), "2026-11-25 09:00", "call the bank"),
        # Live: 100am was read as 10:00.
        ("can you remind me around 100am to look up", _at("2026-11-24 18:12"), "2026-11-25 01:00", "look up"),
        ("Remind me tonight to take the bins out", DAY, "2026-11-24 19:00", "take the bins out"),
        ("remind me in 20 minutes to check the oven", DAY, "2026-11-24 14:20", "check the oven"),
        ("remind me in half an hour to stretch", DAY, "2026-11-24 14:30", "stretch"),
        ("remind me in 2 days to water the plant", DAY, "2026-11-26 14:00", "water the plant"),
        ("remind me Friday at 5pm about the parcel", DAY, "2026-11-27 17:00", "the parcel"),
        ("remind me on tuesday at 5pm to ring", DAY, "2026-12-01 17:00", "ring"),
        ("remind me to renew the pass on December 5th", DAY, "2026-12-05 10:00", "renew the pass"),
        ("please remind me at noon to eat", DAY, "2026-11-25 12:00", "eat"),
        ("remind me at 9pm to lock up", DAY, "2026-11-24 21:00", "lock up"),
        ("remind me tomorrow morning to stretch", DAY, "2026-11-25 09:00", "stretch"),
        ("remind me at 8 in the evening to stretch", DAY, "2026-11-24 20:00", "stretch"),
        ("remind me to meet Sam at the cafe at 5pm", DAY, "2026-11-24 17:00", "meet Sam at the cafe"),
        ("remind me tomorrow to ask about the 10:30 meeting", DAY, "2026-11-25 10:00", "ask about the 10:30 meeting"),
        # Each of these was set wrong, and said so plausibly, by the first version of this code.
        ("remind me in an hour and a half to flip it", DAY, "2026-11-24 15:30", "flip it"),
        ("remind me in 1.5 hours to flip it", DAY, "2026-11-24 15:30", "flip it"),
        ("remind me in 2 and a half hours to flip it", DAY, "2026-11-24 16:30", "flip it"),
        ("remind me in 1 hour 20 minutes to flip it", DAY, "2026-11-24 15:20", "flip it"),
        ("remind me on the 5th to pay rent", DAY, "2026-12-05 10:00", "pay rent"),
        ("remind me on the 31st at 9am to pay rent", _at("2027-02-02 14:00"), "2027-03-31 09:00", "pay rent"),
        ("set reminder for tomorrow 8am: gym", DAY, "2026-11-25 08:00", "gym"),
        ("reminder: call the vet tomorrow at 9", DAY, "2026-11-25 09:00", "call the vet"),
        ("ping me at 5pm about the oven", DAY, "2026-11-24 17:00", "the oven"),
        ("Remember to call the vet tomorrow at noon", DAY, "2026-11-25 12:00", "call the vet"),
        ("don't let me forget to call the vet at 4pm", DAY, "2026-11-24 16:00", "call the vet"),
    ):
        _fresh()
        reply = reminders.answer(text, now) or "(not handled)"
        _check(f"{now:%H:%M} {text}", _due() == [(due, what)], f"{_due()} {reply}")
        stored = _at(due)
        _check("   and the reply says that day and time", f"{stored:%A}, {stored:%B} {stored.day} at " in reply
               and f"{stored.hour % 12 or 12}:{stored.minute:02d} {'AM' if stored.hour < 12 else 'PM'}" in reply, reply)


def test_what_was_not_said() -> None:
    _fresh()
    # Live, 1:23am with no time: set for 9am a day late, and missed.
    reply = reminders.answer("I want you to remind me to write to the landlord", _at("2026-11-12 01:23"))
    _check("no time given: the coming morning", _due() == [("2026-11-12 10:00", "write to the landlord")], str(_due()))
    _check("and it says it picked the time", "gave no time" in (reply or ""), str(reply))
    reply = reminders.answer("make it 2pm", _at("2026-11-12 01:24"))
    _check("a time said next moves it", _due()[0][0] == "2026-11-12 14:00", f"{_due()} {reply}")

    _fresh()
    # Live: "at 10:30 tomorrow", then "Pm", then "I said pm".
    reply = reminders.answer("remind me at 10:30 tomorrow to grab paint", NIGHT)
    _check("am or pm not said: a guess, and it says so", _due()[0][0] == "2026-11-24 10:30" and "Say pm" in reply, reply)
    reply = reminders.answer("Pm", _at("2026-11-24 00:18"))
    _check("Pm moves it", _due()[0][0] == "2026-11-24 22:30" and "10:30 PM" in reply, f"{_due()} {reply}")
    reply = reminders.answer("I said pm", _at("2026-11-24 00:19"))
    _check("said again, it stays and says so", _due()[0][0] == "2026-11-24 22:30" and "It is set for" in reply, reply)
    _check("still one reminder", len(_due()) == 1)

    _fresh()
    reply = reminders.answer("remind me at 3 to call", DAY)
    _check("a bare hour is the next one", _due()[0][0] == "2026-11-24 15:00", f"{_due()} {reply}")
    _fresh()
    reply = reminders.answer("remind me today at 9am to call", DAY)
    _check("a time gone by sets nothing and says so", _due() == [] and "already passed" in reply, reply)


def test_corrections_only_when_they_are() -> None:
    _fresh()
    reminders.answer("remind me tomorrow at 9am to call the bank", DAY)
    for text, due in (("actually make it 11:30", "2026-11-25 11:30"), ("no, friday", "2026-11-27 11:30"),
                      ("change that to 8pm", "2026-11-27 20:00")):
        reply = reminders.answer(text, DAY)
        _check(text, _due()[0][0] == due, f"{_due()} {reply}")
    for text in ("how are you", "I work at 5pm", "pm me the link", "what about 3 dollars", "It is 5pm somewhere else in the world"):
        before = _due()
        _check(f"left alone: {text}", reminders.answer(text, DAY) is None and _due() == before, str(_due()))
    _check("friday, after something else was asked, is its answer", reminders.answer("friday", DAY, "Which day is the show?") is None)
    _check("an hour later pm is just a word", reminders.answer("pm", _at("2026-11-24 15:30")) is None)


def test_done_means_gone() -> None:
    def waiting():
        _fresh()
        reminders.answer("remind me tomorrow at 9am to grab paint from the hardware shop", DAY)
    for text in ("That reminder was last week, it's been taken care of",          # live: cancelled nothing
                 "IGOR, for the last time, I don't need the paint reminder",
                 "cancel that reminder", "cancel the paint reminder", "I already got the paint", "got the paint already", "actually cancel the paint one", "paint is taken care of"):
        waiting()
        reply = reminders.answer(text, DAY) or "(not handled)"
        _check(text, _due() == [] and "will not come" in reply, f"{_due()} {reply}")
    reply = reminders.answer("I don't need the paint reminder", DAY)
    _check("with none waiting it says that, not that it cancelled one", "no reminder waiting" in (reply or ""), str(reply))

    for text in ("cancel that", "never mind", "delete it"):
        waiting()
        reply = reminders.answer(text, DAY) or "(not handled)"
        _check(f"{text}, straight after", _due() == [] and "will not come" in reply, reply)
    waiting()
    _check("never mind, about something else", reminders.answer("never mind", DAY, "The show is at nine.") is None and len(_due()) == 1)
    _check("unless something was saved since", reminders.answer("delete that", DAY, newer=_at("2026-11-24 14:01")) is None and len(_due()) == 1)

    waiting()
    reminders.answer("remind me friday at noon to post the letter", DAY)
    reply = reminders.answer("cancel the reminder", DAY)
    _check("two waiting: it asks which", len(_due()) == 2 and "Which one" in reply and "letter" in reply, reply)
    reminders.answer("cancel the letter reminder", DAY)
    _check("named, only that one goes", [w for _, w in _due()] == ["grab paint from the hardware shop"], str(_due()))
    for text in ("I already did my shift", "cancel my subscription to the gym", "do I still need the paint reminder?",
                 "it's done", "I want them to cancel the paint order and use another shop", "I don't need sources in the reply"):
        _check(f"left alone: {text}", reminders.answer(text, DAY) is None and len(_due()) == 1, str(_due()))
    reminders.answer("remind me saturday to paint the fence", DAY)
    reminders.answer("cancel all my reminders", DAY)
    _check("all means all", _due() == [])

    _fresh()
    scheduled.add(brief="A thought for the day", at="2026-11-25 10:00", repeat="daily", now=DAY)
    reply = reminders.answer("I don't need that reminder", DAY)
    _check("a repeating post is not cancelled by a passing word", len(scheduled._load()) == 1, str(reply))


def test_what_it_leaves_to_the_agent() -> None:
    for text in ("remind me every day at 9am to stretch", "remind me when the dock is back in stock",
                 "remind me tomorrow at 9am and again at 5pm to call", "remind me later", "remind me next week to call",
                 "what did you remind me about", "message me at 1am with something thought provoking",
                 "remind me what we said about rings", "remember to be kind", "tell me about the weather tomorrow",
                 "tell me that story", "remind me monday to call the bank before noon", "remind me after work to stop at the shop",
                 "remind me between 5pm and 6pm to call", "remind me in 3 weeks to call", "remind me on the 2nd tuesday to call",
                 "could you message me around 100am with some thought provoking material?"):
        _fresh()
        _check(text, reminders.answer(text, DAY) is None and _due() == [], str(_due()))
    _check("which is told what tomorrow means after midnight", "Tuesday 2026-11-24" in clock.week_line(NIGHT))
    _check("and nothing by day", "midnight" not in clock.week_line(DAY))


def test_listing_sending_and_a_broken_store() -> None:
    import asyncio
    _fresh()
    for text in ("did it", "Done.", "I already got it", "taken care of"):
        reply = reminders.answer(text, DAY, "[sent proactively]\nReminder: feed the cat")
        _check(f"{text}, to one just sent", reply == "Good. That one is finished: feed the cat", str(reply))
        _check("   and to anything else it is talk", reminders.answer(text, DAY, "Is the shelf up?") is None)
    for text in ("any reminders today?", "what reminders do I have?", "Whats scheduled?", "what's coming up this week?"):
        _check(text, reminders.answer(text, DAY) == "No reminders are waiting.")
    reminders.answer("remind me at 9pm to lock up", DAY)
    reply = reminders.answer("show my reminders", DAY)
    _check("listed", "9:00 PM: lock up" in (reply or ""), str(reply))
    sent = []

    async def send(text):
        sent.append(text)
        return True

    async def no_model(*args, **kwargs):
        raise AssertionError("a reminder needs no model")
    asyncio.run(scheduled.deliver_due(send, now=_at("2026-11-24 20:59"), compose=no_model))
    _check("not early", sent == [])

    async def down(text):
        return False
    for _ in range(15):
        asyncio.run(scheduled.deliver_due(down, now=_at("2026-11-24 21:00"), compose=no_model))
    _check("Discord out for fifteen minutes does not lose it", not scheduled._load()[0].get("failed"))
    asyncio.run(scheduled.deliver_due(send, now=_at("2026-11-24 21:00"), compose=no_model))
    _check("on time, in the user's words, once", sent == ["Reminder: lock up"] and _due() == [], str(sent))
    reply = reminders.answer("remind me again in an hour", _at("2026-11-24 21:05"))
    _check("again brings the last one back", _due() == [("2026-11-24 22:05", "lock up")], f"{_due()} {reply}")

    for text, due in (("snooze", "2026-11-24 21:35"), ("snooze an hour", "2026-11-24 22:05"), ("snooze it for 10 minutes", "2026-11-24 21:15"),
                      ("snooze until 11pm", "2026-11-24 23:00"), ("snooze until tomorrow", "2026-11-25 10:00"),
                      ("remind me again tomorrow at 9am", "2026-11-25 09:00")):
        _fresh()
        reply = reminders.answer(text, _at("2026-11-24 21:05"), "[sent proactively]\nReminder: feed the cat")
        _check(f"{text}, to one just sent", _due() == [(due, "feed the cat")], f"{_due()} {reply}")

    (config.MEMORY_DIR / "scheduled.json").write_text("{broken", encoding="utf-8")
    reply = reminders.answer("remind me at 11pm to lock up", _at("2026-11-24 21:06"))
    _check("an unreadable store is said, not hidden", "nothing was changed" in (reply or ""), str(reply))
    _check("and left as it was", (config.MEMORY_DIR / "scheduled.json").read_text(encoding="utf-8") == "{broken")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            print(name)
            test()
    if _failures:
        print(f"\n{len(_failures)} FAILED")
        sys.exit(1)
    print("\nall pass")
