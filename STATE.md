# STATE.md - Where Things Stand Right Now

**Rewrite this file. Never append to it.** History belongs in git log and GAMEPLAN's Progress Log.
This file answers one question: what is true today? The long version up to 2026-11-15, with every fix's
story, is `git show 672cb41:STATE.md`.

Last updated: **2026-12-26**

---

## Running

- **Host:** address in `CLAUDE.local.md` (gitignored) - Oracle `VM.Standard.E2.1.Micro`, Always Free, 1 OCPU,
  956 MB RAM and a 2 GB swapfile, Ubuntu 22.04.5, Python 3.10.12, service user `igor`, root `/opt/igor`.
- **Service:** `igor`, up from 2026-11-27 to 12-26 without a restart or an ERROR line in the last week.
- **Code:** the server runs master as deployed through the gate; check with `git -C /opt/igor log -1`. Doc-only
  commits need no deploy, except ARCHITECTURE.md, which SelfDescribe reads at runtime.

## Direction, agreed 2026-12-26

**Quiet IGOR** (`docs/superpowers/specs/2026-12-26-quiet-igor-design.md`). An audit of the messages since
September found about 130 unprompted posts in the last month against 27 from the user, mostly ignored. The user
wants it working right on something, enough to show as a portfolio piece: a good morning digest, reminders that can be
trusted, and a catch-all for ideas, links, photos and files, sorted into folders. IGOR speaks first only for the
digest or a reminder. Free model, no new cost.

- **On:** the 10:00 digest (with news about IGOR's own models when there is any, `model_news.py`, since 12-26), the hourly host watch,
  and overnight the search for a better free model (`model_trials.py`).
- **Off, by lines in the server's config files, not deleted:** price and stock watches (12-26, at the user's word), job watch, gig watch, basic income draft
  (`schedule_config.md`), the check-in (`presence_config.md`), the weekday idea series (removed from
  `scheduled.json`). Each file has a `.bak-20261226` beside it.

## Next action

1. **Two weeks of ordinary use, from 2026-12-26.** A reminder on the wrong day, a saved thing that cannot be found, or a
   confirmation of something that did not happen is fixed, and restarts the two weeks. Read `context.db` and the
   journal ("answered in code") on the server rather than asking the user for screenshots. Then record the demo.
2. **Read the first real digests** with the new AI news (`ai_news.py`, live from 12-27). It was rehearsed four times;
   on the last, five same-day stories, but not the most discussed one of that day.
3. **Watch the model search finish.** The income paper was replaced on 2026-12-26: goal g3 is in the archive, its last
   paper in `memory/work/g3/`. Each model in use gets 10 test jobs a night, so all three have full scores about six
   nights in (2027-01-01). Read the answers marked wrong in `memory/model_trials.json`, "said", for a job marked unfairly.
   The user decides on any switch. Do not suggest Cerebras or any service that needs a card.

## Known open

- **Daily tokens:** 120b is 200000 a day, shared by Direct and React; see CLAUDE.md. Live tests spend it.
- **Oracle Always Free** can terminate the host again.
- **A wrong claim in the news** is only as good as the page it was written from; numbers are copied by a model.
- **`user.md` is at its 1500 character cap**, so new facts about the user are refused until something is trimmed.
- **Photos sent before 2026-12-26** exist only as descriptions; the originals were never kept.
- **Requests:** 100 a day per model on Groq, found 2026-12-26; see CLAUDE.md.
- Moving the main model to Claude was looked at in November and put on hold by the user.
- React has never been measured at different `reasoning_effort`.
- ARCHITECTURE.md is at its ceiling (37000 characters, 5000 in the summary): trim before adding.

## Tests

Every `tests/test_*.py` but `test_models_live.py` and `test_router_verdicts.py` is offline; 89 files, all passing
2026-12-26. They can run side by side (`xargs -P 6`), and the gate runs them again. `test_no_pii_committed.py` guards the
public repo. Run `test_models_live.py` after changing `config.MODELS`, and `eval_self_describe.py` after changing
the router prompt, SelfDescribe or ARCHITECTURE's summary; both spend tokens.

## Backups and monitoring

- **PC, daily 3am** (`scripts/backup_memory.ps1`, task "IGOR memory backup"): all of `memory/` and `.env` to
  `C:\Dev\IGOR_backup\`, last 30 kept, saved photos and files included. Alerts by webhook; one all-clear on Sundays.
- **Server, hourly** (`memory-push.sh`): the `*.md` notes, without `private/` and `resume.md`, to the private notes
  repo. This carries the saved folders' pages but not the photos and files themselves.
- **Heartbeat** and **deploy gate** alert through the same webhook. Copies of the root-owned scripts are in
  `C:\Dev\IGOR_backup\deploy-machinery\`.

## Lessons worth keeping

**Measure the library's defaults before designing on them.** The first scheduled
messages design used one APScheduler date job per message and "sent overdue ones at
startup". A two-minute probe on the server showed APScheduler 3.11.3 drops any date
job more than one second late, silently. Neither the user guide nor the API page
states that default. The design would have lost every message due during a deploy,
and every test would have passed, because the tests never restart the process.

**Every real bug was found by running the system, never by reading it.** The
watchdog's `2>&1` failure on the one path it existed for. A router reading opinion
questions as CONFIG. Reasoning budgets under the empty-content floor. A missing
stdlib import that would have crashed a deploy. A documented safety stack that had
never once executed. Checking a file's contents is not checking that anything
runs it.

**Fix the class, not the instance.** Patching the exact phrasing that failed
produced the same bug twice in one evening, and six stacked "do not claim what you
cannot verify" rules eventually told Direct not to read its own conversation.

**Prefer a control in code to an instruction in a prompt.** The model ignored
written guidance repeatedly - it kept writing its training-era year into search
queries with the real date in its prompt. Every durable fix moved a rule out of the
prompt and into code. Scheduled messages follow it: the model never does timezone
or duration arithmetic, the code does.

**Verify a source's date and measurement conditions before citing it.** Two specs
were written on overstated evidence: a fifteen-month-old paper quoted as current,
and a 73% result that was the best of two tasks where the other was 14.5%. Both
caught by the user, not by me. See the memory note of the same name.

**A test that confirms the fix is not a test.** Diagnosing the digest bug, the first
attempt hand-wrote a snippet containing the word "bacteriophage" and unsurprisingly
passed. Only the real API response exposed the real cause. The same applies to
tests written after the code: the scheduled messages tests were mutation-checked -
the code broken on purpose three ways - before being trusted.

**One sample is not a measurement, and a provider's documented default is not a
measurement either.** An early pass ran one call per setting and wrote a confident,
wrong story into three files before the second sample. Sample before writing it down
as fact. The UBI decline on 2026-09-12 was not called a regression until an
interleaved 3-vs-3 A/B showed it was not one.

**A fabrication that reaches persisted context becomes a permanent input.** On
2026-08-13 IGOR invented a `scheduler.yaml`, a `run_agent()` helper and a content
filter, and the next day repeated it with zero tool calls because its own invention
was in the conversation window. Only deleting the rows from `context.db` fixed it.
**Wrong output that gets stored is an undetected input to every later turn.**
Anything that learns from IGOR's own history needs a way to retract, not just to
append.

**Fix the model of the problem before fixing the problem.** Six attempts went into
the `scheduler.yaml` fabrication, all assuming a knowledge gap. The cause was in
published work the whole time: hallucination is a scoring artifact (arXiv
2509.04664). Four searches would have found that before the first line of code.

**Then the correction over-shot, and only a scored set caught it.** With abstention
rewarded, SelfDescribe started refusing. `tests/eval_self_describe.py` scores
fabrication, stonewalling and missed handoff separately. **An agent whose failure is
plausible-sounding text cannot be checked by reading one of its answers.**

**A model can break a working feature with no commit on our side.** The digest lost
every link on 2026-08-10 with prompt, code and input unchanged. Anything a model is
asked to reproduce *verbatim* - a URL, an ID, a path, a number - should be carried in
code and keyed by the smallest token the model can supply. Ask it to choose, never to
transcribe.

**A gate that blocks good work gets switched off.** S.1's syntax gate once reported
a syntax error that did not exist. A check must only fail for the reason it claims.

**The alert is part of the safety system, not decoration.** S.1's first rollback
alert was silently dropped by a BOM and trailing CR in the webhook file. Any alert
path needs a way to be fired on demand - `--test-alert` here, `-TestAlert` there.

**A rule written as prose gets re-derived wrong at every new call site.** `llm.py`
is Groq's `finish_reason` rule as code that cannot be skipped. Same finding as "fix
the class" and "prefer a control in code"; all three are one thing.
