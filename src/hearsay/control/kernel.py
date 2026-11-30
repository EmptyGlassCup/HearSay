import asyncio
import json
from pathlib import Path
from hearsay.protocol.codec import encode, decode, decode_human_command, HELP_TEXT
from hearsay.protocol.events import (
    ClaimEvent, JustifyEvent, RetractClaimEvent,
)
from hearsay.irc.parser import IRCMessage, serialize
from hearsay.irc.client import IRCClient
from hearsay.board.board import Board
from hearsay.control.scheduler import Scheduler
from hearsay.ui.server import UIServer

class Kernel:
    def __init__(self, knowledge_sources, host, port, nickname, budget, goal_threshold,
                 llm_key_present=True):
        self.knowledge_sources = knowledge_sources
        self.budget = budget
        self.goal_threshold = goal_threshold
        self.board = Board()
        self.scheduler = Scheduler(knowledge_sources=knowledge_sources, board=self.board, budget=budget, goal_threshold=goal_threshold)
        self.client = IRCClient(host=host, port=port, nickname=nickname, on_message=self.on_message)
        self.nickname = nickname
        self.ui = UIServer(self.board, on_command=self.handle_ui_command, status_provider=self.status)
        self._human_claim_counter = 0   # assigns ids to human-typed claims
        self._goal = None               # the explicitly-set goal (None until set)
        self._llm_key_present = llm_key_present
        self._last_error = None         # last analysis failure, surfaced to the UI

    def status(self) -> dict:
        """Live kernel status for the UI: explicit goal, LLM key presence, last error."""
        return {
            "goal": self._goal,
            "llm_key_present": self._llm_key_present,
            "last_error": self._last_error,
        }

    def _allocate_human_id(self) -> str:
        self._human_claim_counter += 1
        return f"h{self._human_claim_counter}"

    def set_goal(self, question: str) -> int:
        """Set the question LLM agents reason toward. Returns how many agents received it.
        Duck-typed: any knowledge source with a `question` attribute is updated."""
        self._goal = question
        applied = 0
        for ks in self.scheduler.knowledge_sources:
            if hasattr(ks, "question"):
                ks.question = question
                applied += 1
        return applied

    async def on_message(self, msg: IRCMessage):
        if msg.prefix and msg.prefix.split('!')[0] == self.nickname:
            return

        # !help: reply with the command syntax, no board change.
        text = msg.params[-1].strip() if msg.params else ""
        if text.lower().startswith("!help"):
            self.client.send(serialize(IRCMessage(
                command="PRIVMSG", params=["#control", HELP_TEXT])))
            return

        # !goal <text>: set the question the LLM agents reason toward. Not a board event —
        # it reconfigures the agents, so it is handled here, not in decode_human_command.
        if text.lower().startswith("!goal"):
            question = text[len("!goal"):].strip()
            if question:
                applied = self.set_goal(question)
                reply = f"goal set for {applied} agent(s): {question}" if applied else \
                        "no LLM agents to receive a goal"
                self.client.send(serialize(IRCMessage(
                    command="PRIVMSG", params=["#control", reply])))
            return

        # Tagged machine event first (always a single event); fall back to a human-typed
        # !command, which may produce several events (a grounded claim -> claim + justify).
        tagged = decode(msg)
        events = [tagged] if tagged is not None else \
                 decode_human_command(msg, self._allocate_human_id, self.board)
        if not events:
            return

        for event in events:
            self.board.apply(event)
            # Echo back the assigned id for a human claim, so they can retract it later.
            if isinstance(event, ClaimEvent) and event.author != self.nickname:
                self.client.send(serialize(IRCMessage(
                    command="PRIVMSG",
                    params=["#control", f"added {event.claim_id}: {event.text}"])))

        await self.ui.broadcast()

    async def handle_ui_command(self, msg):
        """Route a command from the web UI. `msg` is a dict with a 'cmd' key:
        run | claim | justify | retract | goal | reset. Every path broadcasts at the end so
        the graph stays in sync. Bad input is reported to the UI, never crashes the server."""
        cmd = (msg or {}).get("cmd")
        try:
            if cmd == "run":
                # _run_analysis manages its own _last_error (clear on success, set on failure).
                # Fall through to the shared broadcast below so the UI redraws and the
                # "analysing…" button re-enables.
                await self._run_analysis()
            elif cmd == "claim":
                self._ui_claim(msg)
                self._last_error = None
            elif cmd == "justify":
                self._ui_justify(msg)
                self._last_error = None
            elif cmd == "retract":
                self.board.apply(RetractClaimEvent(author="web", retract_claim_id=msg["id"]))
                self._last_error = None
            elif cmd == "goal":
                self.set_goal(str(msg.get("text", "")).strip())
                self._last_error = None
            elif cmd == "reset":
                self._reset_board()
            elif cmd == "example":
                self._load_example()
        except Exception as exc:
            self._last_error = f"{cmd} failed: {exc}"
        await self.ui.broadcast()

    def _ui_claim(self, msg):
        """Add a claim from the UI. Evidence takes no premises; hypothesis/conclusion require
        existing premises (and get a justification), mirroring the IRC !claim rules."""
        kind = msg["kind"]
        text = str(msg["text"]).strip()
        cred = max(0.0, min(1.0, float(msg.get("credibility", 0.8))))
        premises = tuple(p for p in msg.get("premises", []) if p)
        if not text:
            raise ValueError("empty claim text")
        cid = self._allocate_human_id()
        if kind == "evidence":
            if premises:
                raise ValueError("evidence takes no premises")
            self.board.apply(ClaimEvent(author="web", claim_id=cid, text=text,
                                        kind="evidence", level=0, credibility=cred))
            return
        if not premises:
            raise ValueError(f"{kind} requires premises")
        if any(p not in self.board.claim_events for p in premises):
            raise ValueError("a premise does not exist on the board")
        level = max(self.board.claim_events[p].level for p in premises) + 1
        self.board.apply(ClaimEvent(author="web", claim_id=cid, text=text,
                                    kind=kind, level=level, credibility=cred))
        self.board.apply(JustifyEvent(author="web", justification_id=f"{cid}j",
                                      conclusion=cid, premises=premises))

    def _ui_justify(self, msg):
        """Add a justification linking an existing conclusion to existing premises."""
        conclusion = msg["conclusion"]
        premises = tuple(p for p in msg.get("premises", []) if p)
        if conclusion not in self.board.claim_events:
            raise ValueError("conclusion does not exist")
        if not premises or any(p not in self.board.claim_events for p in premises):
            raise ValueError("premises must exist")
        self._human_claim_counter += 1
        jid = f"wj{self._human_claim_counter}"
        self.board.apply(JustifyEvent(author="web", justification_id=jid,
                                      conclusion=conclusion, premises=premises))

    def _reset_board(self):
        """Clear the board to empty and point the scheduler at the fresh one. Agents' per-run
        state resets too (new board => their external-set tracking re-engages)."""
        self.board = Board()
        self.scheduler.board = self.board
        self.ui.board = self.board
        self._human_claim_counter = 0
        self._goal = None
        self._last_error = None

    # Path to the demo scenario, relative to the repo root (…/src/hearsay/control/kernel.py).
    _EXAMPLE_PATH = Path(__file__).resolve().parents[3] / "eval" / "scenarios" / "exfil_stale_geoip.json"

    def _load_example(self):
        """Load the demo scenario (the one in the video / README) onto a fresh board: the
        evidence, the pre-seeded hypotheses, their justifications, and the goal. This is
        Beats 1–2 of scripts/demo_script.md. The operator then runs analysis, supplies the
        two live linking hypotheses, and retracts the stale GeoIP fact (Beats 3–7) by hand,
        exactly as the video does — the two conclusions are drawn live by the LLM, not seeded."""
        data = json.loads(self._EXAMPLE_PATH.read_text(encoding="utf-8"))
        self._reset_board()
        for e in data.get("evidence", []) + data.get("claims", []):
            self.board.apply(ClaimEvent(
                author="example", claim_id=e["id"], text=e["text"], kind=e["kind"],
                level=int(e["level"]), credibility=float(e["credibility"])))
        for j in data.get("justifications", []):
            self.board.apply(JustifyEvent(
                author="example", justification_id=j["id"],
                conclusion=j["conclusion"], premises=tuple(j["premises"])))
        self.set_goal(str(data.get("question", "")).strip())
        # Keep human-id allocation from colliding with the scenario's ids.
        self._human_claim_counter = 0

    async def _run_analysis(self):
        # Always broadcast at the end — even if the scheduler or an LLM call throws — so the
        # UI's "analysing..." button re-enables instead of hanging forever.
        try:
            self.scheduler.budget = self.budget
            ks_events = await self.scheduler.run()
            for ks_event in ks_events:
                ks_msg = encode(ks_event, self.board)
                if ks_msg is None:
                    continue
                self.client.send(serialize(ks_msg))
            self._last_error = None
        except Exception as exc:
            self._last_error = str(exc)
            self.client.send(serialize(IRCMessage(
                command="PRIVMSG", params=["#control", f"analysis failed: {exc}"])))
    
    async def start(self):
        await self.client.connect()

        # Start web UI
        await self.ui.start(host="127.0.0.1", port=8000)

        # Loop forever
        await asyncio.Event().wait()





