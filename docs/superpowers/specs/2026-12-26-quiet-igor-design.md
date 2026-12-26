# Quiet IGOR: a good morning digest, and a catch-all that remembers

Agreed with the user 2026-12-26, after an audit of three months of messages: about 130 unprompted in the
last month against 27 from the user, most of them ignored.

**Why.** IGOR should work right on something before it is shown to anyone. It is in the user's pocket all
day, so the things worth getting right are the morning read and never losing what is handed to it.

**Goals**
1. The digest's AI news is what happened since yesterday: specific, interesting, linked. No generic
   articles, no doom.
2. A reminder comes on the day and at the time the user meant, and goes away when they say it is done.
3. Anything sent to be kept (an idea, a link, a photo, a file) is kept as itself, in a folder, and comes
   back when asked for.
4. IGOR speaks first only for the digest, a reminder, or a price or restock find.

**Off, not deleted:** job watch, gig watch, basic income draft (`routines.switch`), the daily check-in,
the weekday idea.

**Not a goal:** the overnight paper as it is. The user would want one they could rely on; that is a later
piece of work and this one does not touch it.

**What would make it a failure:** a reminder on the wrong day, a saved thing that cannot be found, or a
confirmation of something that did not happen.

## Approaches considered

- **A buying scout** was tested first: of nine stores and part sites tried from the server, none gave a readable
  page. Dropped.
- **Better prompts for the existing search** for news: it looks back a week and returns what the search
  engine ranks, so it cannot be "as it happens". Replaced by reading the sources' own feeds.
- **Saving through `memory_write`**: it stores text in notes with a size cap, and a photo as a description.
  Kept for facts about the user; things sent to be kept get their own store.

## How it is judged

Every reminder and save the user has asked for since September is replayed against the new code, with
awkward ones added: after midnight, am or pm missing, cancelled in passing. All pass before it ships. Then
two weeks of ordinary use; a miss is fixed and restarts the two weeks.

## Built, 2026-12-26

`ai_news.py`, `reminders.py` and `saved.py`; ARCHITECTURE describes them. One change from what was discussed: when am or
pm is missing, IGOR does not ask first. It sets the likelier one, says which, and "pm" on its own moves it, so
a reminder is never left unset because a question went unanswered.
