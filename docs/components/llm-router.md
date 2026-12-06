---
name: llm-router
type: component
status: active
title: llm-router — an Anthropic Messages router for Claude Code
description: The stdlib-only HTTP server between Claude Code and several kinds of LLM backend -- an Anthropic Messages front that routes each request by its exact model string to a passthrough, llama.cpp, Mistral, codex, openai, sdcpp (a local stable-diffusion.cpp sd-server, image routes only) or rawllm (an inferNO-style server, typically behind a gpu-router, relayed raw on the OpenAI chat, embeddings and rerank endpoints and on /v1/messages) adapter, codex and openai speaking the OpenAI Responses API through one profile table; its command line and login subcommand, its 0600 JSON config and the OAuth write-back into it, the per-kind header allow-list and llama.cpp quirk rows, reasoning across kinds, images per kind and the route's vision key, the OpenAI-shaped image generation and edit endpoints behind the route's modality key, the raw LLM relay with its body caps and in-flight cap, a tool call cut off by the output cap dropped with the answer ending max_tokens, the opt-in Responses route options max_output_tokens, parallel_tool_calls and capture_dir, the structure-only request-shape and terminal-event debug lines, the inbound and outbound security rules and the upstream-failure line that names a translator's own refusal, how it is tested and what it declares rather than gates.
sources:
  - Scripts/llm-router.py
  - Scripts/_mcp_oauth.py
  - Scripts/_mcp_httpfront.py
  - tests/test_llm_router.py
  - tests/files/llm_router/README.md
verified:
  commit: e3a15a5
  date: 2026-11-30
links:
  - 0028-route-by-model-translate-at-the-edge
  - mcp-proxy
  - 0027-the-proxy-relays-it-never-composes
  - scripts
  - tests
  - generated-regions
  - security-review-20261007-123500
  - 0011-a-truncated-payload-carries-the-first-cookie
  - 0014-a-canonical-source-is-a-domain
  - 0015-ambiguity-is-the-defect
  - 0017-a-silent-zero-is-the-defect
  - 0024-pure-python-39-and-the-stdlib
  - 0025-generate-do-not-import
  - 0029-the-http-front-is-a-domain
  - gpu-router
  - 0035-one-gpu-several-apps
---

# llm-router

`Scripts/llm-router.py` is one HTTP server that Claude Code talks to instead of
Anthropic. It accepts the Anthropic Messages API on two paths, lists its routes
on `GET /v1/models`, looks the
request's `model` up in its JSON config, and forwards the call to the backend
that route names — relayed as-is (`passthrough`), with llama.cpp's deviations
repaired (`llamacpp`), translated to and from Mistral's chat-completions API
(`mistral`), or translated to and from the OpenAI Responses API, on the
ChatGPT-subscription endpoint over OAuth (`codex`) or on the platform endpoint
with an API key or a Sign-in-with-ChatGPT login (`openai`) — or, for the image
endpoints only, to a local stable-diffusion.cpp `sd-server` (`sdcpp`) — or,
relayed raw and never translated, to an inferNO-style OpenAI/Anthropic server,
typically a [[gpu-router]] llm app (`rawllm`)
`Scripts/llm-router.py:KIND_CLASSES`. The OAuth backends are logged in once by
the `login` subcommand, and the router keeps their refresh tokens current in
the same config file. Every answer the client sees is
Anthropic-shaped: a JSON body, an SSE stream that always closes its envelope, or
the `{"type":"error","error":{...}}` envelope `Scripts/llm-router.py:_rt_error_body`
— except on the two OpenAI-shaped image endpoints, `POST /v1/images/generations`
and `POST /v1/images/edits`, which serve the routes marked `"modality": "image"`
and answer their errors in the OpenAI envelope
`Scripts/llm-router.py:_rt_openai_error_body` (see *Image endpoints* below), and
except on the raw LLM endpoints `POST /v1/chat/completions`, `/v1/embeddings`
and `/v1/rerank`, which serve `rawllm` routes only, relay the upstream's own
answer and answer their own errors in the OpenAI envelope too (see *Raw LLM
relay* below).
It is pure Python 3.9 and the standard library
([[0024-pure-python-39-and-the-stdlib]]), and it is not an MCP server.

This page is the *shape*. Why the router routes by model and translates at the
edge, why its HTTP front began as a declared copy of [[mcp-proxy]]'s, and every
alternative that lost, is frozen in
[[0028-route-by-model-translate-at-the-edge]]; why the identical part was later
lifted into `Scripts/_mcp_httpfront.py` is [[0029-the-http-front-is-a-domain]];
where it sits among the repo's scripts is [[scripts]].

## The shape

**One validated request, one route, one adapter.** The front reads the body
once and builds an `InboundRequest` — the model, a non-empty `messages` list of
`user` / `assistant` turns (plus text-only `system` turns after the first,
which Claude Code sends mid-conversation; each kind places them its own way,
below), `stream`, `max_tokens`, `tools` checked to the
minimum the router relies on, everything else untouched
`Scripts/llm-router.py:_rt_parse_inbound`. The route is the **exact** model
string, then the config's `default`, else a 404 `not_found_error`
`Scripts/llm-router.py:_rt_route`. The backend's kind picks one adapter
instance from `Scripts/llm-router.py:ADAPTERS`; the adapter classes, with their
header tables and route options, are `Scripts/llm-router.py:KIND_CLASSES`. Both,
with the kind enum, the reserved kinds and the kind-and-auth-mode to profile
map, derive from one kind registry, one row per kind, refused at import if a
row is inconsistent `Scripts/llm-router.py:_RT_KIND_TABLE`
`Scripts/llm-router.py:_rt_check_kind_table`; a new kind is one row, except that
mistral's two auth special cases are still code.

**The file is eight units, and four of them are pure.** The module docstring
lists them: errors and shared helpers, config, inbound, the SSE toolkit,
adapters, the outbound transport, the HTTP front, the entry point
`Scripts/llm-router.py`. Units 2-5 reference no socket, TLS, HTTP, `select`,
clock or thread name, so every translator is sans-IO — `begin` / `feed(line)` /
`finish` / `fail` / `ping` each return bytes `Scripts/llm-router.py:Adapter` —
and the translators are tested in-process with literal input and output.

**The endpoints.** `/v1/messages`, `/v1/messages/count_tokens`,
`/v1/images/generations`, `/v1/images/edits`, `/v1/chat/completions`,
`/v1/embeddings` and `/v1/rerank` take POST, `/v1/models` and
`/v1/models/{id}` take GET; there are no other paths
`Scripts/llm-router.py:_ENDPOINTS` `Scripts/llm-router.py:_rt_front_endpoint`.
On the messages paths the only query strings accepted are none and `beta=true`
`Scripts/llm-router.py:_RT_ALLOWED_QUERIES`, on the image and raw LLM paths none
at all `Scripts/llm-router.py:_RT_IMAGE_ALLOWED_QUERIES`
`Scripts/llm-router.py:_RT_OPENAI_ENDPOINTS`; anything else is a 404. On the
models paths the query keys `limit`, `before_id`, `after_id`, `beta` and
`modality` are accepted, the first four with any value and ignored, any other key
is a 400 `Scripts/llm-router.py:_RT_MODELS_QUERY_KEYS`. Every other method — `OPTIONS`
and `HEAD` included, since there is no CORS — passes the same precheck and is
then a 405 with `Allow: POST` on a messages or image path and `Allow: GET` on a
models path `Scripts/llm-router.py:_refuse_405`, ended by the lingering close
described under Security.

**The model list is the config.** `GET /v1/models` answers 200 with the
Anthropic list shape — `data`, `has_more` (always `false`), `first_id`,
`last_id` (`null` when there is no route) — plus the OpenAI list's
`"object": "list"`, holding one
`{"type": "model", "id", "display_name", "created_at"}` per route key in config
order, followed by the OpenAI model fields `"object": "model"`, `created` (the
same start time as whole epoch seconds, an integer), `"owned_by": "llm-router"`
(fixed, never a backend name) and the route's `modality` (`chat`, `image`, `embedding` or `rerank`),
then the route's advertised `max_input_tokens` and `max_tokens` and a
`context_window` equal to `max_input_tokens` (each `null` when the route sets
none), and after them, on an image route and only when the route configures
them, `sizes` (a list) and `default_size` (a string), each key absent rather
than `null` otherwise (see *Advertised sizes* under Image endpoints), and then, on
every image route, `edit_formats` (see *Advertised edit formats*), a key no other
modality carries `Scripts/llm-router.py:_rt_edit_formats`; `display_name` is the route's own or else the key, and `created_at` is
the router's start time in UTC to the second, read from the same clock reading
as `created` `Scripts/llm-router.py:_rt_model_entry`
`Scripts/llm-router.py:_RouterHttpServer`. The `default` route has no name
and is never listed `Scripts/llm-router.py:_rt_models_list`. `?modality=chat`,
`?modality=image`, `?modality=embedding`, `?modality=rerank` or `?modality=all` keeps only that kind of route; without it
every route is listed, image routes included, because the OpenAI SDK's
`models.list()` sends no query — so Claude Code's model picker, which sends none
either, shows a configured image route too. A repeated, blank or other
`modality` value is a 400 `Scripts/llm-router.py:_rt_models_modality`.
`GET /v1/models/{id}` answers the one entry whose route key equals the
percent-decoded single path segment exactly, a chat or an image route alike and
in the same shape (a valid `modality` query does not filter it), else a 404
`not_found_error` that does not echo the id `Scripts/llm-router.py:_get_models`. Both pass the same
precheck as a POST, read no body — a `Content-Length` above 0 is a 400,
`Transfer-Encoding` the POST framing 411 — and never contact a backend.

**The messages paths' body.** The body must carry one `Content-Type`
whose media type is `application/json` (parameters such as `charset` are
ignored; the body is always decoded as UTF-8), framed by exactly one decimal
`Content-Length` no larger than `--body-limit`; `Transfer-Encoding` is a 411
`Scripts/llm-router.py:_post`. The body must be a JSON object with finite
numbers only — `NaN`, `Infinity` or a literal that overflows to one is a 400
`Scripts/llm-router.py:_rt_loads`, so is a key repeated in one object (the key
is not named), and so is an integer literal longer than
`Scripts/llm-router.py:_RT_INT_LITERAL_LIMIT` digits, refused before `int()`
can spend quadratic time on it on a Python without its own digit limit
`Scripts/llm-router.py:_rt_bounded_int` — and `max_tokens` is an integer from 1 to
`Scripts/llm-router.py:_RT_MAX_TOKENS_LIMIT` (1000000).

**The media type is per endpoint.** The 415 rule reads one table: the messages
paths and `/v1/images/generations` take `application/json` only,
`/v1/images/edits` takes `application/json` or `multipart/form-data`; any other
media type, and a `Content-Type` sent twice, is a 415 naming the accepted set
`Scripts/llm-router.py:_RT_ENDPOINT_MEDIA` `Scripts/llm-router.py:_post`. 415
means only "this media type is not taken here": a multipart body whose
`boundary` is missing, repeated or malformed is a 400 from the image parser.
A `multipart/form-data` `Content-Type` on `/v1/messages` is not a 415 but a 400
`malformed header`, because the stdlib's header parser records multipart defects
for a header block that has no body, and only the image paths tolerate those
(*Image endpoints* below); case Q5 pins that as stdlib-dependent
`tests/test_llm_router.py:group_q`.

**Response head first, then decide.** The router writes its own head only once
the upstream status (and, for a stream, its `Content-Type`) is known: a non-2xx
upstream on a stream request is a JSON error envelope, never a 200 event stream
carrying an error, and a 2xx that is not `text/event-stream` is a 502
`Scripts/llm-router.py:_relay_stream`. A non-stream answer is read whole under
`Scripts/llm-router.py:_UPSTREAM_BODY_LIMIT` and mapped by the adapter; a 429's
`Retry-After` is relayed when it is all digits
`Scripts/llm-router.py:_relay_json`. The event-stream requirement is the
adapter's `stream_policy`: the codex and `openai`-OAuth profiles accept a 2xx
with no `Content-Type`, because codex sends none on a streamed answer
`Scripts/llm-router.py:_rt_responses_profiles`.

**One send, at most three times.** The upstream request goes out through one
`_rt_send` call inside a loop that may resend twice: once after an OAuth
backend's 401 has forced a token refresh, and once after a 400 the adapter
learned from — an unsupported sampling parameter (`openai` with an API key) or
an unsupported `reasoning_effort` (`mistral`); both 400s are read before any
byte reaches the client, so the stream path learns too, and a request gets one
learn retry whichever it is `Scripts/llm-router.py:_post`. Only a 400 body up to
`Scripts/llm-router.py:_RT_LEARN_BODY_LIMIT` (64 KiB) is parsed for a learn; a
larger one is still read under the non-stream bound and relayed, never learned
from.

**One writer, one pump.** The handler thread is the only thread that writes to
the client. A streaming request adds exactly one reader thread, the upstream
pump, which reads lines into a byte-bounded queue and closes the upstream itself
`Scripts/llm-router.py:_rt_pump` `Scripts/llm-router.py:_RtByteQueue`. The
handler waits on the queue in one-second ticks and, in order, checks shutdown,
upstream silence past the backend's `idle_timeout`, the item, an `event: ping`
when nothing has been written to the client for
`Scripts/llm-router.py:_PING_INTERVAL_S`, and a client-EOF poll
`Scripts/llm-router.py:_relay_loop` `Scripts/llm-router.py:_rt_client_gone`. A
stream that fails after its head is one `event: error` and a close, never a
`message_stop`. The pump is unblocked with `shutdown(SHUT_RDWR)` on the recorded
upstream socket, never `close()`, and is joined before the connection slot is
released — the reasoning and the measurements are ADR 0028's.

**The model echo.** Translated and normalized answers (mistral, codex, openai; llamacpp's
`message_start` and non-stream body) carry the model string the client
requested, on the default route too; passthrough rewrites nothing in the
response `Scripts/llm-router.py:LlamacppRelay`
`Scripts/llm-router.py:MistralStreamTranslator`.

**Error mapping is two tables.** The status the router answers maps to its
Anthropic error type `Scripts/llm-router.py:_STATUS_TO_TYPE`; an upstream
non-2xx maps to the router's status — 401 and 403 to 502, 422 to 400,
502/503/504 to 529, anything unlisted to 502
`Scripts/llm-router.py:_UPSTREAM_STATUS`. An upstream 401 or 403 is reported as
"backend `<name>` rejected the router's credential", never as a 401 to Claude
Code, because a router 401 means only that the router token is wrong. The one
exception is an OAuth backend: its upstream 401 after the forced refresh, and a
refresh the token endpoint refuses as expired or revoked, are a 401
`authentication_error` naming the backend and the command that fixes it,
`llm-router.py login --backend <name>`, because only a fresh login can
`Scripts/llm-router.py:ResponsesAdapter` — the KD-16 deviation in
[[0028-route-by-model-translate-at-the-edge]]. An OAuth backend's upstream 403
keeps its mapped status but relays a fixed text, "backend `<name>` refused this
login (upstream 403)", never the upstream message. The Responses error codes the
router types itself (usage and rate limits as 429, an unsupported SIWC route as
403) are `Scripts/llm-router.py:_RT_RS_ERROR_CODES`.

The plumbing it shares with the fleet is generated, not imported: one
`_mcp_logging.py` region `Scripts/llm-router.py:_configure_logging` and, at the
head of the outbound-transport unit, the OAuth protocol from
`Scripts/_mcp_oauth.py` — PKCE, the authorize URL, the code, refresh and device
grants, the token answer and the ID token, the loopback callback listener —
with its transport and clock injected by the router, so the router keeps its
one sender and its one address policy ([[0014-a-canonical-source-is-a-domain]],
[[0025-generate-do-not-import]]), and the HTTP front's identical mechanism from
`Scripts/_mcp_httpfront.py` -- the header deadline reader, connection
admission, request-line hardening, the token check and the ready file -- with
the router's adaptations kept by hand ([[0029-the-http-front-is-a-domain]]).
`Scripts/llm-router.py` is a hand-declared
host of the generator `Scripts/amalgamate.py:DECLARED_HOSTS`
([[generated-regions]]). The address
classifier is a declared verbatim hand copy from `Scripts/_mcp_chrome.py`
`Scripts/amalgamate.py:HAND_COPY_REASONS`.

## Command line

Network settings are flags; routing and secrets are the config. There is no
`--config-json`: argv is visible in `ps`, and every config carries a secret
`Scripts/llm-router.py:_rt_parser`. Every server flag below except `--config`
has an optional top-level config twin of the same name with an underscore
(`bind`, `port`, `allow_remote`, `allowed_origin`, `ready_file`, `log_file`,
`debug`, `body_limit`, `max_connections`, `max_image_requests`,
`max_llm_requests`) `Scripts/llm-router.py:_RT_LISTENER_KEYS`. An explicit flag
wins, then the config key, then the default in the table; a repeated
`--allowed-origin` on the command line replaces the config's `allowed_origin`
list rather than adding to it `Scripts/llm-router.py:_rt_settings`.

| Flag | Default | Rule |
|---|---|---|
| `--config` | required | the JSON config below |
| `--bind` | `127.0.0.1` | an IPv4 literal; IPv6 and host names are refused; a non-loopback address needs `--allow-remote`. Repeatable: one listener per address, all on the one `--port`, which must then be explicit and not 0; any `--bind` flag replaces the config `bind` as a whole |
| `--port` | `0` (ephemeral) | `0`-`65535` |
| `--allow-remote` | off | allows a non-loopback `--bind` — a VPN interface, never a public one: `0.0.0.0` and any global address are refused even with it, while `100.64.0.0/10` (CGNAT, used by VPNs such as Tailscale) is accepted |
| `--allowed-origin` | none | repeatable; an exact `scheme://host[:port]`, http or https, no path, query or trailing slash |
| `--ready-file` | none | written `0600` and atomically after the bind: `{"port": N, "pid": P}` `Scripts/_mcp_httpfront.py:_http_write_ready_file`; removed on a clean shutdown while it still holds the router's pid `Scripts/_mcp_httpfront.py:_http_remove_ready_file`; a file left in place (another pid, not JSON, unreadable, a symlink) is logged at DEBUG by type only |
| `--body-limit` | 32 MiB `Scripts/llm-router.py:_ROUTER_BODY_LIMIT` | bytes, inside `Scripts/llm-router.py:_BODY_LIMIT_RANGE` (1 MiB to 256 MiB) |
| `--max-connections` | `Scripts/llm-router.py:_HTTP_CONNECTION_CAP` (32) | inside `Scripts/llm-router.py:_CONNECTION_CAP_RANGE` (1 to 1024); past it a connection gets a bare 503 and is closed. Chat and image requests share it |
| `--max-image-requests` | `Scripts/llm-router.py:_IMAGE_REQUEST_CAP` (4) | image requests in flight at once, inside `Scripts/llm-router.py:_IMAGE_REQUEST_RANGE` (1 to 64); one more is refused at once with a 429 and `Retry-After: 1`, before any upstream contact. It protects chat only while it is below `--max-connections`: a value not below it logs one startup WARNING `Scripts/llm-router.py:main` |
| `--max-llm-requests` | `Scripts/llm-router.py:_LLM_REQUEST_CAP` (8) | requests to a `rawllm` route in flight at once — the three raw LLM endpoints and `/v1/messages` to a `rawllm` route alike, since the slot is keyed on the backend's kind — inside `Scripts/llm-router.py:_LLM_REQUEST_RANGE` (1 to 64); one more is refused at once with a 429 `rate_limit_error` and `Retry-After: 1`, before any upstream contact. A value not below `--max-connections` logs one startup WARNING `Scripts/llm-router.py:main` |
| `--debug` | off | DEBUG logging to stderr |
| `--log-file` | none | log to a `0600` file; implies `--debug` |

The config is read first, then each option is merged (flag, config key,
default) and the merged result validated: the IPv4-literal and
non-loopback rules for `bind` run after the merge, so a config `bind` is refused
exactly like `--bind` `Scripts/llm-router.py:_rt_settings`.

**Several listeners.** `bind` may be a list and `--bind` repeated; the rules
then run on each address of the merged result: an IPv4 literal, a non-loopback
address only with `--allow-remote`, and even with it no unspecified or global
address. A repeated address is refused, and more than one address with port 0
or no port is refused (`several --bind addresses need an explicit port`),
because an ephemeral port is picked per socket; no refusal echoes an address.
One address, from a string or a one-element list, gives the same plain-string
setting, refusals and ready file as before `Scripts/llm-router.py:RouterSettings`.
`main` builds one server per address: the first is the primary, every later one
is constructed with `peer=` the primary and takes its shared state through
`Scripts/llm-router.py:_RouterHttpServer._SHARED` — the image and raw-relay
semaphores, the shutdown flag, the upstream socket registry, the token store
(so the OAuth write-back keeps a single writer), the drain condition, the start
time and the learned sampling and effort sets. Each listener keeps its own
socket, `loopback` flag (so the `Host` check follows the address it listens
on), `active` count and connection semaphore `Scripts/llm-router.py:_RouterHttpServer`.
A bind failure on any address closes the sockets already bound before the
one-line exit 2; the ready file is written after every bind with unchanged
content `Scripts/llm-router.py:main`. Logging is set up
only after that merge, because `debug` and `log_file` may come from the config,
so nothing logged while the config loads reaches `--debug` or the log file; a
config refusal is still one stderr line `Scripts/llm-router.py:main`. The listener is bound before anything
else starts; SIGTERM, SIGINT and SIGHUP handlers go in before the ready file is
written, so a supervisor that signals as soon as the file appears reaches the
ordered shutdown `Scripts/llm-router.py:main`. Exit 0 is a normal or
signal-initiated exit; exit 2 is a command-line, config or bind refusal, printed
as one `llm-router: <msg>` line on stderr that names the flag or field and the
rule, never the value `Scripts/llm-router.py:_rt_refuse` — the one exception
being a bind that fails at the socket, whose line names the address and port
that could not be bound (`cannot listen on <host>:<port>: <reason>`)
`Scripts/llm-router.py:main`.

**The ordered shutdown.** A POST accepted from then on gets a 529 and a live
stream gets one `event: error` "router shutting down"; every registered upstream
socket is shut down. Since R-0095 that is every upstream socket, a model call's
as well as a token POST's: each joins the registry before its TCP connect
`Scripts/llm-router.py:_rt_open_socket`, the TLS socket replaces it before the
handshake, and the resolve gives up within one `Scripts/llm-router.py:_RT_TICK_S`
`Scripts/llm-router.py:_rt_resolve`, so a stalled resolve, connect, handshake,
request write, response head or body read is interrupted
`Scripts/llm-router.py:_rt_track_add`. A model call so cut before its SSE head
— a non-stream call at any point, a stream still waiting for its head — is
answered 529 "router shutting down", whatever error the transport saw
`Scripts/llm-router.py:_RT_SHUTTING_DOWN`. A token write waiting on the config
flock gives up, keeping the token in memory
with one WARNING `Scripts/llm-router.py:_rt_config_lock`; running handlers are drained for at most
`Scripts/llm-router.py:_DRAIN_S`, the sum of every listener's `active` count;
then each listener is shut down and closed, the ready file is
removed if it still holds this process's pid, and the log handlers are flushed
`Scripts/llm-router.py:_rt_shutdown`.

**Pointing Claude Code at it.** Set `ANTHROPIC_BASE_URL` to
`http://127.0.0.1:<port>` — `127.0.0.1` rather than `localhost`, because the
listener is IPv4-only — and `ANTHROPIC_AUTH_TOKEN` to the config's
`auth_token`, which Claude Code sends as `Authorization: Bearer <token>`. On a
loopback bind the `Host` header must be `127.0.0.1:<port>` or
`localhost:<port>` `Scripts/llm-router.py:_precheck`. Leave
`ANTHROPIC_API_KEY` unset: the router token in `x-api-key` as well is refused
as a token in the wrong place. Claude Code routes by the model string it sends,
so the route keys must be those strings; `ANTHROPIC_MODEL`, the
`ANTHROPIC_DEFAULT_*_MODEL` variables and `CLAUDE_CODE_SUBAGENT_MODEL` set them,
and anything else falls to `default`. The `--help` epilog carries a worked
config, the run command and these variables, and reads the token with
`read -rs` and hands it to curl on stdin, so it never reaches an argv or the
shell history `Scripts/llm-router.py:_RT_HELP_EPILOG`.

**`login` — logging an OAuth backend in.** `llm-router.py login --config <file>
--backend <name>` logs in one backend whose profile uses OAuth (kind `codex`,
or `openai` with an `oauth` object) and writes its refresh token into that
backend's `oauth` object; it is dispatched before the server's parser, so the
server's flags are untouched `Scripts/llm-router.py:main`
`Scripts/llm-router.py:_rt_login_parser`.

| Flag | Default | Rule |
|---|---|---|
| `--config` | required | the router's config; the same 0600 rules |
| `--backend` | required | a backend of that config whose profile logs in with OAuth |
| `--device` | off | codex only: the device-code flow instead of the browser redirect |
| `--open-browser` | off | open the authorize URL in a browser (it is always printed) |
| `--timeout` | `Scripts/llm-router.py:_RT_LOGIN_TIMEOUT_S` (300 s) | seconds to wait for the login, inside `Scripts/llm-router.py:_RT_LOGIN_TIMEOUT_RANGE` (5-1800) |
| `--debug`, `--log-file` | off | as for the server |

The browser flow prints the authorize URL and waits for the redirect on a
loopback listener — codex on `127.0.0.1:1455` (plus `[::1]:1455` when it can),
`openai` on an ephemeral `127.0.0.1` port — or for the redirect URL pasted on
stdin, whichever comes first `Scripts/llm-router.py:_rt_login_browser`
`Scripts/llm-router.py:_rt_login_paste_reader`; every callback connection that
does not end the wait, one that sent no byte included, counts against the
listener's bad-connection budget
`Scripts/_mcp_oauth.py:_oauth_sync_accept_callback`. The device flow prints a code to
enter at the provider, beside a warning to enter it only for a login you just
started yourself (a code longer than 64 characters is refused), and polls at the
provider's interval
`Scripts/llm-router.py:_rt_login_device`. The `openai` login registers a
dynamic client, receives an issued `client_id` and a `host_id`, and checks the
ID token's issuer, audience (a multi-valued `aud` needs an `azp`, and an `azp`
must be the `client_id`), expiry and nonce and the granted scope before
anything is stored `Scripts/llm-router.py:_rt_oauth_check_answer`. `login`
exits 0 after the token is written and 2 on any refusal — a busy 1455 names
`--device` as the way out. A refused login prints its failure kind and an
allow-listed OAuth error code, never the provider's `error_description`, and a
transport failure one scrubbed line `Scripts/llm-router.py:_rt_login`.

## Config

One JSON file, read from a descriptor opened without following a symlink, which
must be a regular file owned by the effective user with no group or other
permission bits (`chmod 600`) `Scripts/llm-router.py:_rt_read_config_file`.
Duplicate keys are refused at every depth and every refusal names the JSON path
and the rule, never a value `Scripts/llm-router.py:load_config` —
[[0015-ambiguity-is-the-defect]]. An example with the three chat kinds:

```json
{
  "auth_token": "<router token: secrets.token_urlsafe(32)>",
  "backends": {
    "infernox": {"kind": "passthrough", "base_url": "http://192.168.1.20:8080", "allow_private": true,
                 "api_key": "<optional>", "auth_header": "x-api-key", "allow_cleartext_api_key": true,
                 "forward_headers": ["anthropic-version", "anthropic-beta"]},
    "llama":    {"kind": "llamacpp", "base_url": "https://llama.lan:8443", "allow_private": true,
                 "ca_file": "/Users/me/.config/llm-router/lan-ca.pem"},
    "mistral":  {"kind": "mistral", "base_url": "https://api.mistral.ai", "api_key": "<key>",
                 "connect_timeout": 10, "idle_timeout": 300}
  },
  "routes": {
    "claude-sonnet-4-5": {"backend": "mistral", "model": "mistral-large-latest",
                          "options": {"count_divisor": 4, "temperature": 0.3, "max_tokens_cap": 32768}},
    "claude-haiku-4-5":  {"backend": "llama", "model": "qwen3-coder",
                          "options": {"thinking_budget": 4096, "quirks_off": ["hoist-system"]}}
  },
  "default": {"backend": "infernox", "model": "local-model"}
}
```

The two route keys are assumptions: which model strings Claude Code actually
sends has not been measured yet (G-M3 in ADR 0028). `infernox` sends its key
over plain `http://` to a LAN address, which is why it sets
`allow_cleartext_api_key`; without it the loader refuses that backend. The
suite carries the same example with its placeholders filled in and requires
the loader to accept it (case A17) `tests/test_llm_router.py:group_a`.

The two Responses kinds, as backends and routes of the same file:

```json
"backends": {
  "codex":       {"kind": "codex", "oauth": {}},
  "openai-siwc": {"kind": "openai", "oauth": {}},
  "openai-key":  {"kind": "openai", "api_key": "<platform key>"}
},
"routes": {
  "gpt-6-astra": {"backend": "codex", "model": "gpt-6-astra",
                  "options": {"reasoning_effort": "high"}},
  "gpt-5.5":     {"backend": "openai-key", "model": "gpt-5.5", "options": {"temperature": 0.2}}
}
```

`"oauth": {}` means "not logged in yet"; `login` fills it. A codex or `openai`
backend needs no `base_url` — its profile row carries the default — and an
`openai` backend takes exactly one of `api_key` and `oauth`, which picks its
profile `Scripts/llm-router.py:_rt_cfg_profile`. The help epilogs carry
worked examples of both kinds, each loaded through `load_config`
`Scripts/llm-router.py:_RT_LOGIN_HELP_EPILOG`.

The `sdcpp` kind, a stable-diffusion.cpp `sd-server` that serves only the image
endpoints (no chat; sd-server has no authentication, so a backend without an
`api_key` sends no credential, and one with a key, for a bearer-checking front
such as [[gpu-router]], sends it as `Authorization: Bearer`):

```json
"backends": {
  "sd": {"kind": "sdcpp", "base_url": "http://192.168.2.245:8082", "allow_private": true}
},
"routes": {
  "sd-cpp-local": {"backend": "sd", "model": "sd-cpp-local", "modality": "image",
                   "options": {"max_n": 4, "max_pixels": 4194304}}
}
```

The address policy is the `llamacpp` one, with no exemption for the kind: a LAN
host needs `allow_private` (the `http://` URL requires it), a loopback sd-server
needs `allow_private` **and** `allow_loopback`. An `api_key` is optional on this
kind. Without one, `auth_header` resolves to `none`, and `authorization` or
`x-api-key` is refused by the rule that a header needs an `api_key`. With one,
`auth_header` must be omitted or `authorization` and resolves to
`authorization`; `none` or `x-api-key` beside a key is a config error naming
`backends.<n>.auth_header`. The key obeys every `api_key` rule below, the
non-loopback `http://` refusal and the difference from `auth_token` included,
and those run before the kind's own rule `Scripts/llm-router.py:_rt_cfg_backend`.
A keyed `sdcpp` backend points at one [[gpu-router]] sd app, with a `base_url` of
`http://<host>:<port>/m/<app>` and the gpu-router token as its key.

The `rawllm` kind, an inferNO-style OpenAI/Anthropic server relayed raw —
typically a [[gpu-router]] llm app, whose token is then the key (sent only as
`Authorization: Bearer`, by the same rule as a keyed `sdcpp` backend):

```json
"backends": {
  "gpu-llm": {"kind": "rawllm", "base_url": "http://127.0.0.1:8082/m/llm",
              "allow_private": true, "allow_loopback": true, "api_key": "<the gpu-router token>"}
},
"routes": {
  "Qwen3.8-Flash-Next": {"backend": "gpu-llm", "model": "Qwen3.8-Flash-Next"},
  "bge-m3": {"backend": "gpu-llm", "model": "bge-m3"}
}
```

A `rawllm` route is a chat route whose key equals its `model` (the body is
relayed untouched, so the upstream reads the client's `model`), takes no
options (its `ROUTE_OPTIONS` is empty, so any option is refused by name) and is
refused as the `default` route, since the raw endpoints find a route by exact
name only `Scripts/llm-router.py:_rt_cfg_route`. The address policy is the
`sdcpp` one: a LAN host needs `allow_private`, loopback `allow_private` and
`allow_loopback`, and a key over a non-loopback `http://` URL needs
`allow_cleartext_api_key` like any other key.

**Top level** — `auth_token`, `backends`, `routes`, `default`, plus the
optional listener and process keys of the command line's table
`Scripts/llm-router.py:_RT_LISTENER_KEYS`; any other key is refused by name
`Scripts/llm-router.py:_RT_TOP_KEYS`. Each listener key is validated at load with
its flag's own rule, so a bad value is refused even when a flag would override
it `Scripts/llm-router.py:_rt_cfg_listener`: `port` in
`Scripts/llm-router.py:_RT_PORT_RANGE`, `body_limit`, `max_connections`,
`max_image_requests` and `max_llm_requests` in the flags' ranges (a JSON
integer, never a boolean), `allow_remote` and `debug` real booleans,
`allowed_origin` a list of exact `scheme://host[:port]` strings, `bind` a
non-empty string without a NUL or a non-empty list of unique such strings, and
`ready_file` and `log_file` non-empty strings without a NUL (whether each `bind`
address is an IPv4 literal is checked on the merged result).

- `auth_token` (required): the router's bearer token, at least
  `Scripts/llm-router.py:_TOKEN_MIN_LEN` (32) printable ASCII characters with
  no whitespace, of which at least `Scripts/llm-router.py:_TOKEN_MIN_DISTINCT`
  (8) are distinct; a refusal of a weak token names `secrets.token_urlsafe(32)`
  `Scripts/llm-router.py:_rt_cfg_token`.
- `backends` (required, non-empty): name → backend. A name matches
  `^[a-z0-9][a-z0-9_-]{0,31}$` `Scripts/llm-router.py:_RT_BACKEND_NAME_RE`.
- `routes`: model string → route. A route name is 1-256 characters with no
  control character; `default` in any case is reserved, and two names equal
  after `casefold()` are refused.
- `default`: a route used when no route name matches. At least one route or a
  default is required.

**A backend** `Scripts/llm-router.py:_rt_cfg_backend`:

| Key | Default | Rule |
|---|---|---|
| `kind` | required | `passthrough`, `llamacpp`, `mistral`, `codex`, `openai`, `sdcpp` or `rawllm`; `anthropic` is reserved and refused `Scripts/llm-router.py:_KINDS` |
| `base_url` | required, except codex and `openai` (their profile row's) | `http` or `https`; no userinfo, query or fragment; path segments `[A-Za-z0-9._~-]` `Scripts/llm-router.py:_rt_cfg_base_url`. An `http://` URL requires `allow_private` |
| `allow_private` | `false` | admits private, ULA, CGNAT and site-local addresses, minus the metadata addresses and Teredo (see Security) |
| `allow_loopback` | `false` | admits loopback; requires `allow_private` |
| `ca_file` | none | an absolute path to a PEM CA, https only; replaces the system trust store for this backend `Scripts/llm-router.py:_rt_read_ca_file` |
| `api_key` | none | at least `Scripts/llm-router.py:_API_KEY_MIN_LEN` (16) printable ASCII characters, no whitespace, different from `auth_token`; required for `mistral`, refused for codex, optional for `sdcpp` and `rawllm` (sent as a bearer), and for `openai` the alternative to `oauth`. With an `http://` `base_url` it needs a loopback host (`localhost` or a loopback literal, never resolved) `Scripts/llm-router.py:_rt_is_loopback_host` or `allow_cleartext_api_key` |
| `oauth` | none | codex (required) and `openai` only: the login state, `{}` before the first `login`. Keys `Scripts/llm-router.py:_RT_OAUTH_PERSIST_KEYS` only — `refresh_token` (the token rule, at least 16 characters, different from `auth_token`), `account_id`, `expires_at`, and for `openai` the issued `client_id` and `host_id`; written by `login` and the router, never by hand in normal use `Scripts/llm-router.py:_rt_cfg_oauth` |
| `identity` | the omp row | codex only: overrides of `originator`, `user-agent` and `version` in `Scripts/llm-router.py:_RT_CODEX_IDENTITY`, each 1-256 printable ASCII characters `Scripts/llm-router.py:_rt_cfg_identity` |
| `auth_base_url` | the provider's | an OAuth profile only: where the token endpoint lives instead (tests, a proxy). The `base_url` rules, but `https` only, except an `http://` loopback host under `allow_private` and `allow_loopback`; with it the token endpoint inherits the backend's address policy and `ca_file`, without it the token endpoint is public-only with the system trust store |
| `allow_cleartext_api_key` | `false` | a JSON bool; `true` lets the `api_key` — or an OAuth profile's access token, the same opt-in — travel over a non-loopback `http://` URL in clear text — a LAN backend you accept that for. No effect without an `api_key` or an `oauth` |
| `auth_header` | `x-api-key` with an `api_key`, else `none` | `authorization`, `x-api-key` or `none`; anything but `none` needs an `api_key`; `mistral` and `openai` with an `api_key` use `authorization` only, and so do `sdcpp` and `rawllm` with an `api_key`; refused on an OAuth profile, whose credential comes from the token store |
| `forward_headers` | the kind's `DEFAULT_FORWARD` | lower-case names, each in the kind's `FORWARDABLE` (table below) |
| `connect_timeout` | `Scripts/llm-router.py:_CONNECT_TIMEOUT_S` (10 s) | resolve, connect and TLS handshake under one deadline (the resolver runs on a daemon thread joined with what remains of it; a late answer is a 504 and the thread is abandoned); `0 < x <= 3600` |
| `idle_timeout` | `Scripts/llm-router.py:_IDLE_TIMEOUT_S` (300 s) | per upstream read; `0 < x <= 3600`. It bounds the wait for an answer's head too, and is not a total deadline: a slow image model needs it raised on its backend |

**A route** — `backend` (a configured backend), `model` (the upstream
model id, 1-256 characters, no control character), `options`, validated by
the backend kind's `ROUTE_OPTIONS`, and the optional `display_name`, token
limits, `vision`, `modality` and, on an image route, `sizes` and
`default_size`; an unknown key or option is refused by name
`Scripts/llm-router.py:_rt_cfg_route` `Scripts/llm-router.py:_RT_ROUTE_KEYS`.

| Key | Default | Rule |
|---|---|---|
| `backend` | required | names a configured backend |
| `model` | required | the upstream model id; a string of 1-256 characters with no control character |
| `options` | `{}` | an object, checked by the kind's validators (table below) |
| `display_name` | the route key | a string of 1-`Scripts/llm-router.py:_RT_DISPLAY_NAME_LIMIT` (256) characters with no control character; shown by `GET /v1/models` only. Allowed on `default` too, where it is unused |
| `max_input_tokens`, `max_tokens` | none | integers from `Scripts/llm-router.py:_RT_TOKEN_LIMIT_MIN` to `Scripts/llm-router.py:_RT_TOKEN_LIMIT_MAX`; advertised by `GET /v1/models` (with `context_window`), never enforced |
| `vision` | `true` | a JSON boolean (`0`, `1`, `"false"`, `null` are refused by path); `false` makes the router answer 400 to any request holding an image block, never strip it — see *Images* under Backends `Scripts/llm-router.py:RouteSpec`. Allowed on `default` too |
| `modality` | `chat` | `chat`, `image`, `embedding` or `rerank` `Scripts/llm-router.py:_RT_MODALITIES`. `embedding` and `rerank` are accepted on a `rawllm` route only (any other kind: "kind X does not serve embedding routes"), refused on `default`, need `model` equal to the route key like every `rawllm` route, and refuse `sizes` and `default_size`; `/v1/embeddings` serves only `embedding` routes, `/v1/rerank` only `rerank` ones and `/v1/chat/completions` and `/v1/messages` only `chat` ones `Scripts/llm-router.py:_RT_RAW_ENDPOINT_MODALITY`. An `image` route is served by the two image endpoints only and needs a kind that lists `image` in its adapter's `MODALITIES` (`openai`, `sdcpp` — which serves nothing else, so an `sdcpp` route without `"modality": "image"` is refused — and the experimental `codex`), a backend that is not the `openai-oauth` profile ("image generation is not available with Sign in with ChatGPT tokens; use an api_key backend"), and, for every kind but `sdcpp`, a `model` equal to the route key, because the body is forwarded byte for byte and the upstream reads the client's `model` (sd-server ignores `model`, so an `sdcpp` route may name any upstream model). The key is refused on `default`, checked on the config path and not on the route's name, so a typo can never send a prompt to an image model `Scripts/llm-router.py:_rt_cfg_route` |
| `sizes` | none | an image route only (a chat route and `default` refuse it by path, "only allowed on a modality image route"): a non-empty list of at most `Scripts/llm-router.py:_RT_SIZES_LIMIT` (32) unique strings, each `auto` or `WIDTHxHEIGHT` with two to five digits per side and no leading zero, matched whole (`1024X1024`, `5x1024`, a padded or newline-terminated value are refused; the value is never echoed) `Scripts/llm-router.py:_rt_check_sizes` `Scripts/llm-router.py:_RT_SIZE_RE`. Advertised by `GET /v1/models` only, never enforced |
| `default_size` | none | an image route only: one string by the same grammar `Scripts/llm-router.py:_rt_size_ok`, a member of `sizes` when both are set, allowed alone. Advertised by `GET /v1/models` only, never added to a request |

| Kind | Option | Rule |
|---|---|---|
| passthrough | `temperature`, `top_p` | 0-2, 0-1; replace the client's values on `/v1/messages`, also when it sent none |
| llamacpp | `thinking_budget` | integer ≥ 1; the budget the `adaptive-thinking` quirk uses (8192 when unset) |
| llamacpp | `temperature`, `top_p`, `top_k` | 0-2, 0-1, integer ≥ 1; override the client's values (`sampling-override`) |
| llamacpp | `quirks_off` | a list of quirk names from the table below |
| mistral | `count_divisor` | integer 1-16, default 4; the count_tokens estimate's divisor `Scripts/llm-router.py:_rt_ms_estimate` |
| mistral | `temperature`, `top_p` | 0-2, 0-1; override the client's values |
| mistral | `max_tokens_cap` | integer ≥ 1; the client's `max_tokens` is cut to it |
| mistral | `reasoning_effort` | one of `Scripts/llm-router.py:_RT_MS_EFFORTS` (`none` to `max`); sent as is whatever the client's `output_config.effort` or thinking asks, and never remapped or learned |
| mistral | `reasoning_effort_map` | an object of at most seven pairs, each key and value one of the same efforts; rewrites the effort computed from the client's request (its `output_config.effort`, else its thinking) before it is sent, e.g. `{"low": "high", "xhigh": "high"}` for a model that takes only some `Scripts/llm-router.py:_rt_ms_opt_effort_map` |
| codex, `openai` | `count_divisor` | as for mistral, over the translated Responses body |
| codex, `openai` | `reasoning_effort` | one of `Scripts/llm-router.py:_RT_RS_EFFORTS` (`none` to `xhigh`); wins over the client's `output_config.effort` and over the effort its thinking budget maps to |
| codex, `openai` | `verbosity` | `low`, `medium` or `high`; sent as `text.verbosity` |
| codex, `openai` | `max_output_tokens` | integer 1-1048576; on the two openai profiles sent as `max_output_tokens` as is and wins over the client's `max_tokens` (and `max_tokens_cap`); on codex accepted at load but never sent (the ChatGPT backend refuses a caller-supplied output cap; the profile row's `output_cap` is False) and named once per route in a startup WARNING, never with its value `Scripts/llm-router.py:_rt_warn_dropped_options`; unset, the body is unchanged (the codex and OAuth profiles send none); never learned or retried on a 400 |
| codex, `openai` | `parallel_tool_calls` | `omit`, `true` or `false`; an explicit value wins over the client's `tool_choice.disable_parallel_tool_use`, `omit` sends no `parallel_tool_calls` key; unset, the key is `true` unless that flag is `true`; the `responses request` debug line shows the effective state as `parallel=1`, `0` or `omit` |
| codex, `openai` | `capture_dir` | an absolute path with no control character, checked at load `Scripts/llm-router.py:_rt_opt_abs_dir`; existence, symlink and mode are checked per request. Each upstream request's exact serialized body is written to `<capture_dir>/<route>.last.json` (the route name with every character outside `A-Za-z0-9._-` made `_`, cut to 64), mode 0600, through an `O_EXCL`/`O_NOFOLLOW` temp file renamed over the final name, so only the latest body per route is kept and a partial file is never visible `Scripts/llm-router.py:_rt_rs_capture`. A directory that is missing, a symlink or open to group or world skips the capture with one fixed-text WARNING, and a write failure is a fixed-text WARNING too: a capture never fails the request, and neither the path, the OS error nor the body is logged. Unset, nothing is written |
| `openai` with an `api_key` | `temperature`, `top_p`, `max_tokens_cap` | as for mistral; refused at load on the two OAuth profiles, which take no sampling |
| `sdcpp` | `max_n` | integer 1-8, default 4; the most images one request may ask for (`n`) `Scripts/llm-router.py:SdcppAdapter` |
| `sdcpp` | `max_pixels` | integer 65536-16777216 (4096 x 4096), default 4194304 (2048 x 2048); the most `width x height` a `size` may ask for. An edit must carry an explicit `WxH` `size` (absent or `auto` is a 400 `size: an explicit WxH is required on this route`): sd-server sizes an edit from the uploaded image when `size` is absent or `auto`, which would sidestep this limit, while a generation without `size` gets the server's own operator-set default. A `allow_prompt_args` option is reserved and refused as unknown |

`Scripts/llm-router.py:PassthroughAdapter` `Scripts/llm-router.py:LlamacppAdapter`
`Scripts/llm-router.py:MistralAdapter` `Scripts/llm-router.py:CodexAdapter`
`Scripts/llm-router.py:OpenaiAdapter` `Scripts/llm-router.py:SdcppAdapter`
`Scripts/llm-router.py:RawllmAdapter`

## Backends

**Headers: an allow-list per kind.** The upstream request's headers are built
from the backend, never copied from the client: `Content-Type:
application/json`, `Accept` (`text/event-stream` when streaming, else
`application/json`), `User-Agent: llm-router`, then each client header whose
name is in the backend's `forward_headers`, then the credential last
`Scripts/llm-router.py:_rt_upstream_headers`. The one exception to the fixed
`Content-Type` is an image request, whose adapter hands the header builder the
value the parser rebuilt from validated parts; the builder re-checks it against
the `content_type` rule of `Scripts/llm-router.py:_RT_HEADER_VALUE_RULES` and
answers a failure with a 502, as for a bad token
`Scripts/llm-router.py:Adapter`. `Accept-Encoding: identity` and
`Content-Length` are added by the one sender `Scripts/llm-router.py:_rt_send`.

| Kind | `FORWARDABLE` | `DEFAULT_FORWARD` | Credential |
|---|---|---|---|
| passthrough | `anthropic-version`, `anthropic-beta` | both | per `auth_header` |
| llamacpp | `anthropic-version` | `anthropic-version` | per `auth_header` |
| mistral | (none) | (none) | `Authorization: Bearer <api_key>` |
| codex | (none) | (none) | `Authorization: Bearer <access token>` from the token store, plus `chatgpt-account-id` and the omp identity headers |
| openai | (none) | (none) | `Authorization: Bearer` the `api_key`, or the access token of an OAuth login |
| sdcpp | (none) | (none) | `Authorization: Bearer <api_key>` with a key, else none |
| rawllm | `anthropic-version`, `anthropic-beta` | both, on `/v1/messages` only; each once, 1-`Scripts/llm-router.py:_RT_RAW_HEADER_LIMIT` printable ASCII characters | `Authorization: Bearer <api_key>` with a key, else none |
| anthropic | reserved: refused by the loader | — | — |

`Scripts/llm-router.py:_NEVER_FORWARD` lists the names no table may ever hold —
`authorization`, `x-api-key`, `host`, `cookie`, `content-length`,
`transfer-encoding`, `connection`, `origin` and the router-owned `accept`,
`accept-encoding`, `content-type`, `user-agent` — plus any `proxy-*` name, and
`Scripts/llm-router.py:_rt_check_forward_tables` checks every kind's tables
against it at import, so a bad table stops the router before it binds.

**passthrough** — an Anthropic-compatible upstream such as inferNO. Only
`model` is rewritten in the request; the body goes to `<base_url>/v1/messages`
(or `/v1/messages/count_tokens`), and the stream is relayed one whole event at a
time with its bytes unchanged `Scripts/llm-router.py:PassthroughAdapter`
`Scripts/llm-router.py:EventRelay`. Lines end at CRLF, LF or a bare CR, as in a
client's SSE parser, and a stream-leading UTF-8 BOM is dropped — the one byte
the relay changes `Scripts/llm-router.py:_rt_sse_split`. An upstream `:`
comment is not relayed; the handler's ping timer is the only source of `event: ping`. An upstream
`event: error` keeps its type when it is an Anthropic one and has its message
scrubbed.

**llamacpp** — llama-server's own `/v1/messages`, with its known deviations
repaired by registry rows `Scripts/llm-router.py:LLAMACPP_REQUEST_QUIRKS`
`Scripts/llm-router.py:LLAMACPP_EVENT_QUIRKS`. Each row is `(name, upstream
ref, fn)`, every function returns a new value, is idempotent and is a no-op on
conforming input, and a route switches a row off by name with `quirks_off`, so a
suspected upstream fix can be tried without a code change. count_tokens is
forwarded after the request quirks, so the count matches what `/v1/messages`
would send `Scripts/llm-router.py:LlamacppAdapter`.

| Row | Applies to | Upstream ref (unverified) | Repair |
|---|---|---|---|
| `tool-results-first` | request | llama.cpp #29482 | in each user message, `tool_result` blocks first, each group in its order |
| `hoist-system` | request | llama.cpp #27367 | a list `system` becomes one string joined with a blank line |
| `adaptive-thinking` | request | no adaptive type | `{"type":"adaptive"}` becomes `enabled` with `min(thinking_budget or 8192, max_tokens - 1)`; dropped when `max_tokens <= 1` |
| `sampling-override` | request | llama.cpp #27893 | the route's `temperature` / `top_p` / `top_k` win over the client's |
| `tool-use-input` | stream event and non-stream `content[]` | llama.cpp #22960 | a `tool_use` block start without `input` gets `"input": {}` |
| `error-shape` | `event: error`, and any event whose data is an object with an `error` key | llama.cpp error format | `{code, message, type}` (flat or nested) becomes the Anthropic envelope, typed through the two status tables, its message scrubbed |

An event a quirk changed is re-serialized; every other event is relayed byte for
byte `Scripts/llm-router.py:LlamacppRelay`. Line splitting and the BOM are
handled as for passthrough.

**mistral** — no Anthropic endpoint, so the request is translated to
`<base_url>/v1/chat/completions` and the answer back
`Scripts/llm-router.py:MistralAdapter`. The translation builds a **new** body
from an explicit key list, so an Anthropic field it does not name is dropped by
construction; system text becomes the first message, `tool_use` blocks become
`tool_calls` with JSON-string arguments, `tool_result` blocks become `tool`
messages (an orphan one a user text), a `tool` message directly followed by a
user message gets an assistant `"Done."` bridge, and a block type Mistral cannot
take is a 400 naming the type `Scripts/llm-router.py:_rt_ms_translate`. Tool
ids are a pure function of the request: a 9-alphanumeric Mistral id becomes
`toolu_lr` + those 9 characters and maps back exactly, every other id hashes to
9 base62 characters, so a resent history gets the same ids across restarts
`Scripts/llm-router.py:_rt_ms_tool_id_map`
`Scripts/llm-router.py:_rt_ms_anthropic_id`. In the stream, text deltas go out
as they arrive while tool-call deltas are buffered — their arguments, ids and
names bounded by `Scripts/llm-router.py:_RT_BUFFERED_TOOL_LIMIT` (8 MiB) and
their number by `Scripts/llm-router.py:_RT_BUFFERED_TOOL_COUNT` (128) — and
emitted whole, in index order, at the end of the turn
`Scripts/llm-router.py:MistralStreamTranslator`. A tool's `arguments` may come
as a JSON string or an object; it must amount to a JSON object with finite
numbers, and the client gets it re-serialized, compact and ASCII-escaped; a
list or anything else is an `event: error` (in a non-stream answer, a 502).
Arguments that do not parse are refused the same way unless the turn ended on
the output cap, `finish_reason` `length` or `model_length`: the cap cut that
call mid-arguments, so it is dropped and the answer ends `max_tokens`, or
`tool_use` when a complete call precedes it, because a tool block forces that
stop reason `Scripts/llm-router.py:MistralStreamTranslator.finish`. Under the
same two finish reasons the non-stream path drops every call
`Scripts/llm-router.py:_rt_ms_tool_use` rejects, a nameless one included,
where the stream still refuses a nameless call whose arguments parse
`Scripts/llm-router.py:MistralAdapter._message`.
count_tokens is never forwarded: it is a local estimate, the translated body's
UTF-8 bytes divided by `count_divisor` `Scripts/llm-router.py:_rt_ms_estimate`
— with every translated image part's data URL or url left out and a fixed
per-image charge added instead (see *Images* below); the same estimate stands
in for the usage a backend's stream omits.
A 422 answer's detail list is flattened to field names, never values
`Scripts/llm-router.py:_rt_ms_detail_names`. A mid-conversation `system` turn
is folded into the leading system message.

*The effort, shared by mistral, codex and openai.* One function computes it
`Scripts/llm-router.py:_rt_rs_effort`, first rule that answers wins: (1) the
route's fixed `reasoning_effort` option; (2) while `thinking.type` is
`adaptive` or `enabled`, the client's `output_config.effort` when it is one of
`Scripts/llm-router.py:_RT_OC_EFFORTS` (`low`, `medium`, `high`, `xhigh`,
`max`); (3) an `enabled` thinking's `budget_tokens` through the bands
`Scripts/llm-router.py:_RT_RS_EFFORT_BANDS`, `xhigh` above the last bound;
(4) `adaptive` thinking gives `medium`. Thinking absent or `disabled` gives no
effort whatever `output_config` says. An `output_config` that is not an object,
or an `effort` that is not a string of that set (an unknown level, another case,
a number, `null`), is ignored and the next rule decides — never a 400 — so a
level a newer client adds is harmless. Rule (2) exists because Claude Code
2.1.299, measured by a loopback capture on 2026-10-27, sends `thinking`
`{"type": "adaptive", "display": "omitted"}` with no `budget_tokens` and
`output_config.effort` in `low`|`medium`|`high`|`xhigh`|`max` (default `high`),
the same for passthrough, mistral and codex model names; with
`MAX_THINKING_TOKENS=0` the `thinking` key is absent while
`output_config.effort` stays — which rule (2)'s thinking condition turns into no
effort. The capture is recorded in the code's comments only
`Scripts/llm-router.py:_RT_OC_EFFORTS`, not as a fixture. The function may
return `max`; what each kind does with it is below. passthrough and llamacpp
compute no effort: `output_config` is forwarded as is, and no budget is mapped.

*Mistral reasoning.* The effort sent as `reasoning_effort` is the route's fixed
option when it has one, sent as is; otherwise the shared effort above — `max`
included, which is one of `Scripts/llm-router.py:_RT_MS_EFFORTS` — goes through
the route's `reasoning_effort_map`, then through what the router has learned
about the model, like any other computed effort
`Scripts/llm-router.py:_rt_ms_effort`; no thinking, or disabled thinking,
sends no key. Neither a `thinking` key nor a `reasoning_content` field is ever
sent, because Mistral refuses both. Mistral's thinking chunks come back as one
Anthropic thinking block whose signature is `lms1.` plus the base64 of
Mistral's own signature, the bare prefix when it sends none
`Scripts/llm-router.py:_rt_ms_signature`; stream and non-stream share one
content reader `Scripts/llm-router.py:_RtMsContent`. On replay the client's own
`lms1.` blocks become one thinking chunk ahead of the text; a foreign signature,
a `redacted_thinking` block or an undecodable signature is dropped and counted
in the `req` line's `dropped_thinking`.

*The learned effort.* Some Mistral models take only a few efforts and answer
any other with a 400 that lists the supported ones. The router parses that list
`Scripts/llm-router.py:_RT_MS_EFFORT_REFUSED_RE`, remembers it per backend and
upstream model for the life of the process
`Scripts/llm-router.py:_RouterHttpServer`, and resends once with
the nearest supported effort — never `none` while thinking was asked for, a
tie going to the higher, `none` only when it is all the model takes
`Scripts/llm-router.py:_rt_ms_effort_remap`; later requests are remapped up
front. The fixed `reasoning_effort` option is never remapped: its 400 is
relayed. One INFO line `reasoning_effort learned: ...` marks each change of a
learned set, and the `req` line's `effort=` field shows the effort sent
whenever the map or the learned set changed it
`Scripts/llm-router.py:_rt_log_summary`.

**codex and openai** — one adapter, `ResponsesAdapter`, translates to and from
the OpenAI Responses API, and every difference between the three wire dialects
is a row of `Scripts/llm-router.py:_rt_responses_profiles`, never a kind branch:

| Profile | Picked by | Endpoint | Sampling | Event-stream type required | Tools sent as |
|---|---|---|---|---|---|
| `codex` | kind codex | `https://chatgpt.com/backend-api` + `/codex/responses` | no | no | functions |
| `openai-oauth` | kind openai with `oauth` | `https://api.openai.com` + `/v1/responses` | no | no | one namespace tool, `claude_code` |
| `openai-apikey` | kind openai with `api_key` | the same | yes | yes | functions |

The codex row also sends the account header, `OpenAI-Beta:
responses=experimental` and the omp client identity — the `originator`,
`User-Agent` and `version` that client sends, measured from its release and
overridable per backend `Scripts/llm-router.py:_RT_CODEX_IDENTITY`
`Scripts/llm-router.py:ResponsesAdapter`. The request body is
built new from an explicit key list `Scripts/llm-router.py:_rt_rs_translate`:
system text becomes `instructions` (a mid-conversation `system` turn a
`developer` input item in place), `tool_use` / `tool_result` become
`function_call` / `function_call_output` items whose ids are a pure function of
the Anthropic ids, a tool's JSON-schema `pattern` holding a lookaround or a
backreference is dropped because the upstream refuses it, and a schema nested
deeper than `Scripts/llm-router.py:_RT_RS_SCHEMA_DEPTH_LIMIT` (64) levels is a
400 naming the tool's `input_schema`
`Scripts/llm-router.py:_rt_rs_schema`, `store` is false, and the `prompt_cache_key` is a hash of the backend and the
client's `metadata.user_id` (else the first user text), so a resumed
conversation lands on the same upstream cache
`Scripts/llm-router.py:_rt_rs_cache_key`. The upstream is **always**
asked for a stream; a non-stream client request runs the same translator into a
message collector over the whole answer `Scripts/llm-router.py:_RtMessageCollector`.
A function call naming a tool the request did not offer is refused like a
malformed one — a 502, or one `event: error` on a stream — and the name is not
echoed `Scripts/llm-router.py:ResponsesStreamTranslator`. The mistral
translator applies the same rule (review finding F26, R-0093) to its streamed tool-call deltas
before one is buffered and to a non-stream answer's `tool_calls`, so one
unoffered call refuses the whole answer, offered calls beside it included; the
offered set and the refusal text are shared
`Scripts/llm-router.py:_rt_offered_tools`
`Scripts/llm-router.py:_RT_UNOFFERED_TOOL`. passthrough and llamacpp are
exempt by declaration: they relay the backend's own Anthropic `tool_use` blocks
and never mint one.
A `function_call` whose `arguments` do not parse, or whose item status is
`incomplete`, is held back at `response.output_item.done` and counted, because
only the terminal event says whether the output cap cut it
`Scripts/llm-router.py:ResponsesStreamTranslator._on_item_done`.
`response.incomplete` with reason `max_output_tokens` drops it and ends
`max_tokens` (`tool_use` after a complete call)
`Scripts/llm-router.py:ResponsesStreamTranslator._on_incomplete`;
`response.completed` or any other incomplete reason refuses the answer with
"backend returned malformed tool arguments"
`Scripts/llm-router.py:ResponsesStreamTranslator._on_completed`; and an EOF
before a terminal event is "backend ended the stream early", as for any stream
`Scripts/llm-router.py:ResponsesStreamTranslator.finish`. An `arguments` value
that is not a string is still refused at `output_item.done`. The non-stream
path runs the same translator, so it follows the same rule. Both kinds drop a
cut call because, in production, a model writing a tool call of about 25-30 KB
under `max_tokens` 8192 failed every turn on a codex and on a mistral route
with "malformed tool arguments", and the log line said only
`upstream_error_event`.
Responses streams get their own bounds: a line up to
`Scripts/llm-router.py:_RT_RS_SSE_LINE_LIMIT` (8 MiB), an event up to
`Scripts/llm-router.py:_RT_RS_SSE_EVENT_LIMIT` (16 MiB).
An upstream error code the router types itself maps to a fixed status and
Anthropic error type: the usage-limit, rate-limit and subscription-sharing
limit codes to 429 `rate_limit_error`,
`subscription_sharing_route_not_supported` to 403 `permission_error`, and
OpenAI's `server_is_overloaded` and `server_error` to 529 `overloaded_error`,
so a client retries instead of reading a fault of its own
`Scripts/llm-router.py:_rt_rs_error_codes`.

*Reasoning.* `reasoning.effort` is the shared effort (*The effort, shared by
mistral, codex and openai* above), except that `max`, which the Responses API
lacks, is sent as `xhigh` — clamped when the body is built, not in the shared
function `Scripts/llm-router.py:_rt_rs_translate`; without an effort the two
openai profiles send only the summary and codex sends no `reasoning` object at
all (the profile row's `bare_summary` is False, as oh-my-pi's codex transformer
omits it). With an effort the reasoning summary is always asked for.
A reasoning item comes back as a thinking block whose text is the summary and
whose signature carries the encrypted reasoning, `lrs1.<backend>.<content>`,
or as a `redacted_thinking` block when there is no summary
`Scripts/llm-router.py:_rt_rs_signature`. On replay a signature minted for the
same backend becomes a reasoning item again; another backend's, a foreign one,
one over `Scripts/llm-router.py:_RT_RS_SIGNATURE_LIMIT` or one beyond the
`Scripts/llm-router.py:_RT_RS_REASONING_CAP`-th is dropped and counted
`Scripts/llm-router.py:_rt_rs_unsign`.

*Sampling.* The two OAuth profiles send no `temperature` or `top_p` and report
what they dropped as `sampling_dropped=` on the `req` line. `openai` with an API
key sends them, and when a model answers 400 "Unsupported parameter" for one,
the router drops it for that backend and model for the life of the process and
resends once `Scripts/llm-router.py:_rt_unsupported_sampling`.

**Images.** The router decodes no image and knows nothing of a backend's
vision support (no mmproj or model probing); what an Anthropic `image` block
becomes is decided by the route's `vision` key first, then by the kind.

- *`vision: false`* — refused centrally, before any adapter runs, for every
  kind and on both POST paths (`/v1/messages` and count_tokens): a 400
  `invalid_request_error` naming the path of the first image — `system.N` in a
  top-level system list, `messages.I.content.J`, or
  `messages.I.content.J.content.K` inside a `tool_result` — and the route, never
  the image data, and no backend is contacted
  `Scripts/llm-router.py:_rt_parse_inbound`
  `Scripts/llm-router.py:_rt_first_image`. Refused rather than silently
  stripped: a route that declares it cannot see images must not answer as if
  the image had never been sent, the principle of
  [[0017-a-silent-zero-is-the-defect]].
- *passthrough and llamacpp* — forwarded untouched, in user turns and inside a
  `tool_result` alike; the backend takes images natively or refuses them itself
  `Scripts/llm-router.py:PassthroughAdapter`
  `Scripts/llm-router.py:LlamacppAdapter`.
- *mistral* — a user-turn image becomes an `image_url` part
  `Scripts/llm-router.py:_rt_ms_image_part`. A `tool_result` holding at least
  one image becomes a tool message whose `content` is a list of `text` /
  `image_url` chunks in block order (same `is_error` and orphan shapes as the
  Responses kinds); without an image the content stays a string
  `Scripts/llm-router.py:_rt_ms_result_parts`. The route option
  `tool_result_images` (boolean, default `Scripts/llm-router.py:_RT_MS_TOOL_RESULT_IMAGES`)
  set to false restores the text `[image omitted]`
  `Scripts/llm-router.py:_rt_ms_result_text`. One live probe (2026-10-27,
  mistral-small-2603 and mistral-large-4) showed the model reads such an image;
  the docs do not promise it, the OpenAPI schema and mistral-common only permit it.
- *codex and openai* — a user-turn image becomes an `input_image` part
  `Scripts/llm-router.py:_rt_rs_image_part`. A `tool_result` holding at least
  one image becomes a `function_call_output` whose `output` is a **list** of
  `input_text` / `input_image` parts in block order (with `is_error`, `Error: `
  is put in front of the first text part, or a leading `Error:` part when the
  first part is an image; an orphan result's parts follow the orphan marker in
  the user message); a `tool_result` with no image keeps the plain string
  `output` it always had `Scripts/llm-router.py:_rt_rs_result_parts`
  `Scripts/llm-router.py:_rt_rs_translate`. The list form is a profile-row
  switch, `output_parts`, true on all three rows; a row set to false restores the
  string form with `[image omitted]` without a code change
  `Scripts/llm-router.py:ResponsesProfile`
  `Scripts/llm-router.py:_rt_check_responses_profiles`.
- *An image in an assistant turn* is a 400 naming the block type on mistral
  and on the Responses kinds, as any block they cannot take
  `Scripts/llm-router.py:_rt_ms_translate`.
- *An image in a top-level system list*, with `vision` true, is dropped by
  mistral, codex/openai and llamacpp's `hoist-system` row, which keep the text
  blocks only `Scripts/llm-router.py:_rt_ll_hoist_system`; passthrough relays it.

The local estimate (mistral, codex, openai) never counts an image's base64 or
url text: each translated image part's `image_url` is emptied before the body
is measured, and `Scripts/llm-router.py:_RT_IMAGE_TOKEN_ESTIMATE` (1500) tokens'
worth of bytes, `Scripts/llm-router.py:_RT_IMAGE_ESTIMATE_BYTES`, is charged per
image instead `Scripts/llm-router.py:_rt_strip_images`. That charge goes
through `count_divisor` like every other byte, so it is 1500 tokens only at the
default divisor 4 and about 750 at divisor 8 — a declared quirk, below. There
is no per-image size limit; an image counts against `--body-limit` like any
other byte.

## Image endpoints

Two OpenAI-shaped endpoints serve clients other than Claude Code: `POST
/v1/images/generations` (a JSON body) and `POST /v1/images/edits` (a
`multipart/form-data` body, or the JSON form whose images are `image_url`
objects). The router reads only `model` and a few guard fields, forwards the
client's bytes untouched, and relays a 2xx JSON answer untouched
`Scripts/llm-router.py:ResponsesImageAdapter`. Only kind `openai` with an
`api_key` serves them (and, experimentally, kind `codex`, and kind `sdcpp`,
whose answer is rebuilt, both below), through the
route key `modality` (route table above); every other kind inherits the
chat-only defaults of the image hooks `Scripts/llm-router.py:Adapter`. Why the design is a route marker, a raw relay and
a canonical-only sniffer, and what lost, is the image-endpoints addendum of
[[0028-route-by-model-translate-at-the-edge]].

**Routing is by exact name.** The sniffed `model` is looked up among the route
keys only, never the `default` route: an unknown model is a 404 `model_not_found`
`Scripts/llm-router.py:_rt_route_named`. A chat route on an image path is a 400
"route X is a chat model; use /v1/messages", and an image route on `/v1/messages`
or count_tokens a 400 naming the two image paths
`Scripts/llm-router.py:_rt_parse_image_inbound`
`Scripts/llm-router.py:_rt_parse_inbound`. `stream: true` is accepted on a route
whose adapter sets `IMAGE_STREAMING` (kind `openai` only, see "Streamed image
answers" below) and is otherwise a 400 "streaming is not supported yet", before
any upstream contact: that is what a `codex` or `sdcpp` image route answers
`Scripts/llm-router.py:Adapter`. The forwardable-header rule is
the chat path's, one shared helper `Scripts/llm-router.py:_rt_forwarded_headers`;
the `openai` kind forwards no client header.

**The envelope is OpenAI's on the image paths.** As soon as the precheck knows
the path is an image path, every refusal — the bearer 401, Host and Origin 403,
405, 411, 413, 415, the parser's 400s, the in-flight 429, an upstream failure —
is `{"error": {"message", "type", "param", "code"}}`, its `type` picked by the
status (`invalid_request_error`, `requests` for 429, `server_error` for 5xx;
a relayed upstream 400/404/413/422/429 may carry its own, see below)
and its `code` the caller's or the status's default (`invalid_api_key`,
`rate_limit_exceeded`) `Scripts/llm-router.py:_rt_openai_error_body`
`Scripts/llm-router.py:_rt_err`. The flag is reset for every request of a
keep-alive connection `Scripts/llm-router.py:handle_one_request`. Two refusals
come before the path is known and stay Anthropic-shaped: a header-defect 400 and
an unknown-path 404 `Scripts/llm-router.py:_precheck`.

**The sniffer is canonical-only.** Because the upstream reads the same bytes the
router vetted, any spelling the two could read two ways is a 400 naming a field
and a rule, never content — refused, never resolved
([[0015-ambiguity-is-the-defect]]) `Scripts/llm-router.py:_rt_image_fields`. It
is hand-written, since the stdlib's multipart parser left with `cgi` after 3.9
([[0024-pure-python-39-and-the-stdlib]]), and scans with `bytes.find` and
`bytes.count`, skipping a part it does not want without copying it
`Scripts/llm-router.py:_rt_image_multipart_fields`.

- *The `Content-Type`.* `application/json` (a parameter such as `charset` is
  dropped, since the upstream gets the rebuilt value), or `multipart/form-data`
  with exactly one parameter, `boundary`, once: 1-70 RFC 2046 characters, a token
  or quoted, no trailing space; a control character anywhere, a second or an
  extra parameter is a 400 `Scripts/llm-router.py:_rt_image_ctype`. The
  upstream is sent a value rebuilt from those parts, never the client's string:
  the boundary unquoted when it is all token characters, else quoted
  `Scripts/llm-router.py:_rt_image_canonical_ctype`.
- *Framing.* A delimiter is CRLF, `--` and the boundary (the first may open the
  body), followed by CRLF or `--`; a bare `--boundary` inside a line is data. A
  bare-LF delimiter anywhere — preamble, skipped file data, a field — is a 400, as
  is a part with an empty body whose header terminator would double as the next
  delimiter's CRLF; the closing delimiter is required and may be followed by one
  CRLF only.
- *Part headers.* Only `Content-Disposition` (exactly once, as
  `form-data; name="..."[; filename="..."]` in that spelling: no `name*=`, no
  percent-encoded or backslash-escaped name, a name of printable ASCII without
  `"`, `%` or `\`) and `Content-Type`; any other header — notably
  `Content-Transfer-Encoding`, which changes the bytes the upstream sees —, a
  repeat, a continuation line or a bare CR or LF is a 400. A text part may carry
  no `Content-Type`, an empty one, `text/plain` or `text/plain; charset=utf-8`
  and nothing else `Scripts/llm-router.py:_rt_image_part_head`.
- *Fields.* A wanted name must be a text part — a `filename` on it is a 400 — and
  appear once; its value is UTF-8 without control characters (the `prompt` may
  hold tab, CR and LF) `Scripts/llm-router.py:_rt_image_text_ok`. A part name that
  case-folds to a wanted name without being spelled exactly so (`Model`, `Stream`)
  is a 400 naming the lower-case field, as in the JSON form; a name that is not
  wanted is skipped whatever its case. In the JSON form
  `stream` must be a JSON boolean, `n` (and `output_compression`, where a kind asks
  for it) an integer and the rest strings, a repeated
  key is refused by the JSON loader, and a key that case-folds to a wanted name
  without being spelled so (`Model`, `STREAM`) is a 400
  `Scripts/llm-router.py:_rt_image_json_fields`.
- *Vocabularies.* `stream` exactly `true` or `false`; `n` 0-99 with no sign,
  space or leading zero; `output_format` one of `png`, `jpeg`, `webp`;
  `response_format` `b64_json` or `url`; `size` `auto` or `WIDTHxHEIGHT` with
  each side 1-99999 and no leading zero (`0x512` and `01024x1024` are refused);
  `output_compression`, which only kind `sdcpp` asks for, an integer 0-100
  `Scripts/llm-router.py:_rt_image_check_vocab`
  `Scripts/llm-router.py:_RT_IMAGE_WORDS`. `model` is required, 1-256 characters.
- *Caps.* At most `Scripts/llm-router.py:_RT_IMAGE_PART_CAP` (64) parts, a part
  header block of `Scripts/llm-router.py:_RT_IMAGE_PART_HEAD_CAP` (8 KiB), a field
  value of `Scripts/llm-router.py:_RT_IMAGE_FIELD_CAP` (4 KiB) and a prompt of
  `Scripts/llm-router.py:_RT_IMAGE_PROMPT_CAP` (32 KiB).

**The precheck tolerates three multipart defects.** A multipart `Content-Type`
makes the stdlib's header parser look for parts in a body it was never given and
record `NoBoundaryInMultipartDefect`, `StartBoundaryNotFoundDefect` and
`MultipartInvariantViolationDefect`. On an image path, and only when the
`Content-Type`'s main type is `multipart`, those three — matched by class name,
`email.errors` is not imported — are not a malformed header; any other defect
still is, and nothing changes on the other paths
`Scripts/llm-router.py:_RT_MULTIPART_DEFECTS` `Scripts/llm-router.py:_precheck`.

**Forwarding and relay.** The upstream path is a fixed `IMAGE_PATHS` entry per
endpoint, never built from client input, and the body is `InboundRequest.raw`,
the client's bytes `Scripts/llm-router.py:ResponsesImageAdapter`. The request goes out
through the same single `_rt_send` call as every chat request, with the image
head in place of the chat one `Scripts/llm-router.py:_post`. The answer is read
whole under `Scripts/llm-router.py:_UPSTREAM_BODY_LIMIT` and sent as the bytes
the adapter returns, never re-serialized `Scripts/llm-router.py:_relay_image`
`Scripts/llm-router.py:_send_raw_json`: a 2xx is relayed untouched when its
media type is `application/json` and its first non-space byte is `{` — checked,
not parsed and not scrubbed — and is otherwise a 502. A non-2xx is mapped
through `Scripts/llm-router.py:_UPSTREAM_STATUS`; 401 and 403 get the fixed
"backend `<name>` rejected the router's credential" (OpenAI's 401 echoes a
masked fragment of the key that the exact-secret scrubber cannot match); only
400, 404, 413, 422 and 429 relay the upstream message, from a JSON body of at
most 64 KiB, with every non-printable character a space, through the KD-9
scrubber and a case-insensitive pattern strip of `sk-...` keys, `Bearer`
credentials, `org-`/`proj-`/`req-`/`sess-` ids and `****abcd` key tails, then
cut at `Scripts/llm-router.py:_ERROR_TEXT_WIDTH` (300); every other status gets a
fixed text `Scripts/llm-router.py:_rt_image_error`
`Scripts/llm-router.py:_RT_IMAGE_TEXT_STATUSES`
`Scripts/llm-router.py:_RT_IMAGE_SECRET_RES`. With a relayed message, the
upstream error's `type`, `code` and `param` ride along as well, each only when
it is a string of 1-64 characters of `[A-Za-z0-9_.-]` that the same scrub leaves
unchanged (otherwise the status-derived `type`/`code` and a null `param`), so a
client can tell `insufficient_quota` from a rate limit
`Scripts/llm-router.py:_rt_image_token`; the fixed-text statuses carry none of
them. A 429's `Retry-After` is relayed
when it is all digits. A failure logs the structure-only `upstream failed:` line.

**The in-flight cap.** Once an image route resolves, the handler takes one slot
of `--max-image-requests` without blocking, or answers 429 with `Retry-After: 1`
before any upstream contact; the slot is released in the handler's `finally`
`Scripts/llm-router.py:_RouterHttpServer` `Scripts/llm-router.py:_post`. Image
waits and answers up to 64 MiB therefore cannot take every connection slot from
chat.

**Advertised sizes.** An image route may declare which resolutions it is meant
for: `sizes`, a list of `auto` / `WxH` strings, and `default_size`, one such
string (route table above) `Scripts/llm-router.py:_rt_cfg_route`. Both are
declarative only. `GET /v1/models` and `GET /v1/models/{id}` list them after
`context_window` when they are configured `Scripts/llm-router.py:_rt_model_entry`,
and nothing else reads them: a request whose `size` is outside `sizes` still
reaches the upstream, and a request with no `size` is not given `default_size`,
because the body stays the client's bytes (the request's own `size` is still
checked against the shared vocabulary and, on `sdcpp`, against `max_pixels`).
The reason for the keys is that a client, or a model choosing the arguments,
otherwise guesses a resolution: an sd.cpp model is trained for a few specific
resolutions, and the codex backend picks the size itself, so `auto` is the
honest entry there. Refusing an unlisted size was not done for the reason codex
keeps `size` unrefused (above): it would break a client that sends one size
enum to every image route.

**Advertised edit formats.** Every image route's entry in `GET /v1/models` and
`GET /v1/models/{id}` ends with `edit_formats`, the `/v1/images/edits` body forms
the route takes: a list over `json` and `multipart`, `json` first, read from the
backend kind's adapter flags `IMAGE_EDIT_JSON` and `IMAGE_EDIT_MULTIPART` and never
from a kind name, and `[]` for a kind that sets neither
`Scripts/llm-router.py:_rt_edit_formats`. It follows `sizes` and `default_size`
(or `context_window` when neither is configured); a chat, `embedding` or `rerank`
route has no such key `Scripts/llm-router.py:_rt_model_entry`. The kind is looked
up through the route's backend in `KIND_CLASSES` on both the list and the
single-model path `Scripts/llm-router.py:_rt_models_list`
`Scripts/llm-router.py:_RouterHandler`, so it is not configurable. Today's values
follow from the flags (base default `IMAGE_EDIT_JSON` false, `IMAGE_EDIT_MULTIPART`
true `Scripts/llm-router.py:Adapter`): `codex` `["json"]`
`Scripts/llm-router.py:CodexAdapter`, `openai` `["json", "multipart"]`
`Scripts/llm-router.py:OpenaiAdapter`, `sdcpp` `["multipart"]`
`Scripts/llm-router.py:SdcppAdapter`. The reason is that a client cannot otherwise
tell which edit body a route accepts: the trigger was a client that sent a JSON
edit to an `sdcpp` route and got the 400 "content-type: this route accepts
multipart edits only" `Scripts/llm-router.py:_rt_parse_image_inbound`. For the same
client an advertised `default_size` matters on `sdcpp`, because an `sdcpp` edit
must carry an explicit `WxH` `size` (below); the router still never injects it,
so a client that wants it must read it and send it.

**Streamed image answers (kind `openai`).** With `"stream": true` (a JSON boolean,
or the multipart text field `true`; `partial_images` 0-3 is the client's and goes
through in the raw body) the router sends the same bytes upstream with `Accept:
text/event-stream` and relays the Images API's server-sent events: for
generations `image_generation.partial_image` and `image_generation.completed`,
for edits `image_edit.partial_image` and `image_edit.completed`, each `data:` a
JSON object (`type`, `b64_json`, `created_at`, `size`, `quality`, `background`,
`output_format`, `partial_image_index`, and `usage` on the completed one). The
names and fields are the documented ones; nothing has been measured against the
live service. A new translator, `Scripts/llm-router.py:ImageEventRelay`, relays
whole events byte for byte (it never re-serializes a base64 image), drops
upstream comment lines, and closes after an event whose `event:` name ends in
`.completed` or, for an event with no `event:` line, whose `data:` JSON `type` ends
in `.completed` within the data line's first 512 bytes (a regex over that slice,
never a parse of a multi-MiB line; a `type` further in is not read, and the stream
then ends as an early EOF); `_relay_loop` reads that clean end from the translator's
`completed` flag, True only after a real completion event (never from the bytes of
a chunk, so an upstream `event: error` whose message mentions `.completed` is
recorded as an error; the Anthropic translators have no such attribute and keep
the `b"event: message_stop"` test) and the summary line still says `end=message_stop`
`Scripts/llm-router.py:_relay_loop`. The head is the usual `200 text/event-stream`,
with nothing Anthropic-specific in it or after it `Scripts/llm-router.py:_relay_stream`.

- *Before the head.* A non-2xx upstream answer to a streaming request arrives as
  JSON and is the usual OpenAI error envelope with its mapped status (the
  non-stream mapping above), sent as a normal answer before any SSE head
  `Scripts/llm-router.py:_relay_image`; a 2xx that is not `text/event-stream`
  is a 502 (`require_event_stream`).
- *After the head.* Every failure is one in-band OpenAI-shaped event, `event:
  error` with `data: {"error": {message, type, param, code}}`, and a close:
  the upstream silent past `idle_timeout` ("stalled"), a line over the line
  limit, an event over the event limit, an upstream that closes before the
  completed event ("ended the stream early"), a cut connection. An upstream
  `event: error` is re-emitted the same way with its message through the scrubber
  and the `sk-` / Bearer / id pattern strip, and its type, code and param only as
  short tokens. The message is never an upstream text beyond that.
- *Keep-alive.* While nothing is written for `_PING_INTERVAL_S` (15 s) the relay
  writes the SSE comment `: ping` and a blank line, never Anthropic's `event:
  ping`; it can do so before the first partial image, which can be a minute away.
  The pings do not reset `idle_timeout`, so a backend serving image streams needs
  one longer than the time to the first partial image. Nor does an upstream line
  the relay drops: on an image stream the line clock restarts only when a line
  made the relay emit bytes, so an upstream that trickles `:` comments is a stall.
- *The slot.* The `--max-image-requests` slot is held for the whole stream and
  released on every exit: the completed event, a stall or error, and a client
  hang-up (the stream loop polls for it each `_RT_TICK_S`, which also closes the
  upstream).
- *Limits.* The policy is `Scripts/llm-router.py:_RT_IMAGE_SSE_LINE_LIMIT` (48
  MiB, one `data:` line, enforced by the pump) and
  `Scripts/llm-router.py:_RT_IMAGE_SSE_EVENT_LIMIT` (64 MiB per event, enforced by
  the translator), against 1 MiB and 2 MiB for chat. The pump queue's 16 MiB
  budget (`Scripts/llm-router.py:_RT_QUEUE_BYTES`) admits one line larger than
  itself into an empty queue, so a 20 MiB line passes. An event is also capped at
  `Scripts/llm-router.py:_RT_IMAGE_SSE_EVENT_LINES` (256) lines, and both caps are
  checked before a line is appended, so an event never exceeds the limit by a
  line; the event is emitted with one `join` (the blank line is appended to the
  held list first), not a join plus a concatenation. One stream can hold roughly
  four to five times its largest line at once (the queue item or one accepted
  oversize line, the pump's next line, the held lines, the join copy), and streams
  multiply: the worst case is the existing authenticated-memory figure under
  Declared limits, with `--max-image-requests` streams each holding up to that.
- *Event framing.* The relay reads one event the way a client does or refuses it,
  in-band: an event with a second `event:` field, or any field but `event:` and
  `data:` (`retry:`, `id:`, an unknown name; comment lines are dropped), is
  "unexpected event field"; a line over 64 KiB (an image) is not split at a CR,
  but one with a bare CR before its terminator is "malformed line", because a
  client would split it there (one `bytes.find`, cheap on a 20 MiB line); a
  CRLF-, LF- or CR-terminated CR-free long line passes.

The `codex` and `sdcpp` kinds keep the 400: the codex image stream is unmeasured and
sd-server has none.

**Experimental: image routes on a `codex` backend.** A `codex` backend (ChatGPT
login) accepts `modality: image` routes too, relayed to the ChatGPT backend's
private image endpoints, `POST <base>/codex/images/generations` and `/edits`
(`https://chatgpt.com/backend-api/codex/images/...` by default, beside the
profile row's `/codex/responses`)
`Scripts/llm-router.py:CodexAdapter`. Everything above holds unchanged — raw
relay, the sniffer, the OpenAI envelope, the cap, `model` equal to the route key
(the body is relayed untouched, so the client shapes it, e.g. the Codex CLI's
`{prompt, background, model: "gpt-image-2", quality, size}`). What differs is
the request head and the auth outcomes: the credential is the stored login's
Bearer token, with the profile row's fixed pairs (`chatgpt-account-id`,
`OpenAI-Beta`, `originator`, `version`, `User-Agent`) factored out of the chat
head `Scripts/llm-router.py:_rt_rs_profile_pairs`, `Accept: application/json`
and no `session_id` (that one is derived from a chat body's cache key, which an
image request does not have); one 401 forces one token refresh and resends the
same raw body once, a second 401 is the re-login answer in the OpenAI envelope,
a 403 the fixed "refused this login" text (status 502), and a 429's message and
whitelisted `type`/`code` (for example `usage_limit_reached`) are relayed as
above `Scripts/llm-router.py:ResponsesImageAdapter`. The `openai` kind's
`openai-oauth` profile is still refused for image routes. **Declared status:**
the endpoint is private and unstable, not available on Free plans and limited by
the plan's quota; the paths and headers are taken from the open-source Codex CLI.
**Measured live on 2026-10-27** through the router with `gpt-image-2`: a
generation answered 200 in about 22 s and a JSON edit carrying
`images[].image_url` 200 in about 16 s, each answer holding the keys
`background`, `created`, `data` (`[{b64_json, generation_id}]`), `output_format`,
`quality` (`auto` came back resolved to `low`), `safety_identifier`, `size`
(`auto` came back resolved to `1254x1254`) and `usage`. A follow-up probe
(2026-10-27/28) measured two refusals the router now enforces
`Scripts/llm-router.py:CodexAdapter`: the backend **ignores `output_format`**
(a generation asked for `jpeg` answered 200 with a PNG and `output_format`
`png`), so `output_format` `jpeg` or `webp` is a router 400 "output_format: this
backend always answers png" on generations and JSON edits (absent or `png` pass),
in the adapter's `image_request` guard like the sdcpp `webp` one; and a
hand-built **multipart edit was rejected upstream** (400), so every multipart
edit is a router 400 "multipart edits are not supported on this route; send the
JSON form" through the adapter's `IMAGE_EDIT_MULTIPART` flag (default true, false
on codex only) beside `IMAGE_EDIT_JSON` in
`Scripts/llm-router.py:_rt_parse_image_inbound`; the JSON edit form is the
working one. That 400 had reached the client as only "backend codex answered 400":
the ChatGPT backend's errors are probably `{"detail": "..."}`, so the shared
error extraction `Scripts/llm-router.py:_rt_image_error` now also reads a
top-level **string** `detail` (same scrub, secret strip and 300-character cut; a
list or dict `detail`, such as FastAPI validation errors, keeps the fixed text).
The backend also **ignores `size` and `quality`** (measured by the ai-soul
sibling on 2026-10-28: a request for `1024x1024` at `quality` `high` answered
200 with a `1370x1148` PNG echoing `quality` `low`): it picks the image size
and the quality itself. The router does not refuse these two fields, because a
refusal would break clients that send them to every image route; a client must
read the answer's `size`, `quality` and `output_format` echoes and the decoded
image, not the values it sent.
A successful answer carries no quota
or limit information, and the shape of a quota-exhausted error has not been
seen. The test group S still uses synthetic fixtures. The login's account id
(at least `Scripts/llm-router.py:_RT_ACCOUNT_PIN_MIN` characters) is pinned in
the scrubber beside the tokens, from the token store's seed, a login adopted from
disk and every refresh, so an upstream error text that echoes it is relayed with
`[redacted]` in its place `Scripts/llm-router.py:_rt_scrub_pin_account` (S4).

**The `sdcpp` kind: a stable-diffusion.cpp sd-server.** An `sdcpp` backend serves
image routes only (`MODALITIES` is `{image}`; its chat hooks are the base ones and
are never reached, because an image route is refused on `/v1/messages` first), over
the same two endpoints, the same single `_rt_send`, the fixed
`IMAGE_PATHS` and the OpenAI envelope. sd-server has no authentication, so a
backend without an `api_key` sends no credential (`auth_header` `none`); a
backend with one, a [[gpu-router]] or another bearer-checking front, sends only
`Authorization: Bearer <key>` (`auth_header` omitted or `authorization`; `none`
or `x-api-key` beside a key is a config error). The client's `Authorization`,
`x-api-key` and cookies are never forwarded `Scripts/llm-router.py:SdcppAdapter`. The body is the
client's bytes and the `model` is not rewritten (sd-server ignores it, so the route
key need not equal the upstream name). sd-server's whole policy is therefore the
router's, in the request guards below and one prompt rule, each a 400 naming a rule and
never a value, with the peer untouched `Scripts/llm-router.py:SdcppAdapter`:

- `stream` true is refused (sd-server accepts it and ignores it silently), and a
  JSON-form edit is refused ("this route accepts multipart edits only"; sd-server
  answers a JSON edit 400 itself), both in the parser through the adapter's
  `IMAGE_EDIT_JSON` flag `Scripts/llm-router.py:_rt_parse_image_inbound`.
- `n` outside 1 to the route's `max_n` (default 4, at most 8; the server itself
  clamps to 1-8), `response_format` `url` (the answer is always base64),
  `output_format` `webp` on generations and edits (this build answers 400
  `output_formats = [png, jpeg]`, and an older one returned a PNG labelled
  otherwise), a `size` of `WxH` over the route's `max_pixels` (default 2048 x 2048),
  and an `output_compression` that is not an integer 0-100. `size` is `auto` or a
  canonical `WxH` by the shared vocabulary (no zero side, no leading zero):
  sd-server accepts `abcxdef` and runs a full 1024 x 1024 generation, which the
  router refuses instead.
- **An edit needs an explicit `WxH` `size`.** Absent or `auto` is a 400 "size: an
  explicit WxH is required on this route", because sd-server derives an edit's size
  from the uploaded image when `size` is absent or `auto` (read in the sd.cpp
  source, `set_width_and_height_if_unset`, clamped to 4096 per side; the absent
  case also measured live), which would sidestep `max_pixels`. A generation keeps `auto` and absent: the server's
  operator-set default applies. A route's advertised `default_size` is the value a
  client can read for this, never filled in by the router (*Advertised edit formats*).
- **The prompt rule.** A prompt that holds `sd_cpp_extra_args` in any letter case
  (the decoded JSON string or the multipart `prompt` field, so a `_` escape does
  not hide it) is refused with "the prompt carries sd.cpp native arguments; not
  allowed on this route". sd-server takes native arguments inside the prompt, in an
  `<sd_cpp_extra_args>{...}</sd_cpp_extra_args>` block, and that block overrides every
  guard above (steps, size, batch count, the unbounded `custom_sigmas`, hires and
  base64 media arrays) and, on its OpenAI routes, carries a raw server-side LoRA path.
  Measured at sd.cpp `be486498`: only the tag pair is recognised, so there is no
  brace rule, and a prompt with braces, quotes or JSON-looking text passes
  byte-exact. The substring is deliberately wider than the server's case-sensitive
  regex: `casefold()` also maps U+017F (long s) to `s`, so `ſd_cpp_extra_args` is
  refused although the server would not match it (it fails closed; R10 pins it). The prompt field is sniffed with a 32 KiB cap (one byte more is a 400
  naming `prompt`). `allow_prompt_args` is reserved and refused as an unknown
  option; there is no opt-in.

The answer is not relayed raw. A 2xx is parsed (under `_UPSTREAM_BODY_LIMIT`) and
must be an object with a `data` list of 1 to *n* objects (the request's `n`, one when
absent) that each hold a string `b64_json`; it is then answered 200 whatever 2xx the
upstream used, rebuilt as `{created, output_format, data: [{b64_json}]}` with `created` and
`output_format` kept only when well typed, and `generation_info` (whose `seed` is a
JSON string), any `usage` and every other key dropped; no `usage` is synthesized
(there are no tokens). Anything else is a 502 "answered with a body that is not an
image result". No upstream header is relayed (sd-server sends
`Access-Control-Allow-Origin: *` on everything; the client sees only the router's
Content-Type and Content-Length and an all-digit `Retry-After`)
`Scripts/llm-router.py:_rt_sd_answer`. Errors take the mapping above with sd-server's
shapes: `{"error": "<string>"}` and `{"error": "server_error", "message": "..."}`
(the message, a JSON library parse error for an unparseable body, is the text for
the whitelisted statuses and fixed text for a 500), an empty body (its 404s) or
non-JSON text is the fixed per-status text, 401 and 403 carry the fixed text with
no credential wording (sd-server holds none), and a 503 with `code`
`model_not_loaded` or `model_loading` stays a 503 with the fixed text "the image
backend has no model loaded" / "is loading its model" and that code
`Scripts/llm-router.py:SdcppAdapter` `Scripts/llm-router.py:_rt_image_error`.

**Declared limits of `sdcpp`.** sd-server has no authentication: the router's
bearer is the only gate on the router, and the sd-server itself must be reachable
only through the router (a loopback bind or a firewall). A client that reaches it
directly has the powers the prompt rule withholds, including a raw server-side
LoRA path in the extra-args block of the OpenAI routes, where the server's
sandboxing resolver is not used (what it does with a non-model file is unmeasured).
Other prompt-embedded syntaxes are the backend's and are not inspected
(`<lora:...>` tags are off on its OpenAI routes). The model-management routes
(`/sdcpp/v1/...`, load and unload) are unreachable through the router: the upstream
path is only ever `/v1/images/generations` or `/edits`. The limits are measured at
one sd.cpp commit and one model; re-measure when the build changes, and note that
`size: auto` and the server's request-size cap are unmeasured. A direct sd.cpp
change that accepts `stream` or webp is not followed until the router is.

**Measured live (2026-10-27)** against a real sd-server, FLUX Klein at sd.cpp
`be486498`, the backing for the R group's fixtures: a 512 x 512 generation in
about 2.7 s and a multipart edit in about 5.3 s through the router; an edit with
no `size` takes the uploaded image's size; this build refuses `webp` on both
endpoints; a malformed `size` silently falls back to 1024 x 1024; `n` is clamped
to 1-8; a 404 has an empty body; every answer carries
`Access-Control-Allow-Origin: *`; an unparseable JSON body is a 500
`{"error": "server_error", "message": ...}`; and the server answers an invalid
extra-args tag with a 400 (the router refuses any prompt holding the marker
before it is sent).

## Raw LLM relay

The `rawllm` kind is the one kind that never translates and never rebuilds a
body ([[0028-route-by-model-translate-at-the-edge]], [[0035-one-gpu-several-apps]]):
it exists so every inferNO route family — OpenAI chat, Anthropic messages,
models, embeddings and rerank — is reachable through llm-router, typically
from a [[gpu-router]] llm app `Scripts/llm-router.py:RawllmAdapter`.

**Inbound.** `POST /v1/chat/completions`, `/v1/embeddings` and `/v1/rerank` are
the raw endpoints `Scripts/llm-router.py:_RT_RAW_ENDPOINTS`: bearer first, then
`Content-Type: application/json`, then the framing (any `Transfer-Encoding` is
411, before any length check), then the endpoint's body cap — 32 MiB for chat
(16 MiB until `9d8cfa7`), 4 MiB for embeddings and rerank, each
`min(cap, --body-limit)`, checked before a body byte is read
`Scripts/llm-router.py:_RT_RAW_BODY_CAPS`. The body is parsed
by the strict loader (a repeated key, `NaN` / `Infinity`, depth and a long
integer refused) for VALIDATION only and never rebuilt: it must be an object
whose `model` (1-256 characters) names a configured route by exact name —
never the default route — of a raw-relay backend whose modality matches the endpoint (`/v1/chat/completions`
takes `chat`, `/v1/embeddings` `embedding`, `/v1/rerank` `rerank`; a mismatch is a
400 "not served by this endpoint"); `stream` is
absent or a boolean and `true` on chat only `Scripts/llm-router.py:_rt_parse_raw_inbound`.
`/v1/messages` to a `rawllm` route enters through the Anthropic parser, whose
validation only reads the body, and is relayed as the client's bytes too; it
keeps the plain `--body-limit` (32 MiB by default, so chat and messages now share
one ceiling). On both paths a key that only a case-insensitive
reader would take for `model` or `stream` (`"Model"`, `"STREAM"`) is refused 400,
because the router reads the exact lower-case keys and the upstream may not
`Scripts/llm-router.py:_rt_refuse_case_variants`
([[0015-ambiguity-is-the-defect]]). Errors on the raw endpoints are the OpenAI
envelope; on `/v1/messages` the Anthropic one.

**The in-flight cap.** `--max-llm-requests` slots are taken after the route is
known and before any upstream contact, keyed on the backend's kind, so
`/v1/messages` to a `rawllm` route takes one and `/v1/messages` to every other
kind never does; the request past the cap gets 429 with `Retry-After: 1`
`Scripts/llm-router.py:_post`. A gpu-router in front queues without a wait
limit, so an uncapped relay would hand every connection slot to the GPU queue.
`/v1/messages/count_tokens` on a `rawllm` route takes no slot and is refused
400: the upstream is not asked and nothing is estimated.

**Outbound.** The upstream path is fixed per endpoint and never comes from the
client — `RAW_PATHS` appends `/v1/messages`, `/v1/chat/completions`,
`/v1/embeddings` or `/v1/rerank` to the backend's `base_url`; the body is the
client's bytes; the credential is exactly `Authorization: Bearer <api_key>` or
none; the only client headers that travel are `anthropic-version` and
`anthropic-beta` on `/v1/messages`, each once, 1-256 printable ASCII
characters. An upstream 3xx is never followed.

**An upstream that refuses on the head.** An upstream that answers an
oversized body with a 413 from its head alone and closes while the router is
still writing the body makes the write end in `BrokenPipeError` or
`ConnectionResetError`. Before `e3a15a5` a gpu-router in front did exactly
this with its `413 body_too_large`; since then it lingers after the refusal, so
its 413 normally arrives as an ordinary upstream answer and what follows is the
fallback for an upstream that does not linger, or a body over its linger cap.
The one sender then reads the response head that is
already waiting: when it is a 413, the client gets the router's own 413 —
`request_too_large` with the fixed text "the request body is over the upstream
body limit", in the endpoint's shape (the Anthropic error on `/v1/messages`, the
OpenAI envelope elsewhere), no byte of the upstream's head or body kept — and
the `upstream failed:` line says `reason='upstream_413'`; no readable head, or
any other status, re-raises the broken pipe and stays the 502 it always was.
Nothing is retried `Scripts/llm-router.py:_rt_send`. The trigger, on
2026-11-16: a 23.5 MB `/v1/messages` (images embedded by an ai-soul bug, fixed
on their side) was refused 413 by gpu-router, and the client saw `status=502
BrokenPipeError` and "model server unreachable" instead of a size refusal.

**The answer.** Nothing of the upstream's head is copied but a digit-only
`Retry-After` on a 429 `Scripts/llm-router.py:_relay_raw`:

- A JSON answer (embeddings, rerank, a non-stream chat or messages answer) is
  read whole under `Scripts/llm-router.py:_UPSTREAM_BODY_LIMIT` before a byte is
  sent, so a truncated body is a 502 and never a partial answer. A 2xx must
  start with `{` after whitespace — a first-byte check, not a parse — or it is a
  502; any 2xx is answered 200 with the upstream's bytes, a fixed
  `Content-Type: application/json` and `Cache-Control: no-store`. A non-2xx is
  mapped through the status table to an error of the endpoint's shape: fixed
  credential text for a 401/403, else the upstream's text relayed scrubbed and
  cut for 400/404/413/422/429 only `Scripts/llm-router.py:RawllmAdapter`.
- A `stream: true` request whose upstream answers 2xx goes through the SSE
  relay, and a 2xx that is not `text/event-stream` is a 502 before any SSE head;
  a non-2xx answer to a stream request is a JSON error, never a 200 SSE head.
  The relay passes whole upstream events byte for byte
  `Scripts/llm-router.py:RawSseRelay`: the stream ends at `data: [DONE]` (chat)
  or `event: message_stop` (messages) and nothing after it is relayed; an
  upstream EOF before it yields one in-band error event, never a clean-looking
  end; comment lines are dropped (the router's own `: ping` keeps an idle
  stream alive, and a comment trickle does not reset `idle_timeout`); an event
  named `error` is replaced by a fixed error event with no upstream text; an
  event over `Scripts/llm-router.py:_SSE_EVENT_LIMIT` bytes or
  `Scripts/llm-router.py:_RT_RAW_SSE_EVENT_LINES` lines, or a line over
  `Scripts/llm-router.py:_SSE_LINE_LIMIT`, is an in-band error. The fixed
  head is `text/event-stream` with `Cache-Control: no-cache`. A client that
  hangs up mid-stream is noticed at the next tick, the upstream closed and the
  slot freed.

2xx JSON and SSE content are not scrubbed; only relayed error text is.
`GET /v1/models` lists a `rawllm` route with its own modality: `chat` (the
default; also what `/v1/messages` serves), `embedding` or `rerank`. A route
serving an embedding or a rerank model (bge-m3, bge-reranker-v2-m3) must say so
with `"modality": "embedding"` or `"modality": "rerank"`; an older config that
left such a route at `chat` now has `/v1/embeddings` and `/v1/rerank` refused
for it (a behaviour change, ADR 0035 addendum). An embedding or rerank route is
never served by `/v1/messages` or the image endpoints.

## OAuth: the token store and the write-back

**Where the tokens live.** A logged-in backend's `oauth` object holds the
refresh token and what goes with it; the access and ID tokens are kept in
memory only and never written, so every start refreshes once
`Scripts/llm-router.py:_RT_OAUTH_PERSIST_KEYS`. There is no separate token
file and no background thread: the token store refreshes on the request that
finds the access token due `Scripts/llm-router.py:_RtTokenStore`.

**One refresh at a time.** Each OAuth backend has its own lock, taken in short
slices so a closing server is noticed; a request that cannot get it within the
backend's `connect_timeout` plus `Scripts/llm-router.py:_RT_OAUTH_IDLE_S` is a
503, and one arriving while the server shuts down a 529. A refresh that fails
for any reason but a dead login is shared with every waiter for
`Scripts/llm-router.py:_RT_OAUTH_FAIL_CACHE_S`, so a broken token endpoint costs
one POST per window, not one per request. After an upstream 401 the store
refreshes only if the current access token is still the rejected one. The
token endpoint's answer is checked before use — every token against the one
header-value rule `Scripts/llm-router.py:_rt_header_value_ok`, the `openai` ID
token and scope by `Scripts/llm-router.py:_rt_oauth_check_answer` — and an
answer that fails is a 502 whose rotated refresh token is discarded
`Scripts/llm-router.py:_RtTokenStore`. A provider's answer can never
make the next refresh due sooner than
`Scripts/_mcp_oauth.py:OAUTH_MIN_REFRESH_INTERVAL_S` from now.

**The write-back.** A rotated refresh token is written into the config before
the store swaps it in memory, by one writer that rewrites only
`backends.<name>.oauth` `Scripts/llm-router.py:_rt_config_update_oauth`: the
config's directory is checked first (owned by the user, not group- or
other-writable) and every later file operation is relative to that directory's
descriptor; a sidecar `<config>.lock` is flocked, shared by the router and
`login` `Scripts/llm-router.py:_rt_config_lock`; stale temp files of the writer's
own pattern are swept; the file is re-read, merged, re-serialized and written
to a 0600 temp file only if the result round-trips and every value outside
that object is unchanged; the hash is re-checked against a writer that took no
lock; then the temp file is renamed over the config and the directory is
synced. A refusal at any step is one WARNING with the backend name and a type
name; the token stays in memory. The merge copies the whole document and
replaces only that one object, so the top-level listener keys survive a
rewrite with their order `Scripts/llm-router.py:_rt_config_merge`. A config
that only holds non-OAuth backends never gets a lock file
`Scripts/llm-router.py:_rt_startup_sweep`.

**A login on disk wins.** When a refresh fails because the login expired or was
revoked, a different refresh token on disk — a `login` ran, or another router
rotated it — is adopted once and refreshed, but only if the disk `oauth` object
passes the rules the loader applies to it `Scripts/llm-router.py:_rt_cfg_oauth`
(else one WARNING and no adoption); a token that failed that way is
dropped and never adopted again, so the next `login` is picked up by the next
request. And a `login` that lands while a refresh of the old grant is in flight
is never overwritten: the writer sees a disk token that is neither the one the
refresh started from nor the dead one, writes nothing, and the store adopts the
disk login instead `Scripts/llm-router.py:_rt_config_disk_refresh`.

**Secrets in the scrubber.** Every token the store or `login` handles is pinned
in the scrubber under its backend before any header use or write, so error text
relayed to the client never carries a current token; superseded ones stay as
ordinary entries until the cap evicts the oldest
`Scripts/llm-router.py:_rt_scrub_pin` `Scripts/llm-router.py:_RT_SCRUB_DYNAMIC_CAP`.

## Security

The code-mode review of the Responses kinds and the OAuth client, and the five
findings it fixed, is [[security-review-20261007-123500]].

**Inbound.** The bind is an IPv4 literal, loopback by default, and any other
address needs `--allow-remote`; with several addresses each is checked on its
own, and the `Host` rule below follows the address the connection arrived on. Each request is checked from its request line
and headers only, before any body byte is read, in this order: header defects,
the path, `Host` (on a loopback bind only), `Origin` (an absent one passes; a
present one must be named by `--allowed-origin`), the bearer — compared in
constant time — then the router token appearing anywhere other than the one
`Authorization` header (a 400, also in the query), then the query
`Scripts/llm-router.py:_precheck`. The request line and headers must arrive
within `Scripts/llm-router.py:_HTTP_PREAUTH_TIMEOUT_S` (5 s) in total while
the connection has never authenticated, and within
`Scripts/llm-router.py:_HTTP_HEADER_TIMEOUT_S` (10 s) once it has
`Scripts/llm-router.py:handle_one_request`. Between the parsed head and the
bearer verdict the per-recv timeout is the 10 s header bound, not the 5 s one;
no socket read happens there, because the precheck reads only the parsed
request line and headers (measured, R-0091;
`Scripts/_mcp_httpfront.py:parse_request`). The body, once the checks pass,
within `Scripts/llm-router.py:_HTTP_BODY_TIMEOUT_S` (60 s) in total
`Scripts/llm-router.py:_HeaderDeadlineReader`. An `Expect: 100-continue` gets
its `100 Continue` only after the bearer and the framing checks pass, never
from the stdlib before them `Scripts/llm-router.py:handle_expect_100`. A
forwardable header sent twice, or whose value holds a CR or LF, is a 400
naming the header `Scripts/llm-router.py:_rt_forwarded_headers`. Every refusal is an Anthropic
envelope — an OpenAI one on an image path once the path is known (*Image
endpoints* above) — with `Connection: close` `Scripts/llm-router.py:_refuse`, and the
stdlib's own refusals (400, 414, 431, 501, 505) answer fixed texts so they never
quote the request line or the method, and carry `nosniff` and `no-store` as
mcp-proxy's do `Scripts/llm-router.py:send_error`
`Scripts/_mcp_httpfront.py:_HTTP_STDLIB_REFUSAL_HEADERS`. A 401
or 403 is logged with the status and the peer address only.

**The lingering close.** A refusal sent before the body is read closes the
connection, and on its own that close came too early: a socket closed with
request bytes still unread makes the kernel send an RST, which broke the write of
a client still sending its body, so Node `fetch` (undici) saw EPIPE/ECONNRESET
instead of the status (BrokenPipe on 19 of 19 tries when B36 was run red
first). So the 405, the 415 and
the 413 — the refusals sent after the bearer check passed but before the body is
read `Scripts/llm-router.py:_post` `Scripts/llm-router.py:_refuse_405`
`Scripts/llm-router.py:do_GET` — pass `linger=True` to
`Scripts/llm-router.py:_refuse`, which then ends in a lingering close
`Scripts/llm-router.py:_linger`: the router flushes, shuts its write side with
`shutdown(SHUT_WR)` (the client gets the status and a FIN), then reads and
discards until EOF, until `Scripts/llm-router.py:_HTTP_LINGER_BYTES` (64 MiB) or
until `Scripts/llm-router.py:_HTTP_LINGER_S` (10 s, a TOTAL deadline and not a
per-recv one), whichever comes first, and only then closes. It reads the socket
directly, never `rfile`, and logs only the discarded byte count and an exception
type. An `Expect: 100-continue` client gets its final status with no `100`,
sends no body and closes, so its linger ends at once. The linger runs only when
the call site asked for it, the connection authenticated (`_rt_authed`, set by
`Scripts/llm-router.py:_precheck`) and the router is not shutting down
(`closing` unset) `Scripts/llm-router.py:_refuse`: the pre-auth 400/401/403/404,
the stdlib's own `send_error`, the 411 (there is no `Content-Length` to trust)
and the 529 "router shutting down" (a drain would hold a handler thread while
the router stops) close at once, so an unauthenticated peer can never make the
router read. This is a port of [[mcp-proxy]]'s lingering close (`c699ee2`),
hand-written in this host like the proxy's, not in the generated
`_mcp_httpfront.py` region. [[gpu-router]] carries a third port since
`e3a15a5` `Scripts/gpu-router.py:_linger`, so its 413 `body_too_large` now
reaches this router's raw relay as an ordinary upstream answer and the
broken-pipe 413 recovery of `Scripts/llm-router.py:_rt_send` (*Raw LLM relay*) is left
as the fallback for a close that still resets.

**Outbound: SSRF policy.** The backend's host is resolved on every connect and
**every** address it resolves to is vetted; one refused address refuses the hop
`Scripts/llm-router.py:_rt_resolve`. Without `allow_private` only public
addresses pass `Scripts/llm-router.py:_ch_address_refused`; with it, private,
ULA, CGNAT and site-local addresses pass, while the translation prefixes,
the metadata addresses that are not link-local (`fd00:ec2::254`,
`100.100.100.200`) and Teredo `2001::/32`
`Scripts/llm-router.py:_RT_PRIVATE_REFUSED_NETS`, link-local
(`169.254.169.254` included), multicast, unspecified and reserved stay refused,
and loopback needs `allow_loopback` as well
`Scripts/llm-router.py:_rt_private_policy_refused`. The resolve runs inside the
connection's `connect()`, on a daemon thread under the backend's
`connect_timeout` `Scripts/llm-router.py:_RtHttpConnection`, and the socket connects
to the vetted literals and finishes the TLS handshake under what remains of
that one deadline, reading no proxy variable
`Scripts/llm-router.py:_rt_open_socket`. A redirect, an interim 1xx and a
`Content-Encoding` other than identity are each a 502 `Scripts/llm-router.py:_rt_send`.

**Outbound: TLS.** An `https` backend gets a verifying context — the system
trust store, or only the backend's `ca_file` — with `CERT_REQUIRED`, host-name
checking and a TLS 1.2 floor asserted before a socket opens, and with ragged-EOF
suppression off, so a truncated stream is an error rather than a clean end
`Scripts/llm-router.py:_RtHttpsConnection`.

**Secrets.** The upstream credential belongs to the backend object and is
written only by `Scripts/llm-router.py:_rt_upstream_headers`; the client's own
`Authorization` and `x-api-key` are never forwarded (table above). Upstream
error text relayed to the client is scrubbed of every configured secret — the
value, its URL-encoded and base64 forms and, for a secret of 16 or more
characters, its first and last 8 — then cut to
`Scripts/llm-router.py:_ERROR_TEXT_WIDTH` (300) characters with every
non-printable one replaced `Scripts/llm-router.py:_rt_make_scrubber`; the
scrubbed text goes to the client only and is never logged.
`BackendSpec` and `RouterConfig` print their secrets as `<redacted>`
`Scripts/llm-router.py:BackendSpec` `Scripts/llm-router.py:RouterConfig`.

**Logging is structure only** ([[0011-a-truncated-payload-carries-the-first-cookie]]).
Every wire-derived value goes through `Scripts/llm-router.py:_log_value`; the
access line has the method and the path without its query — `/v1/models/{id}`
as the literal `/v1/models/<id>`, a path that is not one of the endpoints as
`<unrouted>`, a method with no handler as `<other>`, since each is
unauthenticated client text
`Scripts/llm-router.py:log_message`; a POST gets one DEBUG `req` summary line —
endpoint, route, kind, stream, status, upstream status, bytes in and out,
timings and how the stream ended, and when they apply `dropped_thinking=`,
`refreshed=` (an upstream 401 forced a token refresh), `sampling_dropped=` and
`effort=` `Scripts/llm-router.py:_rt_log_summary`; an
exception is logged by its type name only. An upstream failure additionally gets
one WARNING line on the default sink (no `--debug` needed):
`upstream failed: backend= kind= route= endpoint= status= up_status= reason= up_ms=`
`Scripts/llm-router.py:_log_upstream_failure`. `status` is what the client was
answered (a stream that failed after its 200 head: 200, the failure travelling in-band);
`reason` is a fixed category (`stalled`, `stream_ended_early`, `line_too_long`,
`upstream_error_event`, `upstream_status`, `stream_failed`, `login_required`,
`timeout`, `busy`, `upstream_error`, `upstream_413`), the type name of the exception that cut the
connection (`RemoteDisconnected`, `SSLEOFError`, ...), or, when the translator
closed the stream with its own `fail()` on an upstream line (a tool call or a
chunk it refused), `translator_refused: ` followed by that refusal's fixed
message, such as `translator_refused: backend sent a malformed stream chunk`
`Scripts/llm-router.py:_relay_loop`; never an exception message, an upstream
text or a body. The translators record the refusal in `fail()` and clear it
when the message was upstream text: a Mistral error chunk resets it, and a
Responses error event sets `upstream_error`, which the relay checks first
`Scripts/llm-router.py:MistralStreamTranslator.feed`
`Scripts/llm-router.py:ResponsesStreamTranslator._on_error`. Such an event's
code and scrubbed message go to the line's one deliberate tail instead,
`upstream_code=` and `upstream_message=`, the message with every non-printable
character made a space, cut to `Scripts/llm-router.py:_RT_UPSTREAM_MESSAGE_CAP`
(200) characters and quoted, and only when no other reason was set
`Scripts/llm-router.py:_rt_upstream_detail`. A codex or openai non-2xx answer
adds `up_reason=` after `up_ms` when its body yields a FIXED class
`Scripts/llm-router.py:_rt_rs_refusal_class`: `model_not_entitled` when the
message matches the ChatGPT backend's "model is not supported when using Codex
with a ChatGPT account" refusal, else `error.type`, `error.code` and
`error.param` that are each whole `[a-z][a-z0-9_.]{0,63}` tokens the scrubber
leaves unchanged, space-joined; anything else is dropped and a body over 64 KiB
is not read. The client's message then opens with `upstream refused: <class>`:
on `model_not_entitled` it is only that phrase, the upstream text dropped; with
tokens the scrubbed message follows after `: ` as before. Every value goes through
`_log_value`, so none can forge a line.
It is written where the outcome is known — the POST handler, the JSON answer, the
stream relay — not by the sans-IO translators. Nothing the token endpoint says
reaches a log line, an exception message or a client envelope except an
allow-listed OAuth error code `Scripts/_mcp_oauth.py:OAUTH_ERROR_CODES`, and no
token, code, verifier or URL query is ever logged.

**Two DEBUG lines explain a cut Responses answer** (codex and openai), both
integers and closed-vocabulary tokens only, never a text. Before each upstream
request, `responses request` gives the *shape* of the body being sent: the
`instructions` length, the tool count and their serialized bytes, the input
item count and the count per item type (`message`, `function_call`,
`function_call_output`, `reasoning`, else `other`), the replayed reasoning
items and their encrypted bytes, the largest item, the body bytes, the effort
(`none`, a closed level or `other`), `parallel=` `1`, `0` or `omit`, and the
effective `max_output_tokens` (an integer or `none`)
`Scripts/llm-router.py:_rt_rs_log_shape`. On each terminal event
(`response.completed`, `response.incomplete`, `response.failed`),
`responses terminal` gives the response id only when it is a plain token, the
status and the incomplete reason from closed vocabularies (else `other`), the
usage integers present (input, output, cached and reasoning tokens), then the
counts gathered while the stream was consumed: `items_added` per type
(`reasoning`, `message`, `function_call`, `other`), the `function_call`
argument delta count and bytes, the text deltas, the reasoning summary events,
the item still open at the end, the total event count, the done items, the done
`function_call` items and their status counts (`completed`, `incomplete`,
`other`, `absent`), whether the last call's arguments parse as a JSON object
and whether they equal the concatenated deltas, and, on the streaming path,
where the relay hands the sans-IO translator a clock, `ttf_item_ms`, the ms
from the request's start to the first output item
`Scripts/llm-router.py:ResponsesStreamTranslator._log_terminal`.
Neither line changes behaviour; they tell a call the upstream marked
incomplete apart from one whose arguments were cut, without any text in the
log. A `capture_dir` route adds one `responses body captured bytes=` DEBUG line
per written body (options table above).

## How it is tested

The `llm_router` suite `tests/test_llm_router.py` drives the router live as a
subprocess `tests/test_llm_router.py:RouterProc` against a scripted loopback
backend peer that replays a wire fixture where a case names one
`tests/test_llm_router.py:ScriptedPeer`, and imports it in-process for the
config loader, the pure translators and a static pass. Its forge target is
`llm_router` (`python3 tests/run.py llm_router`). The groups follow the shape:
config refusals and defaults `tests/test_llm_router.py:group_a`, the front
`tests/test_llm_router.py:group_b`, outbound — SSRF policy, verified TLS
against the test CA, upstream refusals, and a shutdown cutting a stalled
resolve, a stalled connect or a model call still waiting for its answer
(R-0095) `tests/test_llm_router.py:group_c`,
passthrough `tests/test_llm_router.py:group_d`, the llama.cpp quirk rows
`tests/test_llm_router.py:group_e`, Mistral request translation
`tests/test_llm_router.py:group_f`, the Mistral stream, including the
unoffered-tool refusal on the stream and the non-stream path (review finding
F26, R-0093; not test case F26) and a tool call cut by the output cap on the
stream and the non-stream path, with a `tool_calls` control still refused (G24)
`tests/test_llm_router.py:group_g`, idle deadlines, the drain and a client that
hangs up, per backend kind `tests/test_llm_router.py:group_h`, secret leaks
`tests/test_llm_router.py:group_i`, static AST rules over the router
source, the declared hand copies and sandbox hygiene
`tests/test_llm_router.py:group_j_static` `tests/test_llm_router.py:group_j`
`tests/test_llm_router.py:group_j_hygiene`, and the groups for the Responses
kinds and OAuth: Anthropic-to-Responses request translation
`tests/test_llm_router.py:group_k`, the config write-back — flock, merge,
directory-relative rename `tests/test_llm_router.py:group_l`, the Responses
stream and the non-stream collector, a cut `function_call`, its
`output_item.done` marked `incomplete`, marked `completed` or absent, dropped
under `max_output_tokens` and refused under `response.completed`, a
`content_filter` end or EOF (M26), the two DEBUG lines — the terminal
event's line with hostile id, status and reason text kept out (M27), the
request shape line (M28), the terminal line's stream counts (M30) and its done
`function_call` facts (M31) — and the Responses route options `capture_dir`
(M29), `max_output_tokens` (M32) and `parallel_tool_calls` (M33), each
refused on every other kind
`tests/test_llm_router.py:group_m`, the
token store — single-flight refresh, the forced refresh on 401, the shared
failure, the bounded wait, a login landing mid-refresh, and the learned Mistral
effort `tests/test_llm_router.py:group_n` — and the `login` subcommand against
a scripted auth peer `tests/test_llm_router.py:group_o`, the `upstream failed:`
line, with a mistral translator's refusal of a non-JSON chunk named in
`reason` while the chunk's own text stays out of stderr (P5)
`tests/test_llm_router.py:group_p`, the image endpoints
`tests/test_llm_router.py:group_q`, the `sdcpp` kind
`tests/test_llm_router.py:group_r`, the codex image routes
`tests/test_llm_router.py:group_s`, the streamed image answers
`tests/test_llm_router.py:group_t` and the advertised image sizes
`tests/test_llm_router.py:group_u`. K-U run before I and
J, because I sweeps every log the run collected and J compares start-of-run
snapshots `tests/test_llm_router.py:GROUP_ORDER`. Its case count is declared
once, per group, in `tests/run.py:SUITES` (501 typed cases when this page was
last verified, group B 39, group M 33 and group V 16 of them; B36-B39 moved it
from 497), and checked against the run; the
per-group detail is the suite's row in [[tests]], and the red-first record per
group is ADR 0028's, its addendum included. The config twins of the flags are
A51 (all eleven keys applied, absent keys giving the defaults), A52 (a flag
beats the key, and the `--allow-remote` rule on the merged result), A53 (the
wrong types and ranges, and an unknown top-level key; a one-element `bind` list
is no longer among the bad types) and A54 (the OAuth write-back keeps them)
`tests/test_llm_router.py:group_a`. Several listeners are A55 (a `bind` list
and repeated `--bind`, a flag list replacing the key whole, the per-address
rules, duplicates and a missing or zero port refused, no value echoed)
`tests/test_llm_router.py:group_a`, and B33 (every address answers, the ready
file keeps `{port, pid}`), B34 (a bind failure on the second address aborts
startup) and B35 (a `peer` listener shares every `_SHARED` attribute and keeps
its own socket, connection cap, `loopback` and `active`)
`tests/test_llm_router.py:group_b`. B33 and B34 bind `127.0.0.2` only where the
host can (Linux); on macOS they exercise `127.0.0.1` alone and B34 fails on the
unbindable second address instead of a held port. B36-B39 pin the lingering
close, all four run red first: an oversize body written whole before the client
reads still gets its 413, 415 or 405 (a POST to a models path, a PUT) with no
send error `tests/test_llm_router.py:gb_linger_exchange`, an
`Expect: 100-continue` 413 is answered at once (B37), an unauthenticated
oversize POST gets its 401 and is not drained (B38), and the byte cap, the
deadline and EOF each end the drain with a FIN to the client, driven in-process
with both constants shrunk (B39) `tests/test_llm_router.py:gb_linger_bounds`.
No case drives the `do_GET` 405 (a GET or HEAD on a POST path) through the
linger.

**Images.** One case per layer, each in the group of the code it covers: the
`vision` key's boolean rule (A50) `tests/test_llm_router.py:group_a`; the
central 400 for a user, a nested `tool_result` and a system-list image, on both
POST paths and a passthrough and a mistral route, with no peer contact and no
image byte in the answer, and the same bodies forwarded with `vision` true or
absent (B32) `tests/test_llm_router.py:group_b`; passthrough and llamacpp
forwarding image blocks byte-identical (D17, E15)
`tests/test_llm_router.py:gd_image_forward`; the estimate unmoved by the
image data's length and charging the fixed figure through `count_divisor` on
mistral, codex and openai (F26) `tests/test_llm_router.py:group_f`; and the
`function_call_output` list per profile, the string form without an image, the
`is_error` and orphan shapes and `output_parts` false (K27)
`tests/test_llm_router.py:group_k`. The static profile-row snapshot carries the
`output_parts` column `tests/test_llm_router.py:GJ_RS_PROFILES`.

**The client's effort.** Two cases per side. On mistral (F30) each
`output_config.effort` level becomes the `reasoning_effort`, `max` included,
then goes through a `reasoning_effort_map` and a learned set, the route's fixed
option still wins, and absent or disabled thinking sends no key; F31 feeds the
ignored values and checks the old rules decide `tests/test_llm_router.py:group_f`.
On codex and openai, per profile (K28), each level reaches `reasoning.effort`
with `max` sent as `xhigh`, an explicit level beats an `enabled` budget and the
fixed option beats both; K29 covers absent and disabled thinking and the
ignored values `tests/test_llm_router.py:group_k`. The levels and the ignored
values are written in the test, never read from the module
`tests/test_llm_router.py:GK_OC_EFFORTS`
`tests/test_llm_router.py:GK_OC_IGNORED`.

**The image endpoints.** Group Q `tests/test_llm_router.py:group_q`
`tests/test_llm_router.py:GQ_IDS` runs against an `openai` api_key backend on a
scripted peer: the `modality` config rules, the OAuth refusal included (Q1);
generations relayed byte for byte, with a whitespace and key-order quirk in the
answer a re-serializing router would change (Q2); a multipart edit with an
awkward quoted boundary and boundary-like bytes in its file part, and the JSON
edit form, each forwarded byte for byte (Q3, Q4); the per-endpoint 415, the
boundary 400 and the `/v1/messages` multipart 400 pinned as stdlib-dependent (Q5);
the wrong-endpoint 400s and the no-default 404 (Q6); only the canonical
`stream` spellings accepted (Q7; stream true itself is group T's); the
OpenAI envelope, keep-alive switching included (Q8), and the upstream error
hygiene with a masked key echo (Q8b); the `/v1/models` additions, an image
entry ending with `edit_formats` `["json", "multipart"]` on the `openai` kind, and the
`modality` filter (Q9) `tests/test_llm_router.py:group_q`; the sniffer's refusals in-process (Q10); the body limit
and a 64 MiB answer (Q11); no prompt, base64 or file byte in any log, with
Q-local sentinels `tests/test_llm_router.py:GQ_SENTINELS`, never the I group's,
which would sweep a relayed base64 body (Q12); the rebuilt `Content-Type` (Q14); 411 and `Expect` on an upload (Q15); an
image backend's idle timeout (Q16); the in-flight cap, chat still served while it
is full (Q17); and an upstream path no client spelling can reach (Q18). Three
static cases join group J: J42, the chat kinds inherit the image hooks
`tests/test_llm_router.py:GJ_IMG_HOOKS`; J43, no log or format call receives
the request, its raw bytes or its fields, and `rec` gets neither key
`tests/test_llm_router.py:rule_j43`; J44, an upstream image path is only an
`IMAGE_PATHS[...]` subscript `tests/test_llm_router.py:rule_j44`. J42 also pins
the codex image paths beside the profile row's path, and that `IMAGE_STREAMING`
and the two stream hooks (`tests/test_llm_router.py:GJ_IMG_STREAM_HOOKS`) belong
to the `openai` kind alone.

**Streamed image answers.** Group T `tests/test_llm_router.py:group_t`
`tests/test_llm_router.py:GT_IDS` runs an `openai` api_key backend on a scripted
peer with the documented event names (synthetic payloads, not measured live):
`stream: true` accepted on an `openai` route as JSON and as a multipart field
while the parser still refuses it on `codex` and `sdcpp` routes and any
non-canonical spelling, and the peer sees the client's bytes with `Accept:
text/event-stream` (T1); partial images and the completed event byte for byte,
for generations and edits, a 3 MiB event included, and an event over the event
limit an in-band error after the events before it (T2); a 20 MiB `data:` line
passing and a line over the line limit an in-band error (T3); the end on the
completed event with a stray event after it dropped, an upstream closing early an
in-band error with `end=error` and the `stream_ended_early` WARNING, and a
passthrough stream still ending on `message_stop` (T4); the idle `: ping`
comment, never `event: ping`, in-process at millisecond deadlines (T5); the
in-flight slot freed after a client hang-up (the upstream closed too), a
completed stream and a stall (T6); the idle stall as an in-band error after about
`idle_timeout` (T7); no prompt or image sentinel in a log and an upstream error
event scrubbed (T8); non-2xx upstream answers as OpenAI JSON with no SSE head and
a non-event-stream 2xx as a 502 (T9); `ImageEventRelay` as a sans-IO unit with
the adapter's policy (T10); completion read from a data-only event's `type`
within the first `Scripts/llm-router.py:_RT_IMAGE_TYPE_WINDOW` bytes, end to end with a completed event over 2 MiB, and a
`type` past that window not completing (T11)
`tests/test_llm_router.py:gt_t11`; the relay hardening as a sans-IO unit -- the
size check before the append, the line cap per event
(`Scripts/llm-router.py:_RT_IMAGE_SSE_EVENT_LINES`), the bare CR in a long line, a
second `event:` or a foreign field, `completed` only after a real completion
(T12) `tests/test_llm_router.py:gt_t12`; and the same end to end -- an upstream
`event: error` mentioning `.completed` recorded as an error with its slot freed,
a 70 KiB line with a bare CR, a real completion still `end=message_stop`, and a
comment-only trickle past `idle_timeout` a stall (T13)
`tests/test_llm_router.py:gt_t13`.

**Advertised image sizes.** Group U `tests/test_llm_router.py:group_u`
`tests/test_llm_router.py:GU_IDS`: `sizes` and `default_size` accepted on an
image route of each image kind (`openai`, `sdcpp`, `codex`) and landing on the
route, absent as none, `default_size` alone, one entry and the 32-entry cap,
while every malformed shape, a `default_size` outside `sizes`, a chat route and `default`
are refused by path without echoing the value, the cap written in the test and
not read from the module (U1) `tests/test_llm_router.py:gu_u1`; the models
entry carrying the two keys after `context_window` only where configured, then
`edit_formats` on every image entry, under every `?modality` filter (U2)
`tests/test_llm_router.py:gu_u2`; on a live `openai` router, a size outside the
list and a body with no size both reaching the peer byte for byte, with the keys
and `edit_formats` `["json", "multipart"]` shown over HTTP on the list and the
single-model path (U3) `tests/test_llm_router.py:gu_u3`; and `edit_formats` read
from the adapter flags in-process, `codex` `["json"]`, `openai`
`["json", "multipart"]`, `sdcpp` `["multipart"]` after `sizes` and `default_size`,
`[]` for a kind class with both flags off swapped into `KIND_CLASSES`, and absent
on a chat route (U4) `tests/test_llm_router.py:gu_u4`.

**Codex image routes (experimental).** Group S `tests/test_llm_router.py:group_s`
`tests/test_llm_router.py:GS_IDS` drives a codex OAuth backend through the N
group's rig (a TLS auth peer and a TLS codex peer) with synthetic fixtures: the
route config, the openai-oauth refusal kept (S1); the `/codex/images/...` paths,
byte-identical bodies of a generation and a JSON edit (`output_format` absent
or `png`), the login's Bearer and account id, `Accept: application/json`, no
`session_id`, `jpeg`/`webp` and every multipart edit refused with the peer
untouched, and a chat request on the same backend unchanged (S2); a 401, one refresh and the
same raw body resent, then the OpenAI-shaped re-login answer (S3); the
usage-limit and plan error mapping and the token scrub, with a 400 and a 429
echoing the account id relayed with `[redacted]`, and a string `detail` relayed
and scrubbed while a list, dict or number `detail` keeps the fixed text (S4)
`tests/test_llm_router.py:gs_s4`; and no token, account id or prompt in the log
or stderr (S5). The live run of 2026-10-27 is recorded above and in ADR 0028's
addendum, not as a fixture.

**The sdcpp kind.** Group R `tests/test_llm_router.py:group_r`
`tests/test_llm_router.py:GR_IDS` drives an `sdcpp` backend on a scripted peer whose
fixtures follow a live probe of a real sd-server (the 200 shape with
`generation_info` and the permissive CORS header, the string-error and
`server_error` + `message` 400/500s, an empty 404): the kind's config (a chat route,
an `http://` URL without `allow_private`, `allow_loopback` alone, the option bounds,
an unknown option by name, the kind list in the refusal) (R1); every request guard
and the allowed values that must reach the peer byte for byte (R2); the rebuilt
answer, key order, the dropped keys and headers, and nine malformed 2xx shapes as a
502 (R3); the error shapes, the 503 codes and the scrubbed echoes (R4); the same
loopback refusal as a `llamacpp` backend (R5); exactly `Authorization: Bearer
<key>` at the peer when a key is configured and no credential header when none is
(R6); R1 also accepts a key alone or with `auth_header` `authorization`, refuses
one beside `none` or `x-api-key` by `backends.<n>.auth_header`, and refuses a key
over a non-loopback `http://` URL while the same key over loopback loads; byte-identical multipart and JSON bodies with the
model not rewritten (R7); a 4 MiB `data` list mapped and a 2xx one byte over
`_UPSTREAM_BODY_LIMIT` a 502 (R8); no prompt, base64 or `generation_info` text in a
`--debug` log (R9); the marker refused in every case, spelling and field, braces and
JSON-looking text passed, the 32 KiB prompt cap (R10, R11); the refusal text and log
carry no prompt, with a control that reaches the peer (R12); and an upstream path no
route name or model spelling can change (R13); and the key absent from stderr,
the `--log-file`, the answer body, the route repr and the structured
upstream-failure WARNING (R14). J12, J39 and A14's refusal text carry
the sixth kind, and J42 pins `sdcpp` as image-only with the three image hooks and
none of the chat ones overridden.

**The rawllm kind.** Group V `tests/test_llm_router.py:group_v`
`tests/test_llm_router.py:GV_CASES` drives `rawllm` backends on a scripted peer,
with SSE fixtures `tests/files/llm_router/tf_rawllm_chat.sse` and
`tests/files/llm_router/tf_rawllm_messages.sse`, and was written threat-table
first, its first red case the response-head allow-list: no upstream header
reaches the client, only the fixed `Content-Type`, `Cache-Control` and framing
(V1); a truncated upstream never read as complete, once as SSE and once as JSON
(V2); the per-endpoint body caps at the boundary, 411 before 413, and
`/v1/messages` still on the plain `--body-limit` (V3); bearer before the body,
method, media type and query (V4); strict JSON, `model` and `stream` (V5);
`--max-llm-requests` — 429 at once, keyed on the backend's kind, released on
every exit (V6); the exact upstream request: the fixed path, the byte-exact body
and exactly `Authorization: Bearer <api_key>` (V7); the `anthropic-*` headers
(V8); a non-SSE answer to a stream request (V9); the SSE relay, byte-exact events,
the terminators, the size limits, an idle stall and a client hang-up (V10);
upstream errors, a 3xx never followed, the status map and a digit-only
`Retry-After` (V11); the config and command-line rules (V12); the `/v1/models`
listing and the `count_tokens` refusal (V13); no secret or payload in a log
(V14); and a case-variant `model` or `stream` key on `/v1/messages` to a
`rawllm` route refused 400 with every other kind unchanged (V15, the fix of
security finding F1); and an upstream that answers 413 on the head and closes
while a 12 MiB body is still being written is the client's 413 on chat and
messages, with `reason='upstream_413'` in the log, while an early 500 or an
early close with no answer stays the 502 and a plain 413 after the whole body
is relayed (V16, from the 2026-11-16 trigger; the scripted peer's `head_only`
switch reads the request head only) `tests/test_llm_router.py:gv_v16`
`tests/test_llm_router.py:ScriptedPeer`. J42 and J44 also pin the raw hooks and `RAW_PATHS`. The
end-to-end chain through a live gpu-router to its stub LLM app is case E6 of
the `gpu_router` suite ([[gpu-router]]).

**Deadlines in milliseconds.** A case whose observable is one of the router's
own deadlines — the ping interval, the relay tick, the pre-auth, header and
body bounds, the OAuth idle timeout and the shared-failure window — runs
against an in-process router of a privately loaded module with that constant
patched to milliseconds, the handler's class-level `timeout` included, since it
is bound when the class is defined; the same code path, waited out in
milliseconds `tests/test_llm_router.py:FastRouter`
`tests/test_llm_router.py:HFastRig`. Its log goes at DEBUG to a 0600 file
that I1 sweeps like a subprocess's stderr. A case that proves a real signal or
a real process exit stays a subprocess at the production values. The suite's
measured runtime and the forge timeout derived from it are in the `llm_router`
target's description `project-forge.yaml`.

The OAuth source has a suite of its own, `mcp_oauth`
`tests/test_mcp_oauth.py`: PKCE and state, the authorize URL, the request
builders, the token answer with every refusal typed, the JWT and ID-token
checks, the callback parse, the device flow, the callback listener over real
loopback sockets with a fake clock, and an AST contract over the source.

**The fixtures are synthetic.** Every `tf_*` file under `tests/files/llm_router/`
was hand-written: the llama.cpp and Mistral ones from the documented wire
shapes, because the user-gated captures M4 (a real llama-server) and M5 (a real
Mistral account) have not run, and the `tf_responses_*.sse` ones from the
Responses event contract; the cases resting on them print "defensive, not
observed", and no fixture holds a key value `tests/files/llm_router/README.md`.
The live checkpoints against codex and the platform API are recorded in ADR
0028's addendum, not in fixtures.

The router also sits in two fleet gates: the 3.9 API scope of the dependency
gate `tests/test_py_deps.py:NEW_39_SCOPE`, and the generator's declared-host
walk, which `python3 Scripts/amalgamate.py --check` covers
`Scripts/amalgamate.py:DECLARED_HOSTS`. Because the generator's hand-copy
census is INFO-grade, the router's own suite adds the FAIL-grade gates on its
three hand copies (group J).

## Declared limits

The module docstring lists the ones a user meets first `Scripts/llm-router.py`.
The list below is a summary and is not complete: the full list, with the
reasoning and severity of each item, is the "Declared limits" section of
[[0028-route-by-model-translate-at-the-edge]], and that ADR is the place to
read before relying on one of them. In brief:

- **Cleartext bearer under `--allow-remote`** (CWE-319). There is no inbound
  TLS, so a non-loopback bind belongs on a VPN interface, never a public one;
  `Host` is not checked on such a bind, and the bearer is the boundary.
- **No throttling of failed authentication** (CWE-307). Repeated 401s are not
  rate-limited; accepted because the token is at least 32 printable ASCII
  characters with at least 8 distinct, and the listener is loopback or VPN
  only. Each 401 or 403 writes one WARNING line, so the log grows with an
  unauthenticated peer's connection rate (CWE-779).
- **The pre-auth header bound is a mitigation** (CWE-770). A peer that
  reconnects as soon as it is cut can still keep every `--max-connections`
  slot busy, at one reconnect per slot every 5 s.
- **The lingering close is bounded, not free** (CWE-770). An authenticated
  client refused 413, 415 or 405 that then neither stops writing nor closes
  holds a handler thread and a `--max-connections` slot for up to
  `Scripts/llm-router.py:_HTTP_LINGER_S` (10 s) and can make the router read and
  discard up to `Scripts/llm-router.py:_HTTP_LINGER_BYTES` (64 MiB); a GET or
  HEAD client that ignores `Connection: close` after an authenticated 405 holds
  its handler the same way. An unauthenticated peer cannot trigger it. A body
  larger than the byte cap is closed as before, so its client can still miss
  the status. The `do_GET` 405 linger site has no test of its own.
- **The connection cap is per listener.** With several `--bind` addresses each
  listener has its own `--max-connections` semaphore, so the process can hold N
  times that many connections; per listener on purpose, so a flood on a LAN
  address cannot starve `127.0.0.1`. `--max-image-requests` and
  `--max-llm-requests` stay process-wide (`Scripts/llm-router.py:_RouterHttpServer._SHARED`),
  but the per-connection memory figure below scales with the number of
  listeners.
- **Authenticated worst-case memory** (CWE-770). Per connection, roughly the
  body, its translated copy and the larger of a full pump queue
  (`Scripts/llm-router.py:_RT_QUEUE_BYTES`, 16 MiB) and a non-stream upstream
  answer with its decoded text (2 ×
  `Scripts/llm-router.py:_UPSTREAM_BODY_LIMIT`, 64 MiB), plus the parsed
  objects, which are several times the bytes; times `--max-connections`, and
  that once per `--bind` listener. At the defaults, on one listener, the bytes
  alone are about 6 GiB. Lower `--max-connections` or
  `--body-limit` to shrink it. Image answers are the first that come near the
  64 MiB bound — one peaks near twice it while it is copied — and an edit upload
  near `--body-limit`, so this is the case that figure describes, not a
  theoretical one; `--max-image-requests` bounds how many image requests hold
  such buffers at once, the rest of the connections staying chat's.
- **A resolver that misses the connect deadline leaves its thread running**
  until the OS resolver gives up; under a stalled resolver such threads pile
  up, one per timed-out request.
- **The ready-file removal is best effort:** another writer can replace the
  file between the pid check and the unlink, and nothing is removed on SIGKILL
  or a crash.
- **Passthrough trusts the backend's bytes** within the line and event bounds.
- **`SSL_CERT_FILE` / `SSL_CERT_DIR` are honoured** for a backend with no
  `ca_file`; one with a `ca_file` is immune.
- **A silent wait before the first byte.** Nothing reaches Claude Code until the
  upstream status is known, and the relay kinds hold pings until the upstream's
  first event.
- **The scrubber matches fixed encodings only;** a secret encoded at an offset
  inside a larger string, or split across lines, is not caught.
- **The Mistral token count is an estimate,** and Mistral tool calls appear
  whole at the end of the turn, never streamed.
- **A cut tool call is judged on synthetic streams only.** The order in which
  codex sends a cut `function_call`'s `output_item.done` and the
  `response.incomplete` that ends the response is unmeasured; both orders, and
  no `output_item.done` at all, are handled and tested on synthetic events
  (M26). A cut call whose arguments are exactly empty still parses as `{}` and
  goes out as a `tool_use` with empty input (on codex and openai, unless its
  item is marked `incomplete`), as it did before the cap rule.
- **A Mistral refusal at EOF is not named.** The `translator_refused:` reason is
  set only for an upstream line; when a Mistral stream ends without `[DONE]`,
  `finish()` runs on the EOF and the reason stays `stream_ended_early`, even
  when it refused a tool call `Scripts/llm-router.py:_relay_loop`.
- **An image's token charge is a fixed, rough figure.** Providers price an
  image by its pixels, which the router never decodes; the local estimate
  charges `Scripts/llm-router.py:_RT_IMAGE_TOKEN_ESTIMATE` per image, and since
  that charge passes through `count_divisor`, a route with a divisor other than
  4 scales it too (about 750 at 8).
- **The list-form `function_call_output` is not measured live.** It is the
  documented Responses API shape, but whether the codex and `openai`-OAuth
  backends accept it has not been observed; the fallback is one profile row's
  `output_parts` set to false `Scripts/llm-router.py:ResponsesProfile`.
- **An image in a top-level system list is dropped silently** by mistral,
  codex/openai and llamacpp's `hoist-system` row while `vision` is true; only
  `vision: false` turns it into a refusal.
- **No per-image size limit;** an image is bounded only by `--body-limit`
  (32 MiB by default).
- **Passthrough request bodies are equal after parsing, not byte for byte**
  (the body is re-serialized after the model rewrite). The image endpoints are
  the exception: an image request's body goes upstream byte for byte and a 2xx
  image answer comes back byte for byte, which is why an image route's `model`
  must equal its route key — there is no model rewrite to alias it.
- **No metrics endpoint;** the DEBUG `req` line is the only per-request record,
  and only a POST gets one. A failed upstream call adds the WARNING
  `upstream failed:` line described under Logging; a successful request leaves
  no WARNING and there is no rate limit on that line.
- **`GET /v1/models` does not paginate.** `limit`, `before_id` and `after_id`
  are accepted and ignored: the whole list comes back with `has_more` false,
  and every entry's `created_at` and `created` are the router's start time, not
  a model's. `modality` is the one query key that changes the answer.
- **Image routes appear in Claude Code's model picker.** The list carries them by
  default, for the OpenAI SDK, and the picker sends no `modality` filter; an
  operator who does not want that runs the image routes in a router of their own.
- **Image uploads: no chunked body.** A chunked upload is a 411 like any chunked
  body, and an edit's images are bounded by `--body-limit` only, as in the
  per-image bullet above — raise it for large edits `Scripts/llm-router.py`.
- **An image call holds its slot until it ends.** `idle_timeout` is per read, not
  a total deadline, and nothing notices a departed client on the synchronous
  image path (the client-gone poll runs in the stream loop only), so the upstream
  call runs to its end and keeps its connection and its `--max-image-requests`
  slot. A streamed image answer is the exception: it runs in the stream loop, so
  a hang-up is noticed within a tick and the upstream is closed.
- **Streamed image answers are unmeasured live and memory-heavy.** The event
  names, the payload fields and the sizes come from the OpenAI documentation; a
  real partial image may exceed the 48 MiB line or 64 MiB event limits, which then
  end the stream with an in-band error. One stream can hold roughly four to five
  times its largest line, and `--max-image-requests` streams run at once, on top
  of the figure above. `idle_timeout` must exceed the wait for the first partial
  image (neither the router's pings nor the upstream's own `:` comments reset it).
  The codex image stream is not relayed at all. There is no cumulative
  client-write budget: a slow reader holds an image slot, bounded only by the
  30 s per-write socket timeout and by `--max-image-requests`.
- **The image relay trusts the upstream's 2xx.** It checks the media type and the
  first byte and the size bound, and neither parses nor scrubs the body.
- **A JSON edit's `image_url` values are fetched by OpenAI,** outside this
  router's address policy.
- **The `openai` image endpoints are unmeasured live.** No OpenAI Images API
  call has succeeded: the API-key account used had no credits. Whether
  api.openai.com accepts the JSON edit form alongside multipart (OQ-1) is open,
  and how its multipart parser reads an odd body is unknown — which is why the
  sniffer accepts only the canonical spelling rather than guessing the
  upstream's. The live SSE event names and sizes are unverified too (the bullet
  above). Measured live, by contrast: the codex image routes (generations and a
  JSON edit; a multipart edit and `jpeg` were tried and are refused) and an
  `sdcpp` backend against one sd-server build, both in *Image endpoints* above.
- **The codex image routes ride a private, unstable endpoint.** It may change or
  vanish without notice; a successful answer says nothing about the remaining
  quota, and what a quota-exhausted error looks like has not been seen, so its
  `type` and `code` reach the client only if they pass the token rule. The
  codex image stream is not relayed (`stream: true` is a 400). The router
  refuses `output_format` other than `png` and multipart edits on these routes
  because the backend ignores the first and rejects the second; if it ever
  honours either, the two guards are the lines to lift. A `detail` that is not a
  string (a validation-error list) is not relayed: the client sees the fixed
  "backend codex answered 400".
- **An sd-server has no authentication,** so the router's bearer protects only
  the router: the sd-server must be reachable through the router alone (see
  *Declared limits of `sdcpp`* above).
- **Two refusals on an image path stay Anthropic-shaped:** a header-defect 400
  and an unknown-path 404, both answered before the path is known.
- **The raw LLM relay trusts its upstream within bounds.** A `rawllm` backend is
  operator-configured, and a hostile upstream is outside the model: 2xx JSON and
  SSE content reach the client unscrubbed, a 2xx JSON answer is checked by its
  first byte only, and a relayed 4xx error text passes a pattern-based scrub, so
  a partial or encoded key echo or a private LAN name could pass
  ([[0035-one-gpu-several-apps]]).
- **The raw relay's buffered path does not notice a departed client** and has no
  total wall-clock deadline: `idle_timeout` is per read, so a request queued
  behind a long generation at a gpu-router sees no byte, and a `rawllm` backend
  in front of one needs an `idle_timeout` above the longest queue wait it should
  survive. Whether the upstream stops its work on a closed connection is the
  upstream's own behaviour.
- **An early upstream 413 is best effort.** The 413 is recovered only when the
  upstream's head is still readable after the broken pipe. This was found and
  measured on macOS; on Linux a reset can discard an unread response head, so
  some early 413s may still end as the 502 `Scripts/llm-router.py:_rt_send`.
  Since `e3a15a5` a gpu-router upstream lingers after its 413, so this
  recovery matters only for an upstream that does not linger or a body over
  its 64 MiB linger cap.
- **The raw endpoints parse before the slot.** Up to 32 MiB of JSON is parsed
  before `--max-llm-requests` is consulted, the same exposure class as the
  existing body limit. The caps (32 MiB chat, 4 MiB embeddings and rerank) and
  the in-flight default 8 are the router's numbers, not the owner's or the
  upstream's; they can cut a large embedding batch or a base64-image chat.
- **A stalled resolve is given up, not interrupted.** `getaddrinfo` cannot be
  cut, so a shutdown waits up to one `Scripts/llm-router.py:_RT_TICK_S` for a
  stalled resolve and leaves its thread running, as above. That a
  `shutdown(SHUT_RDWR)` wakes a stalled TCP connect was measured on Darwin 23
  only; router case C15 runs its connect half only where the kernel leaves a
  connect into a full backlog pending; elsewhere that half is skipped and the
  case, its resolve half still run, reports INFO.
- **The llama.cpp quirk references are unverified;** the issue numbers came
  from the feature brief.
- **The codex kind impersonates another client.** It sends the omp client's
  identity to the ChatGPT backend, a terms-of-service risk the user accepted;
  the identity was measured from one omp release and moves with every release.
- **No ID-token signature check, and no runtime discovery.** The `openai` ID
  token's claims are checked, its signature is not; the provider rows are
  static. The access token's claims (the account id and residency) are trusted
  because the token arrived on the TLS channel to the token endpoint, not
  validated under OIDC Core 3.1.3.7, which governs the ID token only.
- **Token persistence has windows.** A crash between the provider's rotation
  and the write, or a refresh that times out after the provider rotated, needs
  a re-login; so can a refresh answer whose check fails, since its rotated token
  is discarded, and a shutdown that arrives while the write waits on the config
  flock, since the wait gives up and the rotated token, kept in memory only, is
  lost with the process. A hand edit landing between the writer's re-check and its
  rename can be lost; the flock serializes only the router and `login`.
  Non-POSIX systems are unsupported. An interpreter without the
  directory-relative file operations gets no write-back at all.
- **The refresh lock is held across the token POST and the write**, so a waiter
  can give up with 503 while the holder is still legitimately writing. A
  shutdown interrupts a token POST, like every upstream call, from before its
  connect on (the ordered shutdown above).
- **The scrubber keeps a bounded number of superseded tokens**
  (`Scripts/llm-router.py:_RT_SCRUB_DYNAMIC_CAP`, 64); current ones are pinned
  and never evicted.
- **The reasoning signature is plain, not MAC'd,** and bound to the backend
  name: renaming a backend loses reasoning continuity.
- **Route `max_input_tokens` / `max_tokens` are advertised only,** never
  enforced, and whether Claude Code reads them is unmeasured.
- **An image route's `sizes` and `default_size` are advertised only.** A size
  outside the list reaches the upstream, which may honour it, refuse it or
  (codex) ignore it, and `default_size` is never filled in; the list is the
  operator's statement, not measured against the model, and whether a given
  client reads the two keys is unmeasured.
- **Effort is learned on mistral only;** `reasoning_effort_map` is a mistral
  option, and the Responses kinds learn no effort. Learned sampling and effort
  sets live as long as the process and are never written down.
- **`max` through the learned remap is exercised in-process only** (F30); a live
  Mistral model refusing `max` and teaching a supported set is unverified.
- **A non-stream answer's `dropped_thinking` is not on the `req` line,** and the
  refresh made before an access token expires leaves no trace on it.
- **The SIWC login is unverified live.** The namespace tool shape and the
  `openai` OAuth flow rest on the provider's documentation and on fakes; the
  live checkpoint for it has not run.
- **`capture_dir` puts the conversation on disk.** The captured body is the
  whole translated request, system text, tool results and replayed reasoning
  included; only the directory's mode (no group or other bit), the 0600 file
  and the symlink refusal protect it, and the latest body per route stays until
  the next request overwrites it `Scripts/llm-router.py:_rt_rs_capture`.
- **Whether `max_output_tokens` lifts codex's tool-call cut is unmeasured.**
  The codex backend was seen cutting a long tool call at about 4.5K output
  tokens when none is sent; the option exists to test whether a larger
  explicit value changes that (commit `9d5e350`), and no result is recorded.
