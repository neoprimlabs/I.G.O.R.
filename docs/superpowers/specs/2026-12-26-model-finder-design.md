# IGOR looks for its own next model

Agreed with the user 2026-12-26. It replaces the overnight income paper.

**Why.** The user judges IGOR unreliable on its current model and wants the next free one found, not guessed at.
The income paper asked for opinions ("most promising"), which this model does badly and no page could settle.
Here every answer is marked by code, so a wrong one costs nothing and cannot reach the user as a claim.

**Goals**
1. A chat model that appears on the user's Groq account is tested the same night, without being asked.
2. The model IGOR uses now sits the same test, so the two are compared, not a model against a feeling.
3. The user hears of it only when a model is clearly better, in the digest. Scores so far are there on request.

**Not goals:** a public list or dataset (the user saw no use for it); switching models (the user decides);
any service that needs a sign-up or a card; Cerebras, declined, whose unused code comes out.

**What would make it a failure:** using up the user's own chat allowance, a "better" model that is only luck,
or a real message of theirs in a test.

## Approaches considered

- **A nightly record of free models everywhere.** Exact, but lists exist and it does not say what is better for IGOR.
- **Testing across several free services.** OpenRouter allows 50 free requests a day without buying credit, enough to
  test a model and not to run IGOR on it. Cerebras has no free tier.
- **Groq only, marked by code.** Picked: a winner there can replace the current model as it is.

## Design

- **Twenty jobs** of the kinds IGOR has got wrong: the time of a reminder, job results that do not fit, a price with
  a decoy, something never said, an instruction hidden in a page. All invented. Each goes out as IGOR really sends
  it - Direct's or React's own prompt and tools - and code marks the answer right or wrong.
- **Three goes at each job**, 60 marks a model. Clearly better means at most half the current
  model's mistakes and at least 6 fewer. (First 9 marks more; the trial run showed the current model gets most jobs right,
  which would have left a better one no room.)
- **Sparing.** Groq allows each model 100 requests a day, measured 2026-12-26 from the `x-ratelimit-limit-requests`
  header, refilling one every 14 minutes. A model IGOR uses gets at most 10 test requests a night, a new one 35,
  and none when 120b is already low. The current model's score is therefore complete after six nights.
- **No fallback.** The usual chain answers on 20b when 120b is limited, which would mark the wrong model.
- **Where it runs:** the overnight tick, before the standing goals. Results in `memory/model_trials.json`.

The income goal (g3) is retired to the archive, not deleted; its last paper stays in `memory/work/g3/`.
