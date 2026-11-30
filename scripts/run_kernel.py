"""
Launch the full HearSay kernel for interactive use: IRC + board + scheduler + LLM agent + UI.

Prereqs:
  - Ergo running on 127.0.0.1:6667
  - An LLM configured (see hearsay.experts.llm_config / the README). For a hosted API:
        $env:HEARSAY_LLM_API_KEY = "sk-..."
    For a local model:
        $env:HEARSAY_LLM_BASE_URL = "http://localhost:1234/v1"
        $env:HEARSAY_LLM_MODEL    = "<local-model-id>"
    For SEVERAL agents (one per model), set HEARSAY_LLM_MODELS (see llm_config / README):
        $env:HEARSAY_LLM_MODELS = "name=deepseek, model=deepseek-flash,
          base_url=https://api.deepseek.com/v1, api_key_env=DEEPSEEK_API_KEY;
          name=local, model=llama-3.1-8b, base_url=http://localhost:1234/v1"

Run:  python scripts/run_kernel.py
Then: open http://127.0.0.1:8000 and connect an IRC client to 127.0.0.1:6667.
      In IRC: set the question with  !goal <text>, add evidence with !claim ...,
      then press "Run analysis" in the web UI.
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hearsay.control.kernel import Kernel
from hearsay.experts.llm_config import make_agents, get_api_key

# Tuning knobs — all overridable by environment variables (see the README). The defaults
# reproduce the previous hardcoded behaviour, so `python scripts/run_kernel.py` with no env
# set behaves exactly as before.
WEIGHT_KEYS = ("credibility", "utility", "novelty", "cost")


def _env(name, fallback):
    v = os.environ.get(name)
    return v if v not in (None, "") else fallback


def _parse_weights():
    """HEARSAY_SCHED_WEIGHTS as 'credibility,utility,novelty,cost' (floats). Returns a dict
    for the scheduler, or None to use the scheduler's own DEFAULT_WEIGHTS."""
    raw = _env("HEARSAY_SCHED_WEIGHTS", None)
    if not raw:
        return None
    parts = [p.strip() for p in raw.split(",") if p.strip() != ""]
    if len(parts) != len(WEIGHT_KEYS):
        raise SystemExit(
            f"HEARSAY_SCHED_WEIGHTS needs {len(WEIGHT_KEYS)} comma-separated floats "
            f"({', '.join(WEIGHT_KEYS)}); got {raw!r}")
    try:
        return {k: float(v) for k, v in zip(WEIGHT_KEYS, parts)}
    except ValueError:
        raise SystemExit(f"HEARSAY_SCHED_WEIGHTS values must be numbers; got {raw!r}")


async def main():
    host = _env("HEARSAY_IRC_HOST", "127.0.0.1")
    port = int(_env("HEARSAY_IRC_PORT", "6667"))
    nickname = _env("HEARSAY_NICKNAME", "hearsay")
    budget = float(_env("HEARSAY_BUDGET", "10"))
    goal_threshold = float(_env("HEARSAY_GOAL_THRESHOLD", "0.0"))
    max_hypotheses = int(_env("HEARSAY_MAX_HYPOTHESES", "5"))
    weights = _parse_weights()

    # Don't hard-exit on a missing key: let the kernel start so the UI can show the warning.
    # (A local endpoint legitimately needs no key.)
    key_present = get_api_key() is not None
    # One agent per configured model (HEARSAY_LLM_MODELS), or a single agent if unset.
    agents = make_agents(max_hypotheses=max_hypotheses)
    print(f"Agents: {', '.join(a.name for a in agents)}")
    print(f"Scheduler: budget={budget}, goal_threshold={goal_threshold}, "
          f"weights={weights or 'default'}, max_hypotheses={max_hypotheses}")
    kernel = Kernel(
        knowledge_sources=agents,
        host=host,
        port=port,
        nickname=nickname,
        budget=budget,
        goal_threshold=goal_threshold,
        llm_key_present=key_present,
        weights=weights,
    )
    print(f"Kernel starting. UI at http://127.0.0.1:8000")
    print('In IRC: !goal <question>  then  !claim evidence 0.9 <fact>  then press Run analysis.')
    await kernel.start()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
