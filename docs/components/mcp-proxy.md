---
name: mcp-proxy
type: component
status: active
title: mcp-proxy — one MCP endpoint relaying a project root's child servers
description: The stdlib-only relay in front of a project root's child MCP servers -- unprefixed tool names with a duplicate refusing startup, verbatim payloads under a framing ceiling, eager start, a restart budget that disables, a cancel forwarded one hop to the child, an opt-in per-child relist with a frozen name set, and a Streamable HTTP front for ai-soul; how it is tested and what it declares rather than gates.
sources:
  - Scripts/mcp-proxy.py
  - Scripts/_mcp_httpfront.py
  - tests/test_mcp_proxy.py
  - tests/files/mcp_proxy/tf_stub_child.py
verified:
  commit: e9f387e
  date: 2026-12-02
links:
  - 0027-the-proxy-relays-it-never-composes
  - 0008-a-serialized-read-loop-looks-like-a-dead-server
  - scripts
  - tests
  - generated-regions
  - 0010-a-handler-failure-must-reach-iserror
  - llm-router
  - 0028-route-by-model-translate-at-the-edge
  - 0013-the-ceiling-is-a-payload-class
  - 0015-ambiguity-is-the-defect
  - 0029-the-http-front-is-a-domain
  - mcp-sandbox
  - gpu-router
---

# mcp-proxy

`Scripts/mcp-proxy.py` is one MCP endpoint in front of the child MCP servers of
one project root: it spawns every child its JSON config names, lists their
tools, exposes all of them upstream under their own names, and routes each
`tools/call` to the child that owns the tool `Scripts/mcp-proxy.py:McpServer`.
Its consumer is ai-soul, not Claude Code, so it is deliberately not registered
— the smoke table carries it as an unregistered server
`Scripts/_mcp_smoke_test.py:SERVERS`. Several roots mean several instances.

Everything below is the *shape*. Why it relays and never composes — and every
alternative that lost — is frozen in [[0027-the-proxy-relays-it-never-composes]];
where it sits in the fleet is [[scripts]].

## The shape

**Configuration never touches a process.** The config comes from exactly one of
`--config` or `--config-json`, unknown keys and duplicate child names are
refused, and every refusal names the key or child but never echoes a value
`Scripts/mcp-proxy.py:load_config`. A child argument that is exactly `{root}`
becomes the project root; an optional top-level `scripts` directory (realpath,
must exist) replaces `{scripts}` — the whole string or a leading `{scripts}/` —
in a child's `command`, `wrapper` and `args`, and a child using it without the
key is refused `Scripts/mcp-proxy.py:_cfg_subst_scripts`. A child's argv is a list, never a shell
string `Scripts/mcp-proxy.py:build_child_argv`, and its environment is the
proxy's own minus the bearer-token variable, updated with the child's config
`env`, and then `MCP_PROXY_FRAME_LIMIT` set to that child's effective frame
limit in decimal bytes (`frame_limit`, else `_MAX_FRAME`)
`Scripts/mcp-proxy.py:build_child_env` `Scripts/mcp-proxy.py:_FRAME_ENV`. It is
set last, so an inherited value (a proxy behind a proxy) never reaches the
child, and a child config `env` naming it is refused like the token variable
`Scripts/mcp-proxy.py:_cfg_child`. It lets a child that sizes its replies keep
its worst-case reply line under the frame that would otherwise kill it
([[mcp-sandbox]] reads it; security review 20261202-121500, F6). One
environment key set by the proxy, no payload composed
([[0027-the-proxy-relays-it-never-composes]]).
Each child is spawned in its own session with the project root as its cwd
`Scripts/mcp-proxy.py:start`.

**Eager start: the whole toolset or none of it.** Every child is initialized,
sent `notifications/initialized` and listed to the end of its `nextCursor`
chain `Scripts/mcp-proxy.py:_bring_up` before the proxy reads its first
upstream message `Scripts/mcp-proxy.py:_amain`. A repeated cursor or too many
pages is a cursor loop and refuses the start
`Scripts/mcp-proxy.py:_list_all_tools`; any child failing stops every child and
the proxy exits with a startup error.

**Unprefixed names; a duplicate refuses startup.** The upstream `tools/list` is
the union of the children's tools in config order, each tool dict relayed as
the child sent it and never paginated upstream
`Scripts/mcp-proxy.py:_handle_message`. A tool name two children expose is not
resolved by precedence: every child is stopped and the error names the tool and
both children `Scripts/mcp-proxy.py:start_children` —
[[0015-ambiguity-is-the-defect]].

**Payloads are relayed verbatim.** A child's result or JSON-RPC error goes
upstream unchanged; a child that cannot be reached, or a failure while
forwarding, is a tool result with `isError` set, never a protocol error
`Scripts/mcp-proxy.py:_handle_tool_call` — [[0010-a-handler-failure-must-reach-iserror]].

**A framing ceiling, never an answer ceiling.** The child stdout reader's
`limit=` is `Scripts/mcp-proxy.py:_MAX_FRAME`, or the config's `frame_limit`
inside `Scripts/mcp-proxy.py:_FRAME_RANGE`. It bounds one newline-delimited
message, not how much of an answer the caller gets: a line over it is a
desynced stream, so the incarnation dies and is restarted, while a non-JSON
line under it is pollution and is dropped `Scripts/mcp-proxy.py:_reader_loop`.
The child reader parses strictly, so a child line carrying `NaN`, `Infinity` or
an integer literal over 4300 characters counts as non-JSON and is dropped too;
the call it would have answered waits for its `call_timeout`.
There is no per-call output cap — the child already applied its own
[[0013-the-ceiling-is-a-payload-class]].

**Restart is bounded, and the end state is DISABLED.** The death of the current
incarnation while the slot is `ready` is the only entry into recovery
`Scripts/mcp-proxy.py:on_child_death`, and it starts exactly one
`Scripts/mcp-proxy.py:_restart_loop`, which owns the backoff ladder
`Scripts/mcp-proxy.py:_RESTART_BACKOFF_S` (with jitter) and every retry. Each
death is charged once against `Scripts/mcp-proxy.py:_RESTART_BUDGET` in a
sliding `Scripts/mcp-proxy.py:_RESTART_WINDOW_S` window
`Scripts/mcp-proxy.py:_charge_budget`; past it, or when a restarted child lists
a different tool-name set, the slot is disabled until the proxy restarts. A
fresh incarnation is swapped in only after it initialized, listed the same name
set and is still alive. A call is never retried for the caller: one made while
the slot restarts or is disabled is refused at once with a message saying so
`Scripts/mcp-proxy.py:call`.

**Ids and progress tokens stay where the call is.** A child's request ids come
from a per-slot counter that a restart never resets, so a late reply from a dead
incarnation cannot match a new call `Scripts/mcp-proxy.py:ChildSlot`. The
upstream id never reaches a child; a routable upstream `progressToken` is
replaced by a per-child `px:<child>:<n>` token on a copy of the params
`Scripts/mcp-proxy.py:rpc`, and progress comes back carrying the caller's own
token `Scripts/mcp-proxy.py:_handle_tool_call`.

**A cancel travels one hop further.** Upstream `notifications/cancelled` is
handled on the loop thread before anything is dispatched and only cancels the
request's task `Scripts/mcp-proxy.py:_cancel_request`. The `CancelledError`
lands on the await inside `ChildClient.rpc`, whose cancel arm sends
`notifications/cancelled` with the **child's** own request id — unless the child
already answered, and never for `initialize` — then re-raises; the timeout arm
does the same on a per-child `call_timeout` (default
`Scripts/mcp-proxy.py:_DEFAULT_CALL_TIMEOUT_S`) `Scripts/mcp-proxy.py:rpc`.
The fleet's cancel gate records it in the `task` reclaim class
`tests/test_cancel.py:FLEET`.

**One reader executor, coroutine dispatch.** Every request runs as its own task,
and the stdin reader is the file's only executor `Scripts/mcp-proxy.py:run`:
the handlers are coroutines because each child client keeps its ids, pending
futures and progress routes on the loop thread
`Scripts/mcp-proxy.py:ChildClient` — the per-server dispatch decision
[[0008-a-serialized-read-loop-looks-like-a-dead-server]] requires be audited,
not copied.

**Shutdown leaves no orphan.** Signal handlers are installed before the first
child is spawned, so a signal during a slow startup still stops what was
started `Scripts/mcp-proxy.py:_amain`. Each incarnation's stop ladder closes
stdin, signals the child's process group, reaps, and sweeps the group until it
is empty `Scripts/mcp-proxy.py:stop` — which is what reaches a grandchild of a
child that exited cleanly. The exit codes are listed in the module docstring
`Scripts/mcp-proxy.py`.

The plumbing it shares with the fleet is generated, not imported: the
`_mcp_logging.py`, `_mcp_json.py` and `_mcp_httpfront.py` regions
`Scripts/mcp-proxy.py:_configure_logging` `Scripts/mcp-proxy.py:_result`
`Scripts/_mcp_httpfront.py:_HeaderDeadlineReader` ([[generated-regions]],
[[0029-the-http-front-is-a-domain]]). Two of them replaced
hand-written code. `_log_value`, through which every peer- or child-chosen
method, id, tool name or argument key reaches a log line (CWE-117), is the
generated block from `Scripts/_mcp_logging.py` since R-0070
`Scripts/mcp-proxy.py:_log_value`, no longer the proxy's own copy. And every
frame the proxy reads or writes, on both fronts and in both directions — the
stdio loop, the child reader, `_send_line`, the HTTP `_post`, `_send_json` and
`_stream_sse` — goes through the generated `_strict_loads` / `_strict_dumps`
(R-0067, R-0068) `Scripts/mcp-proxy.py:_strict_loads`: `NaN`, `Infinity`, a
float that overflows to one and an integer literal over 4300 characters are
refused as unparseable on every Python, answered `-32700` upstream (a 400 on
HTTP), and a non-finite float is never emitted. The config and the ready file
are read with plain `json.loads`, since neither is a peer's frame. The child MCP client is
hand-written, and its methods are named `rpc` / `notify_child` so the hand-copy
census never mistakes them for the LSP request block.

## Relist: a fresh tools/list, the name set frozen

A child entry may opt into `"relist": true`. The value must be a JSON boolean —
anything else refuses the config naming the child and the key — and an omitted
key is `false` `Scripts/mcp-proxy.py:_cfg_child`, carried as
`Scripts/mcp-proxy.py:ChildSpec`'s `relist` field. It exists for a child whose
tool descriptions change while it runs, such as a skill server; why it is still
a relay is the relist addendum of [[0027-the-proxy-relays-it-never-composes]].

**When.** Every upstream `tools/list` first refreshes each relist child, all
concurrently, then rebuilds the aggregate in config order
`Scripts/mcp-proxy.py:_handle_message`. A config with no relist child never
enters that path, and its listing is byte-identical to the one without the key.
There is no polling, and a child's `notifications/tools/list_changed` is still
logged and dropped `Scripts/mcp-proxy.py:_reader_loop`; the proxy sends none
upstream, so a client sees a new description only by listing again.

**What.** A relist lists the child to the end of its `nextCursor` chain through
the startup's own `Scripts/mcp-proxy.py:_list_all_tools`, bounded by
`Scripts/mcp-proxy.py:_RELIST_TIMEOUT_S`, and keeps the child's tool dicts as
it sent them `Scripts/mcp-proxy.py:_relist_once`. Only descriptions and schemas
refresh. The tool-name set is frozen: a relist that lists a different set
disables the slot with the reason `tool set changed on relist` and stops that
incarnation, the rule a restart already applies. A disabled relist child keeps
its last listing upstream, and a call to one of its tools is answered `isError`
quoting the reason.

**How often.** A slot runs at most one relist at a time. The attempt is stamped
before the first await, and within `Scripts/mcp-proxy.py:_RELIST_MIN_INTERVAL_S`
of the last attempt's start — successful or failed — the cached listing is
served `Scripts/mcp-proxy.py:refresh_tools`, so a child whose `tools/list` keeps
failing is asked at most once per interval. A caller that finds a relist still
in flight past the interval waits for it, shielded and bounded by the relist
timeout, so a caller giving up never cancels the relist other callers share.

**Stale is safe.** A relist that fails or times out logs `relist failed` and
serves the last good listing; the child stays callable. A slot that is
restarting, disabled or stopping is not relisted, its last listing is served at
once, and a relist a restart or stop raced is discarded. A restart does not
replace the slot's listing; the next relist past the interval lists the new
process. `ChildSlot.stop()` cancels an in-flight relist task and waits for it up
to `Scripts/mcp-proxy.py:_STOP_WAIT_S`, after the restart task and before the
incarnations are stopped, so no relist outlives its slot
`Scripts/mcp-proxy.py:stop`.

**The runner instance.** The relist key needs no HTTP flag, but the dedicated
proxy instance that fronts the script runner is launched with two existing
flags raised from their defaults: `--max-body-bytes 8388608` (the default is
`Scripts/mcp-proxy.py:_HTTP_BODY_LIMIT`, 4 MiB) and `--session-idle 900` (the
default is `Scripts/mcp-proxy.py:_HTTP_SESSION_IDLE_S`, one day), so the session
of a client that dies without its shutdown `DELETE` is evicted after 15 minutes
rather than holding a `--max-sessions` slot for a day. Both are checked at
startup — a body cap of at least one byte, a positive finite idle time
`Scripts/mcp-proxy.py:load_http_settings` — and neither needed a proxy code
change. It also passes `--require-token-file` with its `--token-file`, the one
flag added for it (above). The token file belongs under `~/.claude`, owner-only:
`sbx`'s deny set is fixed and covers that directory, while a token file
anywhere else is readable by a legacy `sbx` run the gate auto-allows. Nothing
checks the location; the full launch line is on [[mcp-sandbox]] (ADR 0032, T3).

## The Streamable HTTP front

With `--http` the same core serves Streamable HTTP instead of stdio
`Scripts/mcp-proxy.py:serve_http`, on ONE endpoint (`/mcp` unless `--http-path`
says otherwise) `Scripts/mcp-proxy.py:_HTTP_DEFAULT_PATH`, with ONE protocol
version on both transports — `PROTOCOL_VERSION` is answered on each and sent to
the children, and the HTTP layer only validates the client's
`MCP-Protocol-Version` header against `SUPPORTED_PROTOCOL_VERSIONS`
`Scripts/mcp-proxy.py:McpServer`. The listener is the stdlib
`ThreadingHTTPServer` `Scripts/mcp-proxy.py:_ProxyHttpServer`; handler threads
own only their socket and a queue and reach loop state through a bridge whose
every wait is bounded `Scripts/mcp-proxy.py:_bridge`.

This front has a second carrier. Its identical pieces are generated from
`Scripts/_mcp_httpfront.py` into both this proxy and `Scripts/llm-router.py`,
so a fix to them is made once in the source; what differs stays hand-written in
each host as a declared adaptation, pinned by `generated_region` group I
([[0029-the-http-front-is-a-domain]], [[llm-router]],
[[0028-route-by-model-translate-at-the-edge]]).

**Access.** The bind is an IPv4 literal, loopback by default (`127.0.0.1`); any
other address needs `--allow-remote`, and IPv6 and host names are refused
`Scripts/mcp-proxy.py:load_http_settings`. The listener is bound before any child
is spawned `Scripts/mcp-proxy.py:_amain`. A bearer token is required, from
exactly one of `--token-file` — opened without following a symlink, owned by
you, with no group or other permission bits `Scripts/mcp-proxy.py:_http_token_file`
— or `MCP_PROXY_TOKEN`, which `main()` pops from the environment before anything
is spawned, so no child inherits it `Scripts/mcp-proxy.py:main`. The token must
be at least `Scripts/mcp-proxy.py:_TOKEN_MIN_LEN` printable ASCII characters
`Scripts/_mcp_httpfront.py:_http_token_value` and hold at least
`Scripts/mcp-proxy.py:_TOKEN_MIN_DISTINCT` (8) distinct characters, the router's
floor (R-0090), checked by the host wrapper both token sources go through
`Scripts/mcp-proxy.py:_http_token_checked`, so 32 copies of one letter refuse
the start; it is compared in constant time, and is never logged. HTTP mode refuses `--config-json`, since argv is visible in `ps`
`Scripts/mcp-proxy.py:_http_cli_defaults`.

**`--require-token-file` pins the source.** A token taken from
`MCP_PROXY_TOKEN` stays readable for the proxy's lifetime (popping it does not
rewrite the initial environment block, and a restricted `sbx` run can read a
same-uid process's environment, ADR 0031's E28), so this HTTP-only flag turns
"use `--token-file`" from advice into a rule `Scripts/mcp-proxy.py:load_http_settings`.
With it, a set `MCP_PROXY_TOKEN` refuses the start even beside `--token-file`
(`--require-token-file refuses a bearer token from MCP_PROXY_TOKEN; unset it
and use --token-file`), and so does a missing `--token-file`
(`--require-token-file requires --token-file`); without `--http` it is refused
like every HTTP-only flag. Each refusal is one `mcp-proxy:` stderr line and
exit 2. It was added in security review round 1 (T2) for the runner instance
below, whose launch line passes it; why it is still a relay is the
`--require-token-file` addendum of [[0027-the-proxy-relays-it-never-composes]].

**Every request, before its body.** A malformed header line, a wrong path, a
`Host` other than the loopback bind's own (checked on a loopback bind only), an
`Origin` not named by `--allowed-origin` (an absent one is accepted) and a bad
bearer are each refused before anything is read
`Scripts/mcp-proxy.py:_precheck`. The request line and headers must arrive
within `Scripts/mcp-proxy.py:_HTTP_HEADER_TIMEOUT_S` **in total**, each `recv`
getting only the time left `Scripts/mcp-proxy.py:_HeaderDeadlineReader`. Until a
request on the connection has passed the bearer check that total is the shorter
`Scripts/mcp-proxy.py:_HTTP_PREAUTH_TIMEOUT_S`, the router's pre-auth bound
(R-0089), so an unauthenticated peer gives its `--max-connections` slot back
sooner; an authenticated keep-alive connection gets the header bound for each
later request `Scripts/mcp-proxy.py:handle_one_request`. That is a mitigation
only: a peer that reconnects can still keep every slot busy. After the headers
are parsed the per-recv timeout is the header bound until the bearer check
passes, which no read uses, because the check reads only the parsed head
`Scripts/_mcp_httpfront.py:parse_request` (measured, R-0091). `Content-Type`
must be exactly `application/json` (a `;` parameter aside); a repeated
`Content-Type`, `Mcp-Session-Id` or `MCP-Protocol-Version` header is refused;
chunked bodies and batches are refused; an `initialize` without an id is
refused; and an id that is neither a string nor an integer is refused `-32600`
with id null, before any session is touched `Scripts/mcp-proxy.py:_post` —
stdio refuses it the same way `Scripts/mcp-proxy.py:_bad_request_id`.
The refusals the stdlib sends itself before any of these checks run (400, 414,
431, 501, 505) are fixed and body-less: the status table's reason phrase,
`Content-Length: 0`, `Connection: close`, `nosniff` and `no-store`, and never a
byte of the request line, method or a header `Scripts/mcp-proxy.py:send_error`.
Every refusal goes out with an HTTP/1.1 head even when the stdlib still flags the
request HTTP/0.9, which covers a bare two-word `GET` too
`Scripts/mcp-proxy.py:_refuse`.
A refusal sent before the body is read closes the connection, and on its own
that close came too early: a socket closed with request bytes still unread makes
the kernel send an RST, which broke the write of a client still sending its body
(EPIPE on 20 of 20 tries against the real proxy), so Node `fetch` (undici)
reported `fetch failed` instead of the 413, which reached an ai-soul user as a
misleading 503 retry. So the 415, the 413 and the 405 — the refusals sent after
the bearer check passed but before the body is read
`Scripts/mcp-proxy.py:_post` `Scripts/mcp-proxy.py:_refuse_405` — end in a
lingering close `Scripts/mcp-proxy.py:_linger`: the proxy flushes, shuts its
write side with `shutdown(SHUT_WR)` (the client gets the status and a FIN), then
reads and discards until EOF, until `Scripts/mcp-proxy.py:_HTTP_LINGER_BYTES`
(64 MiB) or until `Scripts/mcp-proxy.py:_HTTP_LINGER_S` (10 s, a TOTAL deadline
and not a per-recv one), whichever comes first, and only then closes. An
`Expect: 100-continue` client gets its final status with no `100`, sends no
body and closes, so its linger ends at once. Only a connection that
authenticated lingers `Scripts/mcp-proxy.py:_refuse`: the refusals
`Scripts/mcp-proxy.py:_precheck` sends before the bearer passes (400 for a
malformed header line, 404, 403, 401), the stdlib's own `send_error` and the
411 (there is no `Content-Length` to trust) close at once, so an
unauthenticated peer can never make the proxy read. The lingering close is
hand-written in this host, not in the generated `_mcp_httpfront.py` region:
[[llm-router]] refuses before the body the same way and carries its own
hand-written port of the linger since `323b66c`, with the same bounds and the
same authenticated-only rule `Scripts/llm-router.py:_linger`, and [[gpu-router]] carries a third hand-written port since `e3a15a5`, which also lingers after its 503 `queue_full` `Scripts/gpu-router.py:_linger`. `Expect: 100-continue` gets its interim
`100 Continue` only after the bearer, Origin/Host, media type and body cap pass,
just before the body is read, so a refused request gets its final status and no
100 `Scripts/mcp-proxy.py:handle_expect_100`; any other `Expect` value is ignored.
Connections, sessions and in-flight requests are capped (`--max-connections`,
`--max-sessions`, `--max-inflight`), and idle sessions are evicted after
`--session-idle` `Scripts/mcp-proxy.py:_HTTP_ONLY_FLAGS`.

**Answer modes.** Every `tools/call` is answered as `text/event-stream`: the
headers go out at once, a `: keepalive` comment follows every
`Scripts/mcp-proxy.py:_HTTP_KEEPALIVE_S` while the call waits, then progress
events and the response; no event carries an `id:` line, so the SDK never
treats a stream as resumable `Scripts/mcp-proxy.py:_stream_sse`. Every other
request is answered as JSON `Scripts/mcp-proxy.py:_answer_json`. A client that
disconnects does NOT cancel its call `Scripts/mcp-proxy.py:_disconnected`;
`notifications/cancelled` and DELETE do `Scripts/mcp-proxy.py:do_DELETE`. A
cancelled `tools/call` closes its stream with no response; `202` with no body is
kept only for a cancelled non-`tools/call` request.

**Running it for ai-soul.** Start
`python3 Scripts/mcp-proxy.py --http --config <config.json> --project-root <root>
--token-file <token> --port <N>` (`--port 0`, the default, picks an ephemeral
port; `--ready-file` reports it, written `0600` through a unique
`O_EXCL|O_NOFOLLOW` temp name in the same directory and replaced into place, so
a name planted beside it is never removed, followed or reused
`Scripts/_mcp_httpfront.py:_http_write_ready_file`, and an ordered shutdown
removes that file again while it still holds the proxy's own pid, never through
a symlink `Scripts/_mcp_httpfront.py:_http_remove_ready_file`), then point the SDK's
`StreamableHTTPClientTransport` at `http://127.0.0.1:<N>/mcp` — `127.0.0.1`, not
`localhost`, because the listener is IPv4-only — with
`Authorization: Bearer <token>` in `requestInit.headers`. Two client-side
timeouts bound a long call, and the proxy can lift neither. The SDK's own
request timeout is 60 s by default, and `: keepalive` comments are not progress
notifications and do not reset it, so long forge or jenkins calls need
`timeout` and/or `resetTimeoutOnProgress` on the ai-soul side (progress is
forwarded, so reset-on-progress is effective). Node's `fetch` (undici) is
ASSUMED, not verified, to default to a 300 s `headersTimeout` and `bodyTimeout`;
the immediate SSE headers and the keepalive comments keep both from firing
however long the call runs. The proxy's own per-child call timeout is
independent of both.

## How it is tested

The `mcp_proxy` suite `tests/test_mcp_proxy.py` drives the proxy live as a
subprocess over stdio and Streamable HTTP in front of an adversarial stub child
`tests/files/mcp_proxy/tf_stub_child.py`, which crashes, stalls, floods,
pollutes its stdout, paginates, emits progress after its result and asks the
proxy for sampling on command; nothing imports it. The groups follow the shape
above: config refusals in-process `tests/test_mcp_proxy.py:group_a` (A14:
`MCP_PROXY_FRAME_LIMIT` in the built child environment, a config `env` naming
it refused), eager start and the duplicate refusal
`tests/test_mcp_proxy.py:group_b` (B8: a live child sees
`MCP_PROXY_FRAME_LIMIT` equal to its `frame_limit`, the default when unset;
A14 and B8 run red first, 2 of 2), routing
`tests/test_mcp_proxy.py:group_c`, the cancel forwarded with the child's own id
`tests/test_mcp_proxy.py:group_d`, progress mapping
`tests/test_mcp_proxy.py:group_e`, death, backoff and the restart budget
`tests/test_mcp_proxy.py:group_f`, framing `tests/test_mcp_proxy.py:group_g`,
`call_timeout` `tests/test_mcp_proxy.py:group_h`, orphan-free shutdown
`tests/test_mcp_proxy.py:group_i`, the HTTP front in three groups
`tests/test_mcp_proxy.py:group_j` `tests/test_mcp_proxy.py:group_j_hardening`
`tests/test_mcp_proxy.py:group_j_strict` (group J's J50 pins
`--require-token-file` refusing `MCP_PROXY_TOKEN`, even beside `--token-file`
`tests/test_mcp_proxy.py:j50_require_token_file`, and J51-J54 pin the lingering
close `tests/test_mcp_proxy.py:j51_linger`: an oversize body written whole
before the client reads still gets its 413, 415 or 405 with no send error, an
`Expect: 100-continue` 413 is answered at once, an unauthenticated 401 does
not linger, and the byte cap, the deadline and EOF each end the drain with a
FIN to the client, driven in-process with both constants shrunk
`tests/test_mcp_proxy.py:j54_linger_bounds`; all four were run red first), static AST rules over the proxy source
`tests/test_mcp_proxy.py:group_k`, the opt-in relist
`tests/test_mcp_proxy.py:group_m` — M1-M11: the bool-only key, the default off
and byte-identical, a refreshed description, a changed name set disabling, a
failure served stale and still rate-bounded, coalescing, the min interval, the
HTTP front, a list during a restart, and the relist task cancelled on stop — and
sandbox hygiene `tests/test_mcp_proxy.py:group_l`, which runs after group M so
its snapshot sees every fixture write. Its case count is declared once, in
`tests/run.py:SUITES` (130 since A14 and B8 moved it from 128), and checked
against the run; the per-group detail is the
suite's row in [[tests]].

The proxy also sits in every fleet gate, each of which turns red on an
undeclared `mcp-*.py`: its own row in the read-loop, cancel, wire-log,
handler-crash and protocol-version tables, the 3.10+ API scope of the
dependency gate `tests/test_py_deps.py:NEW_39_SCOPE`, and one smoke row that
runs it with ONE stub child exposing ONE tool, so the fleet's one-tool
invariant still holds there `Scripts/_mcp_smoke_test.py:SERVERS`. That row makes
`Scripts/` depend on the stub through the repo layout: without `tests/` the
stub fails to start and the smoke harness reports SKIP, not FAIL.

## Declared limits

The module docstring lists what is accepted rather than gated
`Scripts/mcp-proxy.py`, and [[0027-the-proxy-relays-it-never-composes]] carries
the reasoning and the review findings left unfixed on purpose. The ones a user
of the proxy meets first:

- A restarted child whose tool **names** are unchanged but whose schemas changed
  is not detected; only the name set is compared. A relist child picks such a
  change up on the next `tools/list` past the min interval.
- With a relist child configured, an upstream `tools/list` can take up to the
  relist timeout longer when that child is slow to list.
- A disconnect is not a cancel, so up to `--max-inflight` abandoned calls can
  keep children busy until they finish or hit their call timeout.
- The lingering close is bounded, not free: an authenticated client that is
  refused 413, 415 or 405 and then neither stops writing nor closes holds a
  handler thread and a `--max-connections` slot for up to
  `Scripts/mcp-proxy.py:_HTTP_LINGER_S` (10 s) and can make the proxy read and
  discard up to `Scripts/mcp-proxy.py:_HTTP_LINGER_BYTES` (64 MiB). An
  unauthenticated peer cannot trigger it. A body larger than the byte cap is
  closed as before, so its client can still miss the status.
- There is no TLS: with `--allow-remote` the bearer travels in plaintext, so a
  non-loopback bind belongs on a VPN interface, never a public one. There is no
  failed-auth throttling, and the token is checked by length, charset and
  distinct characters, never by entropy.
- One token is one principal: sessions are not bound to the token that opened
  them.
- Child-side and HTTP logging are outside the fleet's wire-log gate; they are
  structure-only by construction and gated by the proxy's own suite instead,
  and children inherit the proxy's stderr unfiltered.
- A child reply refused by the strict parse (`NaN`, `Infinity`, an integer
  literal over 4300 characters) is dropped like any non-JSON line, so the call
  it answered waits for its `call_timeout` rather than failing at once.
- A grandchild that put itself in its own session survives the group sweep.
- `MCP_PROXY_FRAME_LIMIT` is overwritten, never min'd: a proxy behind a proxy
  passes its own child's frame, not the smaller of the two. It is inherited by
  the child's whole subtree, so a grandchild that also reads it (an unrelated
  stdio mcp-sandbox) sees this proxy's value ([[mcp-sandbox]], V1 and V3,
  owner-accepted).
- The ready file's removal is best effort: a file another writer puts in its
  place between the pid read and the unlink is removed unseen, and SIGKILL, or
  any exit that skips the ordered shutdown, leaves the file behind with a dead
  pid.
- The ready file's directory and the `--log-file` path are the operator's
  choice: the directory's mode is not checked, and a FIFO at the log path can
  block the open, which refuses a symlink or anything but a regular file this
  euid owns only once it returns `Scripts/mcp-proxy.py:_configure_logging`.
