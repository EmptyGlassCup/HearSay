"""
Hosted web-demo entry point (e.g. Render). Starts the kernel's board + scheduler + LLM
agent + web UI WITHOUT an IRC server behind it.

HearSay is local-first; `run_kernel.py` is the real experience (IRC + web UI together).
This script exists only so the app can be hosted behind a login for judges who can't run
IRC locally. Interaction happens entirely through the web UI's control panel.

Required env:
  HEARSAY_UI_PASSWORD   gate the UI with a login (set this on any public host)
  HEARSAY_LLM_API_KEY   LLM key, if you want the agent to reason (optional)
  PORT                  provided by the host; defaults to 8000 locally

Run locally:  python scripts/run_webdemo.py
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hearsay.control.kernel import Kernel
from hearsay.experts.llm_config import make_client, get_api_key
from hearsay.experts.llm_hypothesis import LLMHypothesisKS

# IRC host/port are unused here (no connection is made), but the Kernel constructor needs them.
NICKNAME = "hearsay"
BUDGET = 10
GOAL_THRESHOLD = 0.0


async def main():
    host = "0.0.0.0"
    port = int(os.environ.get("PORT", "8000"))

    key_present = get_api_key() is not None
    agent = LLMHypothesisKS(llm=make_client(), name="agent", id_prefix="a", max_hypotheses=5)
    kernel = Kernel(
        knowledge_sources=[agent],
        host="127.0.0.1", port=6667, nickname=NICKNAME,
        budget=BUDGET, goal_threshold=GOAL_THRESHOLD,
        llm_key_present=key_present,
    )

    # Start ONLY the web UI (no IRC connect). Command injection comes from the browser.
    await kernel.ui.start(host=host, port=port)
    gated = "login-gated" if kernel.ui.auth_required else "OPEN (no password set!)"
    print(f"Web demo on http://{host}:{port}  [{gated}]  — no IRC, use the control panel.")
    await asyncio.Event().wait()   # run forever


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
