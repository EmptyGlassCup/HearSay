# Phase 6 — Web UI (live reasoning graph)

> Documented after the fact. This phase was [KIRO]-authored and built conversationally;
> this records what was implemented in `src/hearsay/ui/`.

Owner: [KIRO] (authored by Kiro, reviewed by the developer).

## Goal
A read-mostly web view of the hypothesis graph, updating live over WebSocket, showing claims
as nodes (coloured by kind), justifications as edges, and IN/OUT (ghost) state — so a human
can watch the reasoning evolve and the retraction cascade happen.

## Components
- `snapshot.py` — a PURE function `board_snapshot(board) -> dict` turning board state into
  nodes + edges (id, text, kind, level, credibility, author, state in/out, challenged,
  justifications). Pure so it is unit-testable without any server (`tests/test_ui_snapshot.py`).
- `server.py` — `UIServer` (FastAPI + WebSocket). Serves the page, pushes a snapshot to every
  connected browser on `broadcast()`, and accepts a `{"cmd":"run"}` command from the browser
  (the "Run analysis" button) via a kernel-provided `on_command` callback. Merges a `status`
  block (goal, llm_key_present, last_error) from a kernel `status_provider` into each snapshot.
- `web/index.html` — self-contained Cytoscape.js graph. Nodes laid out by abstraction level;
  diff-based rendering (update in place, add/remove only what changed) so state transitions
  ANIMATE — new claims fade in, ghosting dims smoothly, the layout only re-fits on structural
  change. Click a node for a detail panel; a status bar warns when no goal is set or no LLM
  key is configured and surfaces the last analysis failure.

## Key decisions
- Architecture A: the UI is a read-only window onto the kernel's board (kernel pushes
  snapshots), not a second IRC client. Single source of truth stays the kernel.
- Full-snapshot-per-update (not deltas) — trivial at this scale, far simpler.
- Human reasoning is triggered on demand ("Run analysis"), decoupled from evidence arrival,
  so the agents reason over a board the operator has finished adjusting.
- Cytoscape is CDN-loaded (no build step); the demo needs network to load the library.

## Verification
`tests/test_ui_snapshot.py` tests the pure snapshot (nodes/states/edges, ghosting after
retraction). The rendering itself is verified visually.
