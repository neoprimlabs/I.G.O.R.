# Model Finder Implementation Plan

**Goal:** IGOR tests new chat models on its Groq account overnight and says when one clearly beats the current one.

**Architecture:** One new module, `model_trials.py`, holds the jobs, the marking, the state and the verdict. The
overnight tick calls it before the goals; the digest's model section and Monitor's status read it.

**Spec:** `docs/superpowers/specs/2026-12-26-model-finder-design.md`. Executed in the same session, by the user's standing
preference to decide and build once a design is agreed.

## Global constraints

- 20 jobs, 3 goes, a winner makes at most half the mistakes, and 6 fewer. 10 requests a tick; a night: 10 for a model in `config.MODELS`, 35 for others.
- No call through `llm.create` (it falls back to another model). Spend still goes in the ledger, as "Model test".
- Default prompts only, never `preferences.md`, `user.md` or skills.

## Review focus

- A 429 part-way: goes already marked are kept, the rest wait for another night, the overnight run is not stopped.
- A new model that rejects our request settings: set aside with the reason, not scored zero.
- Reasoning written into the answer (`<think>`): cut before marking.
- A changed job list: old marks for changed jobs are dropped, so scores compare like with like.
- Groq's model list failing: nothing is tested, nothing is reported lost.

## Tasks

- [ ] **1. `model_trials.py` and `tests/test_model_trials.py`**
  - `candidates(models) -> list[str]`: chat models with at least 32000 context; no guard, speech or voice models.
  - `next_due(offered, now) -> Optional[str]`: the current model and candidates, least recently tested first.
  - `async session(model, client, now, pace) -> tuple[str, int]`: up to 10 goes; (summary, tokens).
  - `news() -> tuple[str, Callable]`: the winner's line once, and what marks it told. `status() -> str`.
- [ ] **2. Wire in:** `overnight.tick` before the briefs, digest model section, Monitor status, startup import check,
  `scripts/rehearse_posts.py trial <model>`; "New on Groq" says it will be tested.
- [ ] **3. Take Cerebras out:** config, `llm.py`, `sanitize.py`, ARCHITECTURE. The provider mechanism stays, tested on
  an invented provider.
- [ ] **4. Docs:** ARCHITECTURE (within its ceiling), STATE, the requests-per-day limit in CLAUDE.md.
- [ ] **5. Deploy, rehearse** on the server and read every answer marked wrong, so a bad marker is not
  mistaken for a bad model. Then retire g3.
