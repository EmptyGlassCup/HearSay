# HearSay
**A Truth-Maintained Blackboard Architecture for AI Agents**

Submission for [Kiroween 2026](https://kiroween.devpost.com/): *Resurrection* category.

---

## Purpose

In agentic AI systems, assertions that rely on certain facts being true often arise. A user can make a certain statement, and one agent may build upon it. Problems can arise when some assertions turn out to be false or misleading, affecting all dependant statements that follow. This problem becomes significant as more complex problems are tackled using AI systems.

In order to address this problem, HearSay resurrects old concepts from computer science:

|  **Concept** |  **Origin** |  **Description** |
|---|---|---|
|  Blackboard Architecture |  Hearsay-II (Carnegie Mellon University),1980 |  A shared workspace where independant experts (or 'Knowledge Sources') contribute hypotheses based off pre-existing hypotheses on the workspace  |
|  Justification-based Truth Maintenence System (JTMS)  |  Jon Doyle, 1979  |  A logical system that tracks which beleifs are believed, and which beliefs are dependantant on which.      |

The HearSay project combines these two ideas together, allowing a human user and multiple AI agents to collaborate on a blackboard workspace, where the belief of claims is tracked at a structural level.

## Overview

We must first establish some key terminology.

**Claim** - A piece of information. There are three types of claims:
- Evidence: A claim that requires no justification. Represents raw observations, or facts that are assumed to be true.
- Hypotheses: A claim where its' belief is dependent on other claims. Represents assertions or conclusions that follow from pre-existing information.
- Conclusion: A claim which ultimately solves the given problem. This is the claim that is being worked to achieve.
  
**Justification** - A relationship between claims. It consists of a 'conclusion' - the claim being justified, and a 'premise' - a list of claims which justifies the conclusion claim.
A single claim can have multiple justifications. This represents there being multiple ways to justify a certain claim. A justification is 'valid' if all of its premise claims are 'IN'.

**IN / OUT** - The belief state of a claim. If a hypotheses or a conclusion does not have at least one valid justification, it is considered OUT (not believed). Otherwise, it is IN (believed). An evidence is always IN, as it requires no justifications.

The blackboard holds these claims and justifications. A Truth Maintenance System can then be used to analyse the blackboard and determine whether each claim is IN or OUT.

A user or an AI agent can perform some actions on the blackboard:
- Add a new claim or justification
- Retract a pre-existing claim or justification.
All actions are permanent and can not be undone.

After each action, the truth maintenence system is run again to recalculate the belief states of each claim. Therefore, retracting a claim / justification **automatically cascades down to following dependant claims.**

A LLM AI agent only reads claims that are IN when generating new claims.

In a nutshell, the dependency of claims is tracked at a structural level, meaning neither the human user or an AI agent has to manually keep track of the dependency between claims.

## Requirements

- **Python 3.12+**
- **[Ergo](https://github.com/ergochat/ergo)** — an IRCv3 server (any server that relays client-only message tags works; Ergo is tested).
- An **IRC client** for the human view (e.g. [HexChat](https://hexchat.github.io/)).
- For the LLM agents: an **OpenAI-compatible LLM endpoint** — either a hosted API (DeepSeek, OpenAI, …) or a local server (e.g. [LM Studio](https://lmstudio.ai/)).

## Installation
```bash
git clone <your-repo-url> HearSay
cd HearSay
python -m venv .venv
# Windows:  .venv\Scripts\Activate.ps1
# macOS/Linux:  source .venv/bin/activate
pip install -e ".[dev,ui]"
```

## LLM configuration

All LLM settings live in `src/hearsay/experts/llm_config.py` and are overridable by environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `HEARSAY_LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI-compatible endpoint |
| `HEARSAY_LLM_MODEL` | `deepseek-flash` | model id |
| `HEARSAY_LLM_API_KEY` | — | API key (falls back to `DEEPSEEK_API_KEY`) |
| `HEARSAY_LLM_MAX_TOKENS` | server default | output cap |
| `HEARSAY_LLM_TIMEOUT` | `600` | request timeout (seconds) |

**Hosted API (PowerShell):**
```powershell
$env:HEARSAY_LLM_API_KEY = "sk-..."
```

**Local model (LM Studio), no key:**
```powershell
$env:HEARSAY_LLM_BASE_URL = "http://localhost:1234/v1"
$env:HEARSAY_LLM_MODEL    = "<your-local-model-id>"
```

### Several models (one agent each)

Configure one agent per model with `HEARSAY_LLM_MODELS` — a list of agents separated by `;`, each a set of
`key=value` fields separated by `,`:

| Field | Meaning |
|---|---|
| `name` | agent name (and the basis for its claim-id prefix); defaults to `model` |
| `model` | model id (required) |
| `base_url` | OpenAI-compatible endpoint; defaults to `HEARSAY_LLM_BASE_URL` |
| `api_key_env` | **name** of the env var holding this provider's key; no key if omitted |
| `thinking` | `on`/`off` — enable the model's internal reasoning pass |
| `max_tokens` | per-agent output cap |

Each agent's key comes only from its own `api_key_env`, so one provider's key is never
sent to another endpoint. Any provider works as long as it is OpenAI-compatible.

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
$env:OPENAI_API_KEY   = "sk-..."
$env:HEARSAY_LLM_MODELS = @"
name=deepseek, model=deepseek-flash, base_url=https://api.deepseek.com/v1, api_key_env=DEEPSEEK_API_KEY;
name=gpt,      model=gpt-4o-mini,    base_url=https://api.openai.com/v1,    api_key_env=OPENAI_API_KEY;
name=local,    model=llama-3.1-8b,   base_url=http://localhost:1234/v1
"@
```

When `HEARSAY_LLM_MODELS` is unset, a single agent runs from the single-model variables above —
existing setups are unchanged.

### Scheduler and run tuning

`scripts/run_kernel.py` reads these from the environment; the defaults reproduce the built-in
behaviour, so none are required.

| Variable | Default | Meaning |
|---|---|---|
| `HEARSAY_BUDGET` | `10` | work budget per **Run analysis**; each knowledge-source activation spends its `cost`. A larger budget runs more steps per press |
| `HEARSAY_GOAL_THRESHOLD` | `0.0` | stop a run early once a conclusion claim reaches this credibility (`0.0` = never stop early) |
| `HEARSAY_MAX_HYPOTHESES` | `5` | maximum number of contributions an agent is allowed to make before going quiet. |
| `HEARSAY_SCHED_WEIGHTS` | `1.0,1.0,0.5,0.3` | scoring weights `credibility,utility,novelty,cost` — bias the scheduler toward believable triggers, progress toward a conclusion, exploring un-worked claims, or avoiding expensive sources |
| `HEARSAY_IRC_HOST` | `127.0.0.1` | IRC server host |
| `HEARSAY_IRC_PORT` | `6667` | IRC server port |
| `HEARSAY_NICKNAME` | `hearsay` | the kernel bot's IRC nickname |

The scheduler scores each candidate activation as
`credibility·w_cred + utility·w_util + novelty·w_nov − cost·w_cost` and picks the highest,
spending its cost from the budget, until the budget runs out.

Raising `cost`'s weight penalises more expensive activations; raising `utility` pushes it toward
activations that build higher-level claims (closer to a conclusion).

```powershell
# e.g. do more work per run and prefer progress toward a conclusion over exploration
$env:HEARSAY_BUDGET = "25"
$env:HEARSAY_SCHED_WEIGHTS = "1.0,2.0,0.2,0.3"
```

## Running

**1. Start the IRC server** (from your Ergo install):
```bash
ergo run        # listens on 127.0.0.1:6667
```

**2. Start the kernel + web UI:**
```powershell
python scripts/run_kernel.py
```

**3. Open the web UI:** <http://127.0.0.1:8000>

**4. Open an IRC client** and join the channels to watch/participate:
`#evidence`, `#hypotheses`, `#conclusions`, `#control` on `127.0.0.1:6667`.

## Interacting: the command syntax

Type these in any channel from your IRC client. The kernel assigns ids and echoes them back in `#control`.

| Command | Effect |
|---|---|
| `!goal <question>` | Set the question the agents reason toward. |
| `!claim evidence <0-1> <text>` | Assert raw evidence. e.g. `!claim evidence 0.9 db wait time 3800ms` |
| `!claim hypothesis\|conclusion <0-1> premises=<id,id> <text>` | Assert a derived claim, grounded on existing claims. e.g. `!claim hypothesis 0.6 premises=e1,e2 the deploy caused it` |
| `!retract <id>` | Retract a claim; everything depending on it ghosts out automatically. |
| `!challenge <id>` | Flag a claim for scrutiny (no change to belief). |
| `!help` | Print the syntax to `#control`. |

Evidence is a raw premise (no `premises=`). A hypothesis or conclusion **must** be grounded
on existing claim ids via `premises=`, so it can never dangle. The kernel assigns each new
claim an id and echoes it back in `#control`.

Then press **Run Analysis** in the web UI to let the agents reason over the board.

## Demo Scenario

A demo security-incident scenario is included (`eval/scenarios/exfil_stale_geoip.json`),
with a scripted walkthrough in `scripts/demo_script.md`.
```powershell
python scripts/run_kernel.py
# then, in another terminal, inject the scenario evidence:
powershell -ExecutionPolicy Bypass -File scripts/inject_geoip.ps1
```
Then follow `scripts/demo_script.md`.

## Evaluation

`scripts/run_eval.py` compares HearSay against single-LLM baselines on synthetic
layered-reasoning problems, parameterised by dependency depth. After a fact is retracted,
each system is scored against ground truth computed by an **independent** solver
(`eval/oracle.py`) — so HearSay's result is a measured match to a separate reference, not a
tautology. See `.kiro/specs/phase7/design.md` for the method. (Requires an LLM key.)

HearSay propagates a retraction structurally (JTMS recomputation)
exact, and at zero token cost regardless of depth. A single LLM must re-reason, so its
cost grows and its accuracy degrades with depth:

*Token cost to propagate a retraction (DeepSeek v4.1 flash, reasoning enabled; mean over 6 seeds):*

| dependency depth | ~facts | LLM (reason+output) tokens |
|---|---|---|
| 5  | 26  | ~8,200 |
| 10 | 46  | ~15,000 |
| 20 | 86  | ~27,300 |
| 40 | 166 | ~38,600 |
| 50 | 206 | ~54,000 |

LLM cost grows roughly **linearly** with depth (linear fit R² ≈ 0.96) and **without bound**,
with cost *variance* widening at depth (identical-difficulty problems ranged ~2× at depth 40+).
A single LLM also began **orphaning beliefs** — asserting conclusions with no surviving
support — from around depth 10. HearSay is correct and free at every depth by construction.
(`scripts/measure_token_growth.py` and `scripts/run_eval.py` reproduce these.)

## License
This project is licensed under the terms of the MIT license.