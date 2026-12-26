# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in this repository.

This file holds **how to behave**. It deliberately contains no architecture
facts, because facts drift and this file should not have to change when the code
does.

## Start Here - read these first, in this order

1. **`ARCHITECTURE.md`** - what the system actually is today. Verified against
   source. If it disagrees with the code, the code wins and the file is wrong:
   fix it in the same commit.
2. **`STATE.md`** - where things stand right now. Host, service status, repo
   positions, next action, known-broken list. **Rewrite it, never append.**
3. **`GAMEPLAN.md`** - the active work queue. If the user asks "what's next" or
   you are continuing restoration work, execute the next unchecked step there,
   literally.
4. **`IGOR_SPEC.md`** - the authoritative vision. Parts of it have never been
   built. Never deviate from it without flagging.

**Update `STATE.md` at the end of any session that changes the running system.**
A state file that goes stale is worse than no state file.

The runtime is the server. There is no local run.

## Groq Platform Rules (hard-won; violating these cost days)
- **There is a TOKENS-PER-DAY cap as well as a per-minute one, and it is the one
  that bites.** TPD appears ONLY in the 429 message - the `x-ratelimit-*` headers
  report per-minute state and look perfectly healthy while the daily budget is gone.
  A single agent sending a 27KB document per call once spent 93204 tokens in one
  afternoon and locked out Direct, ConfigEdit and the evaluator, which shared a model.
  **Measured 2026-10-16 from a 429 body: `openai/gpt-oss-120b` is 200000 TPD.** That
  one bucket serves Direct AND React. A React request asks for ~3500 tokens, so the
  whole day is roughly 55 React calls. One afternoon of live tests through the real
  orchestrator spent it and locked IGOR out of chat for ~25 minutes. **Live tests
  spend the user's daily budget: keep them to the cases that need the real model,
  and do not repeat a passing one.** The other models' TPD (20b, qwen) is still
  unmeasured - do not assume 200000 carries over. Before designing anything that
  sends a large fixed prompt on every call, divide the cap by that prompt size and
  ask whether the answer is a usable number of requests per day.
- **The daily cap is a bucket that refills, not a 24-hour sum.** Measured 2026-11-01 from a real
  429 body: "Limit 200000, Used 195831, Requested 4937. Please try again in 5m31.776s" is 768
  over, and 768 at 200000/86400 tokens a second is exactly that wait. The per-minute limit fits
  8000/60 the same way. So about 8300 of 120b come back each hour, whatever was spent when.
  `usage.headroom` models this; the 24-hour sum is only a record of who spent it.
- **Requests are capped too: 100 a day per model**, from the `x-ratelimit-limit-requests` header, read 2026-12-26 on
  120b, 20b and qwen. It refills one every 14m24s. A React task is several requests. The busiest day that month
  used 18 of 120b, but any design that makes many small calls hits this before the token cap. Groq's own
  rate-limits page also lists 200K tokens a day for all three; only 120b's has been confirmed from a 429.
- **The PC's `.env` holds a working Groq key**, so a local test that reaches the real client spends the user's
  budget. It happened 2026-12-26. Run new tests with `GROQ_API_KEY=none` the first time.
- **Prompt caching does nothing on this account.** Groq's docs offer it for gpt-oss and
  say cached tokens do not count against limits. Measured 2026-10-30 on both models:
  `prompt_tokens_details` is null on identical calls seconds apart and the count does not
  fall. Do not reorder prompts for it without measuring again.
- **Rate limits are PER MODEL and independent buckets.** Different models = separate
  buckets (that is why roles are assigned different models). Same model for two roles
  = SHARED bucket. Re-measured 2026-08-18 after the Llama removal: every
  general-purpose model Groq now serves is **8000 TPM** - gpt-oss-120b, gpt-oss-20b
  and qwen3.8-27b alike. The 6000 and 12000 buckets are gone with the models that had
  them. This currently makes "8000 everywhere" true, which it was not before; check
  the headers rather than trusting that it stayed true.
- **max_tokens counts against TPM at request time** (prompt + max_tokens = "requested").
  Never configure a call where prompt + max_tokens can exceed the model's limit.
  File mode: 3072. Chat: 2048. Small synthesis calls: >= 1024, never less.
- **Every general-purpose model Groq still offers is a reasoning model, so max_tokens
  covers hidden reasoning plus output.** Caps under ~1024 silently produce EMPTY or
  clipped content with a 200 OK. Treat "empty content, no error" as a reasoning-budget
  symptom first. There is no longer a non-reasoning model to fall back on, so any call
  site with a small budget needs `reasoning_effort` set: gpt-oss takes low/medium/high
  and rejects `none` with a 400, qwen takes `none`. `llm.model_params` attaches these
  per model - add new models there, not at the call site.
- **qwen writes its chain of thought into `message.content`** unless
  `reasoning_format` is set, so the think text lands in Discord, memory files and any
  parser downstream. gpt-oss keeps reasoning in a separate field and cannot leak.
  `reasoning_format` is a Groq extension with no parameter on the openai client: pass
  it as a keyword and you get a TypeError before the request is made, so it has to go
  in `extra_body`. `llm.model_params` does this.
- **finish_reason "length"** means the budget ran out (often all reasoning). react.py
  handles it (return partial or retry once with doubled budget). Follow that pattern
  in new call sites.
- **Models garble tool-call syntax under load** -> Groq returns 400
  `tool_use_failed`. react.py retries 3x and feeds the rejection reason back into
  the conversation. First seen on the Llama models, which are gone; the machinery
  stays because the failure is a property of constrained decoding under load, not of
  one vendor. Do not remove it.
- 429 storms with 20-50s backoffs are the free tier working as designed, not a bug.
  The openai client is constructed with max_retries=5 everywhere - keep it.

## Deployment Workflow (Claude Code runs all of this directly via the Bash tool)
Local repo: `c:\Dev\IGOR`. Server: `/opt/igor`, service `igor`, user `igor`.
The host address, SSH key path and the exact deploy command are in `CLAUDE.local.md`,
which is gitignored because this repo is public. Never write them into a tracked file.

@CLAUDE.local.md

1. Edit locally, then `python -m py_compile <changed files>` - never skip. Then run
   the offline suite: every `tests/test_*.py` except `test_models_live.py` and
   `test_router_verdicts.py`, which call the real models and spend the daily budget.
2. **If the change alters what ARCHITECTURE.md describes, update it in the same
   commit.** Not afterwards. This file went 24 commits stale once while R2 and R3
   rewrote most of what it documented, and IGOR reads it to answer questions about
   itself - so it told the user it used keyword routing days after the model router
   shipped. A stale ARCHITECTURE.md is worse than none, because IGOR quotes it.
3. Commit and push (heredoc for multi-line messages).
4. Deploy through the gate. **Do not `git pull && systemctl restart` by hand** - that
   path has no health check and nothing that reverts a bad change:
```
ssh -i <key from CLAUDE.local.md> -o BatchMode=yes <host from CLAUDE.local.md> "sudo /usr/local/lib/igor-deploy/deploy.sh"
```
5. Expected last line: `=== deploy OK: <sha> healthy ===`, exit 0. The script pulls,
   syntax-checks, imports every module, runs the offline test suite (about 5 minutes),
   restarts, and waits up to 90s for the
   Discord gateway to connect. On failure it resets to the previous commit,
   restarts, and alerts the webhook. Full log: `/var/log/igor-deploy.log`.
   - A gate failure before the restart means **IGOR never went down** and the repo
     is already back on the previous commit. Fix and push again.
   - A rollback means the bad commit is still on `origin/master`. Revert it there
     or the next deploy pulls it straight back.
   - `--dry-run` runs both gates and stops before restarting. `--test-alert` checks
     the webhook path without touching IGOR.
6. Ask the user for a Discord test after changes to routing, react.py, or the bot.
   The gate proves IGOR connected, not that it answers well. To check a model's
   behaviour yourself, run `scripts/e2e_isolated.py` on the server as igor: it uses a
   throwaway copy of the code and memory. Never point a live run at the real tree.
   Each run spends the user's daily 120b budget - one or two, not four.
   **A change to the overnight paper (`agents/overnight.py`, `proof.py`) is rehearsed
   before it is called done:** `scripts/rehearse_paper.py` on the server as igor reruns
   the last real revision with the new code on a throwaway copy (about 6000 of 120b),
   and you read the paper it prints. Do not tell the user a fix "will be seen tonight".
   For days every night was the first real test and found the next fault; one
   rehearsal on 2026-11-06 found three in an hour. The same goes for the other posts IGOR
   sends unprompted: `scripts/rehearse_posts.py checkin` or `series <id>` writes today's
   check-in or a scheduled series' next run the same way, and reading the posts already
   sent (`[sent proactively]` rows in `context.db`) costs nothing and comes first.
7. The script is root-owned at `/usr/local/lib/igor-deploy/`, deliberately outside
   `/opt/igor` so `write_file` cannot reach it. Beside it, `prestart.sh` runs before
   every start of the service and restores the tree the last deploy approved, so a
   hand `git pull` - even of docs - is set aside at the next restart. Every change
   goes through the gate. Edit it from the copy in
   `C:\Dev\IGOR_backup\deploy-machinery\` and scp it up. **Never move it into the
   repo** - S.1's whole premise is that IGOR cannot reach what judges IGOR.

Server memory files are edited with `sudo -u igor` (tee/sed), never as root, never via git.
IGOR sometimes commits on the server itself; if pull reports divergence, prefer
`sudo -u igor git -C /opt/igor reset --hard origin/master` AFTER confirming the remote
contains everything needed. When giving the user commands to run themselves, always say
which terminal (local PowerShell vs SSH); PowerShell has no `&&`.

## Debugging Playbook (check in this order)
1. **Wrong/weird behavior despite prompt fixes** -> check for a prompt override file
   on the server: `ls /opt/igor/memory/prompt_*.md`. Each agent prefers
   `prompt_<agent>.md` over its `_DEFAULT_SYSTEM_PROMPT`, so a file nobody remembers
   writing silently wins over every edit made in the repo.
   **`skills_react.md` is gone** - it injected unreviewed captures into every React
   prompt with nothing maintaining it, and one stale formatting entry steered answers
   toward tables for weeks while prompt edits failed to override it. That is the
   lesson to keep: an auto-injected file outranks the prompt you are editing. Do not
   go looking for the file itself.
2. **Slow or "frozen"** -> it is almost always 429 TPM backoff. Check journalctl for
   429 lines; check true limits with the x-ratelimit-* headers via a curl to
   /openai/v1/chat/completions.
3. **Empty sections / clipped output, no errors** -> reasoning budget. Raise max_tokens.
4. **`Something went wrong (X)` in Discord** -> journalctl has the full traceback.
5. **Model behaves like config was ignored** -> confirm the running process is on the
   commit you think (`sudo -u igor git -C /opt/igor log -1 --oneline`) and was restarted
   after the change. Config/env is read at startup only (memory prompt files: per call).
6. **IGOR silent for a long stretch** -> check the host exists before debugging code.
   The whole instance was terminated once. `scripts/backup_memory.ps1` alerts on this.
7. **A scheduled job silently does nothing** -> APScheduler failures surface only in
   ERROR lines in journalctl. The httpx request logs will not show a failed job, so
   an absence of request logs is the symptom, not the evidence.
8. **`NameError` on a stdlib module** (asyncio, re, json) in an agent -> it is not
   transitively available from other imports. Import it explicitly at the top.
   `py_compile` will NOT catch this: it checks syntax, not names, so the commit
   passes and the module fails when something first routes to it. The startup check
   in main.py imports every agent module for exactly this reason.

## Style Rules (All Agents)
Every `_DEFAULT_SYSTEM_PROMPT` must include:
```
Style:
- No emojis
- No em dashes - use plain hyphens
- No exclamation points
- No casual filler phrases ("Sure!", "Of course!", "Happy to help!")
```
These rules also apply to all content written to memory files, config files, and
IGOR source. The Discord layer additionally sanitizes typographic punctuation to
ASCII on the way out (`_PUNCT_MAP` in discord_bot.py) - extend the map when a new
character class appears as mojibake in the user's viewer.

## Implementation Discipline
Before building anything:
1. Read the relevant existing code - understand what's already there
2. Write out the plan: what changes, what files, what order
3. Identify failure modes: runtime, server, money, data - and for every model call:
   what happens at 429, at empty content, at garbled tool JSON
4. Only then write code

Do not ship until edge cases are handled. Moving fast and patching later has cost
the user money and lost work. If something is discussed and agreed on, it gets
built - not noted and forgotten.

**Prompt rules accumulate and interact. Read the whole prompt after editing it.**
Direct collected six overlapping "do not claim what you cannot verify" rules across
three separate bluffing incidents. Each was correct alone. Together they told it not
to engage with its own conversation, so it asked the user to paste back a digest
that was sitting in its context. Nobody had read the prompt as a whole since the
first patch. After changing a prompt, re-read it start to finish and ask what it now
says in aggregate, not whether the new line is right.

**Test the failure path, not just the happy path.** Two bugs in the backup and
alerting script were invisible on read and only appeared when the failure case was
deliberately triggered - including one that killed the script before it could alert,
on the exact scenario it existed for.

## Code Conventions
- No comments unless the WHY is non-obvious
- No premature abstractions - three similar lines is fine
- Validate only at system boundaries
- Private functions use `_underscore` prefix
- Lazy imports inside functions for cross-agent calls (avoids circular imports)

## Do Not Assume
- Do not assume code has been deployed - verify the server commit
- Do not assume a previous command succeeded - check output
- Do not assume the model saw your prompt change - skills and prompt overrides win
- Do not assume a documented fact is current - ARCHITECTURE.md and STATE.md are
  maintained by hand and can lag the code
- Ask before proceeding when state is uncertain
