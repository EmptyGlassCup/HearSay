# Phase 1 — IRC client + message parser

> Documented after the fact. Phases 1-2 were built conversationally with `protocol.md`
> (steering) acting as the binding contract; this records the design that was actually
> implemented in `src/hearsay/irc/`.

Owner: [HUMAN]. Kiro explained, reviewed, and tested; the developer wrote every line.

## Goal
Teach Python to speak IRC: a parser/serializer for the wire format, and an asyncio client
that connects to the server, handles the handshake and PING/PONG, and forwards messages up.

## parser.py

`IRCMessage` dataclass: `command`, `prefix` (optional), `tags` (dict), `params` (list).

- `parse(line) -> IRCMessage`: peels the line left to right — tags (`@...`), prefix (`:...`),
  command, params (with the trailing-parameter rule: a param starting with `:` runs to end
  of line and may contain spaces).
- `serialize(msg) -> str`: rebuilds the wire line, re-adding `\r\n`. Always marks the last
  parameter as trailing so round-trips are consistent.

Key decisions / bugs caught during review:
- `tags` is a plain dict; the codec (Phase 4), not the parser, interprets `+bb-*` tags.
- Valueless tags, tags-only lines, and parameterless commands must not crash — each section
  is guarded so malformed input is tolerated.
- Round-trip discipline: `parse(serialize(x)) == x` for valid messages, verified by unit
  tests in `tests/test_parser.py`.

## client.py

`IRCClient`: asyncio TCP client.
- Two concurrent tasks: a read loop (`readline` -> `parse` -> handle PING -> `on_message`)
  and a write loop draining an `asyncio.Queue`.
- The queue decouples `send()` (a plain, callable-from-anywhere method) from the async
  `write` + `drain`. This is the one mechanism to send; `send` and the write loop are two
  halves of it, not alternatives.
- Handshake: `CAP REQ :message-tags`, `NICK`, `USER`, `CAP END`, then `JOIN` the four
  channels. PING is answered automatically and never reaches `on_message`; server numerics
  and CAP replies are filtered out.
- `on_message` is a caller-supplied callback, so the client is decoupled from the kernel.

## Verification
- `tests/test_parser.py`: unit + round-trip tests across the full range (bare PING to a
  fully-tagged blackboard PRIVMSG).
- Live connection verified against a running Ergo instance.
