#!/usr/bin/env python3
"""An in-memory stand-in for the ai-soul hub's /peers/* routes.

Used by tests/test_messagebox.py (and by whoever builds the hook against the
same contract). Stdlib only; one ThreadingHTTPServer on 127.0.0.1:0; every
state lives in memory. It implements the six POST routes of the peer messaging
design (register, poll, list, send, status, bye) strictly enough that the
client's mistakes show up:

  * bearer check first (401), then a strict body (400: duplicate keys, NaN,
    unknown keys, wrong types, body over 64 KiB for send / 8 KiB otherwise),
    then the logic (404 for an unknown peer, a foreign token or an unknown
    target);
  * register: name uniqueness among live peers with -2 / -3 suffixes, case
    insensitive; (instanceKey, token) idempotence, another token 404; 16 live
    peers, the 17th 409; a peer is stale after `stale_s` without a poll;
  * the ack state machine queued < fetched < enqueued < read, forward only,
    `expired` absorbing, `undelivered` overridable by enqueued / read; acks for
    a message that is not the caller's are ignored;
  * poll lists the caller's queued messages in seq order, at most 20 and 64 KiB
    of text (always the first); send validates to / self / replyTo / text, the
    text rule being the hub's own (NFC, 1-8000 code points, 16 KiB, no
    control / bidi / format / separator / private / surrogate character other
    than \\n and \\t, no <system-reminder tag) and never echoed;
  * fault injection per route: `fault(route, kind, count=1, ...)`.

Fault kinds: status (status=429, retry_after=1), redirect (302 to a loopback
URL, `target` optional), drop (close without answering), slow (sleep
`seconds`, then answer normally), unknown_peer (404), raw (answer `body`
bytes with `status`). Faults of one route are consumed in the order added; the
route `*` matches every route. Every request is recorded in `requests`.

The raw bearer token is never stored in `requests`: only whether it was
accepted. `seen_tokens` is the set of Authorization values received, for the
tests that prove a token stayed home.

Two daemons (R-0074). The DEFAULT is the old one, the daemon before R-0074:
register takes exactly {instanceKey, name, host}, so a body carrying `project`
is a 400. That 400 is the client's protocol probe: such a request is recorded
with `probe: True`, and `count`, `bodies` and `times` leave probes out unless
asked (`probes=True`), so a row that counts registers keeps its meaning.
`StubHub(new=True)` is the R-0074 daemon: register takes an optional
`project` (`''` or the name grammar) and answers `project` and
`features: ["project", "superseded"]` (on a legacy body too); identity is
(token, lower(name), lower(project)) with no suffixing for a body that
carries `project`; a register for an address held by a non-gone row of the
SAME token takes it over (new key, same peerId, queue kept) unless that row
is a LIVE keyless (legacy) one; a live holder of another token, or a live
legacy row, is `409 {"error":"conflict"}` + `X-Peer-Refusal: name-taken`;
poll / send / bye take an optional `instanceKey` and answer
`409` + `X-Peer-Refusal: superseded` for a wrong key, or for none on a keyed
row (after the 404 check); list and status stay strict (an `instanceKey` there
is a 400); `from`, list rows and the send answer carry `project`; `to` is
`name[:project][@host]`. A stale keyed row is revived by its poll without a
rename. The `status` fault takes `refusal` to add the header to any status.

Files (R-0116, the ai-soul R-0072 daemon). `StubHub(new=True, files=True)`
answers `features` with `files` added (a `files` stub is always the new
daemon) and serves two more routes; on any other stub they are a 404:

  * `POST /peers/files/upload`, a raw body: bearer (401); one decimal
    `Content-Length` (else 411); `X-Upload-Name` present, at most 1536 chars,
    percent-decoding to strict UTF-8 and passing `hub_file_name_problem`, an
    independent port of the daemon's `peerFileNameProblem` (400); `X-Peer-Id`
    on the peer grammar and an optional `X-Peer-Instance-Key` on the key
    grammar (400); a length over `file_max` is a 413 WITHOUT reading the body;
    an unknown or foreign peer 404; the key guard 409 superseded; over
    `file_quota` (bytes of the caller's files, None = no quota) 413 without
    reading; then exactly `length` bytes (a short body 400), the type by magic
    (PNG, PDF, NUL-free UTF-8 text, else octet-stream), and the answer
    `{fileId, name, size, type, sha256}`. A refusal sent before the body is
    read ends in a lingering close (flush, shut down the write side, drain),
    so the client can read the status. The request is recorded with the
    relevant headers (never Authorization) and the bytes received.
  * `POST /peers/files/get`, strict JSON `{peerId, msgId, instanceKey?}`
    (400): the peer and key guard, then the message must be the caller's,
    unexpired and carry a file, else 404; the answer is the bytes with
    `Content-Type`, `Content-Length`, `Content-Disposition: attachment`,
    `Content-Security-Policy: sandbox` and `X-Peer-File-Sha256`.
  * `send` takes `fileId` (the `pf_` grammar, an unbound upload of the
    sender, else 400), binds it once, and `poll` adds the `file` meta.
  * `send_as_hub(to_peer_id, text, data, name)` puts a message with a file
    from `hub@ai-soul` (project `''`) into a queue, like the hub UI's send.

More fault kinds, for the file routes (`upload` / `get`): early (upload:
answer `status`, default 413, before reading the body, then the lingering
close), tamper (get: `sha=`, `length=` and / or `body=` override the
answer; `headers=` a list of (name, value) pairs sent after the usual head),
stall (get: send the head and `after` bytes, sleep `seconds`, then close),
drip (get: the head at once, then the body one byte every `interval` s;
upload: the body read, then the WHOLE answer, status line and head
included, one byte every `interval` s; both close after `seconds`). The text rule also refuses ai-soul's folded markers (its own fold of
the JavaScript `\\s` set, `_`, Pd and Mn after NFKD).
"""

import hashlib
import json
import re
import secrets
import socket
import threading
import time
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROUTES = ("register", "poll", "list", "send", "status", "bye")
RANK = {"queued": 0, "fetched": 1, "enqueued": 2, "read": 3}
ACK_STATES = ("fetched", "enqueued", "read", "rejected")
NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
KEY_RE = re.compile(r"[A-Za-z0-9_-]{22,43}\Z")
ID_RE = re.compile(r"ms_[A-Za-z0-9_-]{22}\Z")
MAX_BODY = {"send": 65536}
DEFAULT_MAX_BODY = 8192
MAX_LIVE_PEERS = 16
MAX_QUEUED_PER_PEER = 100
MAX_MESSAGES = 1000
POLL_BATCH = 20
POLL_TEXT_BYTES = 65536
POLL_MS = 3000
FEATURES = ["project", "superseded"]
ADDRESS_RE = re.compile(r"([A-Za-z0-9._-]{1,64})(?::([A-Za-z0-9._-]{1,64}))?(?:@([A-Za-z0-9._-]{1,64}))?\Z")
FILE_ROUTES = {"/peers/files/upload": "upload", "/peers/files/get": "get"}
PEER_RE = re.compile(r"pe_[A-Za-z0-9_-]{22}\Z")
FILE_ID_RE = re.compile(r"pf_[A-Za-z0-9_-]{22}\Z")
FILE_MAX = 104857600
UPLOAD_NAME_MAX_CHARS = 1536
LINGER_DRAIN_MAX = 128 * 1024 * 1024
# The ECMAScript \s set (u flag), spelled as code points: the stub's own copy.
JS_WHITE = {chr(c) for c in (9, 10, 11, 12, 13, 32, 160, 0x1680, 0x2028, 0x2029, 0x202F,
                             0x205F, 0x3000, 0xFEFF)} | {chr(c) for c in range(0x2000, 0x200B)}
RAW_MARKER_RE = re.compile(r"</?system-reminder", re.I)
FOLDED_MARKER_RE = re.compile(r"</?systemreminder|<<(?:end)?peermessage", re.I)


class Bad(Exception):
    def __init__(self, status, why="", headers=(), payload=None):
        super().__init__(why)
        self.status = status
        self.headers = tuple(headers)
        self.payload = payload


def _refusal(code):
    """A 409 with the closed X-Peer-Refusal code and the fixed body."""
    return Bad(409, code, headers=(("X-Peer-Refusal", code),), payload={"error": "conflict"})


def _no_dups(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def _no_const(name):
    raise ValueError("non-finite number")


def _hub_bad_char(ch):
    """The hub's invisible-or-unsafe test for one character."""
    cat = unicodedata.category(ch)
    cp = ord(ch)
    return (cat in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp") or 0xFE00 <= cp <= 0xFE0F
            or 0xE0000 <= cp <= 0xE0FFF or 0xFDD0 <= cp <= 0xFDEF
            or (cp & 0xFFFE) == 0xFFFE or cp in (0x034F, 0x115F, 0x1160,
                                                0x3164, 0xFFA0, 0x180E))


def hub_fold(text):
    """ai-soul's peerMarkerFold, the stub's own spelling: NFKD, then drop JS
    white space, '_', dash punctuation and non-spacing marks."""
    out = []
    for ch in unicodedata.normalize("NFKD", text):
        if ch in JS_WHITE or ch == "_" or unicodedata.category(ch) in ("Pd", "Mn"):
            continue
        out.append(ch)
    return "".join(out)


def hub_has_marker(text):
    return RAW_MARKER_RE.search(text) is not None or FOLDED_MARKER_RE.search(hub_fold(text)) is not None


def hub_file_name_problem(name):
    """ai-soul's peerFileNameProblem (src/types/peers.ts:325-340), ported
    independently of the client's file_name_reason: None, or the phrase."""
    if not isinstance(name, str) or len(name) == 0 or len(name) > 128:
        return "is not 1-128 code points"
    if any(sep in name for sep in ("/", "\\")):
        return "holds a path separator"
    if name.find("..") >= 0:
        return "holds .."
    if name[:1] in (".", "-"):
        return "starts with . or -"
    if name[0] in JS_WHITE or name[-1] in JS_WHITE:
        return "starts or ends with white space"
    if chr(0x2028) in name or chr(0x2029) in name:
        return "holds a line or paragraph separator"
    if any(_hub_bad_char(ch) for ch in name):
        return "holds an invisible or unsafe character"
    if name != unicodedata.normalize("NFC", name):
        return "is not NFC"
    if hub_has_marker(name):
        return "holds a system-reminder or peer-message marker"
    return None


def hub_file_type(data):
    """The type the hub stores for an upload, by magic."""
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"%PDF"):
        return "application/pdf"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "application/octet-stream"
    return "application/octet-stream" if b"\x00" in data else "text/plain"


def hub_text_problem(text):
    """The hub's text rule: None when fine, else a fixed phrase (never the text)."""
    text = unicodedata.normalize("NFC", text)
    if not 1 <= len(text) <= 8000:
        return "length"
    for ch in text:
        if ch in "\n\t":
            continue
        if _hub_bad_char(ch):
            return "character"
    if hub_has_marker(text):
        return "markup"
    try:
        if len(text.encode("utf-8")) > 16384:
            return "bytes"
    except UnicodeEncodeError:
        return "character"
    return None


class _QuietServer(ThreadingHTTPServer):
    """A dropped or abandoned connection is the test's doing, not a traceback."""

    def handle_error(self, request, client_address):
        return


class StubHub:
    def __init__(self, token=None, stale_s=90.0, ttl_s=7 * 86400.0, new=False, files=False):
        self.new = new
        self.files_on = bool(files and new)
        self.files = {}             # file_id -> {owner, name, size, type, sha256, data, bound}
        self.file_quota = None      # bytes per caller; None = no quota
        self.file_max = FILE_MAX
        self.token = token or "aisc1_" + secrets.token_urlsafe(24)
        self.tokens = {self.token}
        self.stale_s = stale_s
        self.ttl_s = ttl_s
        self.lock = threading.Lock()
        self.peers = {}             # peer_id -> dict
        self.messages = {}          # msg_id -> dict
        self.order = []             # msg ids in seq order
        self.seq = 0
        self.requests = []          # dicts: route, status, body, t
        self.seen_tokens = set()
        self.faults = []            # dicts
        self.server = _QuietServer(("127.0.0.1", 0), _make_handler(self))
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05}, daemon=True)

    # -- lifecycle ------------------------------------------------------------

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False

    # -- test knobs -----------------------------------------------------------

    def fault(self, route, kind, count=1, **kw):
        with self.lock:
            self.faults.append(dict(kw, route=route, kind=kind, left=count))

    def clear_faults(self):
        with self.lock:
            self.faults = []

    def add_token(self, token):
        with self.lock:
            self.tokens.add(token)

    def revoke_token(self, token):
        with self.lock:
            self.tokens.discard(token)

    def forget_peer(self, peer_id):
        """Make the hub lose a peer row (a purge): the next poll is a 404."""
        with self.lock:
            self.peers.pop(peer_id, None)

    def count(self, route, probes=False):
        with self.lock:
            return sum(1 for r in self.requests if r["route"] == route
                       and (probes or not r.get("probe")))

    def bodies(self, route, probes=False):
        with self.lock:
            return [r["body"] for r in self.requests if r["route"] == route
                    and (probes or not r.get("probe"))]

    def times(self, route, probes=False):
        with self.lock:
            return [r["t"] for r in self.requests if r["route"] == route
                    and (probes or not r.get("probe"))]

    def probes(self):
        """The register bodies the OLD daemon refused for their `project` member."""
        with self.lock:
            return [r["body"] for r in self.requests if r.get("probe")]

    def statuses(self, route):
        with self.lock:
            return [r["status"] for r in self.requests if r["route"] == route]

    def peer_by_name(self, name):
        with self.lock:
            for peer in self.peers.values():
                if peer["name"].lower() == name.lower() and not peer["gone"]:
                    return dict(peer)
        return None

    def message_state(self, msg_id):
        with self.lock:
            msg = self.messages.get(msg_id)
            return msg["state"] if msg else None

    def requeue(self, msg_id):
        """Put a message back to `queued` (the hub missed an ack)."""
        with self.lock:
            self.messages[msg_id]["state"] = "queued"

    def age_message(self, msg_id, seconds):
        with self.lock:
            self.messages[msg_id]["created"] -= seconds

    def enqueue(self, to_name, text, from_name="other", from_host="elsewhere", reply_to=None,
                from_project=None):
        """Put a message into `to_name`'s queue as if a peer had sent it.
        `from_project` puts a `project` into `from` (always there on the new
        daemon, `''` when not given)."""
        with self.lock:
            target = self._live_by_name(to_name)
            return self._new_message(None, target["peer_id"], from_name, from_host,
                                     text, reply_to, from_project)

    def peer_by_id(self, peer_id):
        with self.lock:
            peer = self.peers.get(peer_id)
            return dict(peer) if peer else None

    def uploads(self):
        """(headers, bytes received, status) of every upload request."""
        with self.lock:
            return [(dict(r.get("headers") or {}), r.get("data", b""), r["status"])
                    for r in self.requests if r["route"] == "upload"]

    def file_meta(self, file_id):
        with self.lock:
            entry = self.files.get(file_id)
            return self._meta(file_id, entry) if entry else None

    def send_as_hub(self, to_peer_id, text, data, name):
        """A message with a file from hub@ai-soul (project ''), as the hub UI
        sends one; returns (msgId, fileId)."""
        with self.lock:
            file_id = self._store_file(None, name, data)
            self.files[file_id]["bound"] = True
            msg_id = self._new_message(None, to_peer_id, "hub", "ai-soul", text, None, "")
            self.messages[msg_id]["file_id"] = file_id
            return msg_id, file_id

    # -- internals (lock held) --------------------------------------------------

    def _live(self, peer):
        return (not peer["gone"]
                and time.monotonic() - peer["last_seen"] <= self.stale_s)

    def _live_by_name(self, name):
        for peer in self.peers.values():
            if self._live(peer) and peer["name"].lower() == name.lower():
                return peer
        return None

    def _live_by_address(self, name, project):
        for peer in self.peers.values():
            if (self._live(peer) and peer["name"].lower() == name.lower()
                    and peer.get("project", "").lower() == project.lower()):
                return peer
        return None

    def _new_message(self, from_peer, to_peer, from_name, from_host, text, reply_to,
                     from_project=None):
        self.seq += 1
        msg_id = "ms_" + secrets.token_urlsafe(16)
        self.messages[msg_id] = {
            "msg_id": msg_id, "seq": self.seq, "from_peer": from_peer,
            "to_peer": to_peer, "from_name": from_name, "from_host": from_host,
            "from_project": from_project,
            "text": text, "reply_to": reply_to, "state": "queued",
            "created": time.time(), "updated": time.time(), "file_id": None}
        self.order.append(msg_id)
        return msg_id

    def _store_file(self, owner, name, data):
        file_id = "pf_" + secrets.token_urlsafe(16)
        self.files[file_id] = {"owner": owner, "name": name, "size": len(data),
                               "type": hub_file_type(data),
                               "sha256": hashlib.sha256(data).hexdigest(),
                               "data": bytes(data), "bound": False}
        return file_id

    def _meta(self, file_id, entry):
        return {"fileId": file_id, "name": entry["name"], "size": entry["size"],
                "type": entry["type"], "sha256": entry["sha256"]}

    def _from(self, msg):
        out = {"name": msg["from_name"], "host": msg["from_host"]}
        if self.new or msg["from_project"] is not None:
            out = {"name": msg["from_name"], "project": msg["from_project"] or "",
                   "host": msg["from_host"]}
        return out

    def _guard_key(self, body, peer):
        """R-0074 FR-6, after the 404 check: a wrong key, or none on a keyed row."""
        if not self.new:
            return
        key = body.get("instanceKey")
        if key is not None and not KEY_RE.match(key):
            raise Bad(400, "instanceKey grammar")
        if key is None and peer.get("keyed"):
            raise _refusal("superseded")
        if key is not None and key != peer["instance_key"]:
            raise _refusal("superseded")

    def _state_of(self, msg):
        if msg["state"] != "read" and msg["state"] != "expired" \
                and time.time() - msg["created"] > self.ttl_s:
            msg["state"] = "expired"
        return msg["state"]

    def _apply_ack(self, peer, msg_id, state):
        msg = self.messages.get(msg_id)
        if msg is None or msg["to_peer"] != peer["peer_id"]:
            return
        cur = self._state_of(msg)
        if cur in ("expired", "rejected"):
            return
        if state == "rejected":
            # only a message not yet handed to the session can be refused
            if cur in ("queued", "fetched"):
                msg["state"] = "rejected"
                msg["updated"] = time.time()
            return
        if cur == "undelivered":
            if state in ("enqueued", "read"):
                msg["state"] = state
                msg["updated"] = time.time()
            return
        if RANK[state] > RANK[cur]:
            msg["state"] = state
            msg["updated"] = time.time()

    def _peer_for(self, body, token_hash):
        peer = self.peers.get(body["peerId"])
        if peer is None or peer["token_hash"] != token_hash:
            raise Bad(404)
        return peer

    # -- the routes (lock held, body already strict) -----------------------------

    def handle(self, route, body, token_hash):
        return getattr(self, "_r_" + route)(body, token_hash)

    def _need(self, body, spec):
        for key, kind in spec.items():
            optional = key.endswith("?")
            name = key.rstrip("?")
            if name not in body:
                if optional:
                    continue
                raise Bad(400, "missing " + name)
            if not isinstance(body[name], kind) or isinstance(body[name], bool) \
                    and kind is not bool:
                raise Bad(400, "type " + name)
        extra = set(body) - {k.rstrip("?") for k in spec}
        if extra:
            raise Bad(400, "unknown key")

    def _answer(self, peer):
        out = {"peerId": peer["peer_id"], "name": peer["name"], "pollMs": POLL_MS,
               "staleMs": int(self.stale_s * 1000)}
        if self.new:
            features = list(FEATURES) + (["files"] if self.files_on else [])
            out.update(project=peer.get("project", ""), features=features)
        return out

    def _r_register(self, body, token_hash):
        if self.new:
            self._need(body, {"instanceKey": str, "name": str, "host": str, "project?": str})
        else:
            self._need(body, {"instanceKey": str, "name": str, "host": str})
        if not (KEY_RE.match(body["instanceKey"]) and NAME_RE.match(body["name"])
                and NAME_RE.match(body["host"])):
            raise Bad(400, "grammar")
        if "project" in body:
            return self._register_project(body, token_hash)
        existing = None
        for peer in self.peers.values():
            if peer["instance_key"] == body["instanceKey"]:
                existing = peer
        if existing is not None:
            if existing["token_hash"] != token_hash:
                raise Bad(404)
            if not existing["gone"]:
                existing["last_seen"] = time.monotonic()
                return self._answer(existing)
        live = [p for p in self.peers.values() if self._live(p)]
        if existing is None and len(live) >= MAX_LIVE_PEERS:
            raise Bad(409)
        name = body["name"]
        taken = {p["name"].lower() for p in live if p is not existing}
        n = 1
        while name.lower() in taken:
            n += 1
            name = "%s-%d" % (body["name"], n)
        if existing is None:
            existing = {"peer_id": "pe_" + secrets.token_urlsafe(16),
                        "instance_key": body["instanceKey"], "token_hash": token_hash,
                        "project": "", "keyed": False}
            self.peers[existing["peer_id"]] = existing
        existing.update(name=name, host=body["host"], gone=False,
                        last_seen=time.monotonic())
        return self._answer(existing)

    def _register_project(self, body, token_hash):
        """The new daemon's register for a body that carries `project`."""
        project = body["project"]
        if project and not NAME_RE.match(project):
            raise Bad(400, "project grammar")
        if not project and body["name"].lower() == "hub":
            raise Bad(400, "reserved")
        existing = None
        for peer in self.peers.values():
            if peer["instance_key"] == body["instanceKey"]:
                existing = peer
        if existing is not None:
            if existing["token_hash"] != token_hash:
                raise Bad(404)
            if not existing["gone"]:
                existing["last_seen"] = time.monotonic()
                return self._answer(existing)
        holder = None
        for peer in self.peers.values():
            if (not peer["gone"] and peer["name"].lower() == body["name"].lower()
                    and peer.get("project", "").lower() == project.lower()):
                if self._live(peer) or peer["token_hash"] == token_hash:
                    holder = peer
                    if self._live(peer):
                        break
        if holder is not None:
            live = self._live(holder)
            if live and holder["token_hash"] != token_hash:
                raise _refusal("name-taken")
            if live and not holder.get("keyed"):
                raise _refusal("name-taken")
            # takeover: the same peerId, a new key and host, the queue kept
            holder.update(instance_key=body["instanceKey"], host=body["host"], keyed=True,
                          gone=False, last_seen=time.monotonic())
            return self._answer(holder)
        live = [p for p in self.peers.values() if self._live(p)]
        if len(live) >= MAX_LIVE_PEERS:
            raise Bad(409)
        peer = {"peer_id": "pe_" + secrets.token_urlsafe(16), "instance_key": body["instanceKey"],
                "token_hash": token_hash, "name": body["name"], "project": project,
                "host": body["host"], "keyed": True, "gone": False, "last_seen": time.monotonic()}
        self.peers[peer["peer_id"]] = peer
        return self._answer(peer)

    def _r_poll(self, body, token_hash):
        self._need(body, self._keyed_spec({"peerId": str, "acks?": list}))
        peer = self._peer_for(body, token_hash)
        acks = body.get("acks", [])
        if len(acks) > 50:
            raise Bad(400, "acks")
        for ack in acks:
            if not (isinstance(ack, dict) and set(ack) == {"msgId", "state"}
                    and isinstance(ack["msgId"], str) and ID_RE.match(ack["msgId"])
                    and ack["state"] in ACK_STATES):
                raise Bad(400, "ack")
        self._guard_key(body, peer)
        if peer.get("keyed"):
            peer["gone"] = False            # a keyed row is revived without a rename
        elif peer["gone"] or not self._live(peer):
            peer["gone"] = False
            taken = {p["name"].lower() for p in self.peers.values()
                     if p is not peer and self._live(p)}
            name, n = peer["name"], 1
            while name.lower() in taken:
                n += 1
                name = "%s-%d" % (peer["name"], n)
            peer["name"] = name
        peer["last_seen"] = time.monotonic()
        for ack in acks:
            self._apply_ack(peer, ack["msgId"], ack["state"])
        out, total = [], 0
        for msg_id in self.order:
            msg = self.messages[msg_id]
            if msg["to_peer"] != peer["peer_id"] or self._state_of(msg) != "queued":
                continue
            size = len(msg["text"].encode("utf-8"))
            if out and (len(out) >= POLL_BATCH or total + size > POLL_TEXT_BYTES):
                break
            total += size
            item = {"msgId": msg_id, "seq": msg["seq"],
                    "from": self._from(msg),
                    "text": msg["text"], "replyTo": msg["reply_to"],
                    "sentAt": int(msg["created"] * 1000)}
            if msg.get("file_id") and msg["file_id"] in self.files:
                item["file"] = self._meta(msg["file_id"], self.files[msg["file_id"]])
            out.append(item)
        answer = {"messages": out, "seq": self.seq, "name": peer["name"]}
        if self.new:
            answer["project"] = peer.get("project", "")
        return answer

    def _keyed_spec(self, spec):
        return dict(spec, **{"instanceKey?": str}) if self.new else spec

    def _row(self, p, peer):
        row = {"name": p["name"], "host": p["host"],
               "lastSeenAt": int(time.time() * 1000), "self": p is peer}
        if self.new:
            row = {"name": p["name"], "project": p.get("project", ""), "host": p["host"],
                   "lastSeenAt": row["lastSeenAt"], "self": p is peer}
        return row

    def _r_list(self, body, token_hash):
        self._need(body, {"peerId": str})
        peer = self._peer_for(body, token_hash)
        peer["last_seen"] = time.monotonic()
        return {"peers": [self._row(p, peer) for p in self.peers.values() if self._live(p)]}

    def _target(self, to):
        """The live peer `to` names: the bare name on the old daemon, an
        address name[:project][@host] on the new one; None when there is none."""
        if not self.new:
            return self._live_by_name(to)
        match = ADDRESS_RE.match(to)
        if match is None:
            raise Bad(400, "to")
        target = self._live_by_address(match.group(1), match.group(2) or "")
        if target is not None and match.group(3) and match.group(3).lower() != target["host"].lower():
            return None
        return target

    def _r_send(self, body, token_hash):
        spec = {"peerId": str, "to?": str, "replyTo?": str, "text": str}
        if self.files_on:
            spec["fileId?"] = str
        self._need(body, self._keyed_spec(spec))
        if ("to" in body) == ("replyTo" in body):
            raise Bad(400, "exactly one of to / replyTo")
        peer = self._peer_for(body, token_hash)
        self._guard_key(body, peer)
        file_id = body.get("fileId")
        if file_id is not None:
            entry = self.files.get(file_id) if FILE_ID_RE.match(file_id) else None
            if entry is None or entry["owner"] != peer["peer_id"] or entry["bound"]:
                raise Bad(400, "fileId")
        reply_to = body.get("replyTo")
        if reply_to is not None:
            # routed by identity: the replied message's sender, never a name
            ref = self.messages.get(reply_to)
            if ref is None or ref["to_peer"] != peer["peer_id"]:
                raise Bad(400, "replyTo")
            target = self.peers.get(ref["from_peer"])
            if target is None or not self._live(target):
                raise Bad(404)
        else:
            target = self._target(body["to"])
            if target is None:
                raise Bad(404)
            if target is peer:
                raise Bad(400, "self")
        if hub_text_problem(body["text"]) is not None:
            raise Bad(400, "text")
        if len(self.messages) >= MAX_MESSAGES or sum(
                1 for m in self.messages.values()
                if m["to_peer"] == target["peer_id"] and m["state"] == "queued"
        ) >= MAX_QUEUED_PER_PEER:
            raise Bad(409)
        msg_id = self._new_message(peer["peer_id"], target["peer_id"], peer["name"],
                                   peer["host"],
                                   unicodedata.normalize("NFC", body["text"]), reply_to,
                                   peer.get("project", "") if self.new else None)
        if file_id is not None:
            self.files[file_id]["bound"] = True
            self.messages[msg_id]["file_id"] = file_id
        to = {"name": target["name"], "host": target["host"]}
        if self.new:
            to = {"name": target["name"], "project": target.get("project", ""),
                  "host": target["host"]}
        return {"msgId": msg_id, "to": to}

    def _r_status(self, body, token_hash):
        self._need(body, {"peerId": str, "msgIds": list})
        peer = self._peer_for(body, token_hash)
        ids = body["msgIds"]
        if not 1 <= len(ids) <= 50 or not all(
                isinstance(i, str) and ID_RE.match(i) for i in ids):
            raise Bad(400, "msgIds")
        out = []
        for msg_id in ids:
            msg = self.messages.get(msg_id)
            if msg is None or msg["from_peer"] != peer["peer_id"]:
                out.append({"msgId": msg_id, "state": "unknown", "updatedAt": 0})
            else:
                out.append({"msgId": msg_id, "state": self._state_of(msg),
                            "updatedAt": int(msg["updated"] * 1000)})
        return {"messages": out}

    def _r_bye(self, body, token_hash):
        self._need(body, self._keyed_spec({"peerId": str, "undelivered?": list}))
        peer = self._peer_for(body, token_hash)
        ids = body.get("undelivered", [])
        if len(ids) > 200 or not all(isinstance(i, str) and ID_RE.match(i) for i in ids):
            raise Bad(400, "undelivered")
        self._guard_key(body, peer)
        peer["gone"] = True
        for msg_id in ids:
            msg = self.messages.get(msg_id)
            if msg and msg["to_peer"] == peer["peer_id"] and self._state_of(msg) in (
                    "queued", "fetched"):
                msg["state"] = "undelivered"
                msg["updated"] = time.time()
        return {"gone": True}

    # -- the file routes (lock held) ---------------------------------------------

    def upload_admit(self, peer_id, key, length, token_hash):
        """Everything the hub judges before it reads an upload body: the size
        cap (413), the peer (404), the key guard (409), the quota (413)."""
        if length > self.file_max:
            raise Bad(413, "too large")
        peer = self._peer_for({"peerId": peer_id}, token_hash)
        body = {"peerId": peer_id}
        if key is not None:
            body["instanceKey"] = key
        self._guard_key(body, peer)
        if self.file_quota is not None:
            used = sum(f["size"] for f in self.files.values() if f["owner"] == peer["peer_id"])
            if used + length > self.file_quota:
                raise Bad(413, "quota")
        return peer

    def upload_store(self, peer, name, data):
        file_id = self._store_file(peer["peer_id"], name, data)
        return self._meta(file_id, self.files[file_id])

    def _r_get(self, body, token_hash):
        self._need(body, self._keyed_spec({"peerId": str, "msgId": str}))
        peer = self._peer_for(body, token_hash)
        self._guard_key(body, peer)
        msg = self.messages.get(body["msgId"]) if ID_RE.match(body["msgId"]) else None
        if (msg is None or msg["to_peer"] != peer["peer_id"] or self._state_of(msg) == "expired"
                or not msg.get("file_id") or msg["file_id"] not in self.files):
            raise Bad(404)
        entry = self.files[msg["file_id"]]
        return self._meta(msg["file_id"], entry), entry["data"]


def _make_handler(hub):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            return

        def _reply(self, status, payload=None, raw=None, headers=()):
            data = raw if raw is not None else json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            for key, value in headers:
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def _next_fault(self, route):
            with hub.lock:
                for fault in hub.faults:
                    if fault["left"] > 0 and fault["route"] in (route, "*"):
                        fault["left"] -= 1
                        return dict(fault)
            return None

        def _linger(self):
            """A lingering close: the answer is out, the write side shut, and
            whatever the client still sends is drained (5 s, 128 MiB), so its
            writes never meet a reset before it reads the status."""
            self.close_connection = True
            try:
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(5)
                total = 0
                while total < LINGER_DRAIN_MAX:
                    chunk = self.connection.recv(65536)
                    if not chunk:
                        break
                    total += len(chunk)
            except OSError:
                pass

        def _token_hash(self):
            auth = self.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else None
            with hub.lock:
                hub.seen_tokens.add(auth)
                ok = token is not None and token in hub.tokens
            return hashlib.sha256(token.encode()).hexdigest() if ok else None

        def _refuse_unread(self, record, status, headers=()):
            record["status"] = status
            self._reply(status, {"error": "refused"}, headers=(("Connection", "close"),) + tuple(headers))
            self._linger()

        def _do_upload(self, record):
            kept = ("Content-Length", "Content-Type", "X-Peer-Id", "X-Peer-Instance-Key",
                    "X-Upload-Name", "Accept", "User-Agent")
            record["headers"] = {k: self.headers.get(k) for k in kept if self.headers.get(k) is not None}
            record["data"] = b""
            fault = self._next_fault("upload")
            drip = None
            if fault is not None and fault["kind"] == "drip":
                drip, fault = fault, None
            if fault is not None:
                if fault["kind"] == "early":
                    self._refuse_unread(record, fault.get("status", 413))
                    return
                if self._fault("upload", fault, record):
                    self._linger()
                    return
            token_hash = self._token_hash()
            if token_hash is None:
                self._refuse_unread(record, 401)
                return
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,15}", lengths[0].strip()):
                self._refuse_unread(record, 411)
                return
            length = int(lengths[0].strip())
            raw_name = self.headers.get("X-Upload-Name")
            name = None
            if raw_name and len(raw_name) <= UPLOAD_NAME_MAX_CHARS:
                try:
                    name = urllib.parse.unquote(raw_name, errors="strict")
                except UnicodeDecodeError:
                    name = None
            peer_id = self.headers.get("X-Peer-Id") or ""
            key = self.headers.get("X-Peer-Instance-Key")
            if (name is None or hub_file_name_problem(name) is not None or not PEER_RE.match(peer_id)
                    or (key is not None and not KEY_RE.match(key))):
                self._refuse_unread(record, 400)
                return
            try:
                with hub.lock:
                    peer = hub.upload_admit(peer_id, key, length, token_hash)
            except Bad as exc:
                self._refuse_unread(record, exc.status, exc.headers)
                return
            chunks, left = [], length
            self.connection.settimeout(30)
            while left > 0:
                try:
                    chunk = self.rfile.read(min(65536, left))
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                chunks.append(chunk)
                left -= len(chunk)
            data = b"".join(chunks)
            record["data"] = data
            if len(data) != length:
                record["status"] = 400
                self.close_connection = True
                self._reply(400, {"error": "refused"}, headers=(("Connection", "close"),))
                return
            with hub.lock:
                meta = hub.upload_store(peer, name, data)
            record["status"] = 200
            if drip is not None:
                body = json.dumps(meta).encode("utf-8")
                self._drip(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                           b"Content-Length: %d\r\n\r\n" % len(body) + body, drip)
                return
            self._reply(200, meta)

        def _drip(self, data, fault):
            """`data` one byte every `interval` s until it is out or `seconds`
            have passed; then the connection closes."""
            self.close_connection = True
            interval, stop = fault.get("interval", 0.1), time.monotonic() + fault.get("seconds", 4.0)
            try:
                for i in range(len(data)):
                    if time.monotonic() >= stop:
                        return
                    self.wfile.write(data[i:i + 1])
                    self.wfile.flush()
                    time.sleep(interval)
            except OSError:
                pass

        def _do_get(self, record):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, DEFAULT_MAX_BODY + 1)) if length else b""
            fault = self._next_fault("get")
            tamper = stall = drip = None
            if fault is not None:
                if fault["kind"] == "tamper":
                    tamper = fault
                elif fault["kind"] == "stall":
                    stall = fault
                elif fault["kind"] == "drip":
                    drip = fault
                elif self._fault("get", fault, record):
                    return
            try:
                token_hash = self._token_hash()
                if token_hash is None:
                    raise Bad(401)
                if length > DEFAULT_MAX_BODY:
                    raise Bad(400, "size")
                try:
                    body = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dups,
                                      parse_constant=_no_const)
                except (ValueError, UnicodeDecodeError):
                    raise Bad(400, "json")
                if not isinstance(body, dict):
                    raise Bad(400, "shape")
                record["body"] = body
                with hub.lock:
                    meta, data = hub._r_get(body, token_hash)
            except Bad as exc:
                record["status"] = exc.status
                self._reply(exc.status, exc.payload if exc.payload is not None else {"error": "refused"},
                            headers=exc.headers)
                return
            sha, size, payload = meta["sha256"], len(data), data
            if tamper is not None:
                sha = tamper.get("sha", sha)
                size = tamper.get("length", size)
                payload = tamper.get("body", payload)
            record["status"] = 200
            kind = "text/plain; charset=utf-8" if meta["type"] == "text/plain" else "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % meta["fileId"])
            self.send_header("Content-Security-Policy", "sandbox")
            self.send_header("X-Peer-File-Sha256", sha)
            for key, value in (tamper or {}).get("headers", ()):
                self.send_header(key, value)
            self.end_headers()
            if drip is not None:
                self._drip(payload, drip)
                return
            if stall is not None:
                self.wfile.write(payload[:stall.get("after", 0)])
                self.wfile.flush()
                time.sleep(stall.get("seconds", 1.0))
                self.close_connection = True
                return
            self.wfile.write(payload)
            if len(payload) != size:
                self.close_connection = True

        def do_POST(self):  # noqa: N802
            if self.path in FILE_ROUTES:
                route = FILE_ROUTES[self.path]
                record = {"route": route, "status": None, "body": None, "t": time.monotonic(),
                          "auth": bool(self.headers.get("Authorization", ""))}
                with hub.lock:
                    hub.requests.append(record)
                    files_on = hub.files_on
                if not files_on:
                    record["status"] = 404
                    self._refuse_unread(record, 404)
                    return
                (self._do_upload if route == "upload" else self._do_get)(record)
                return
            route = self.path.rsplit("/", 1)[-1]
            if not self.path.startswith("/peers/") or route not in ROUTES:
                self._reply(404, {"error": "no route"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            limit = MAX_BODY.get(route, DEFAULT_MAX_BODY)
            raw = self.rfile.read(min(length, limit + 1)) if length else b""
            auth = self.headers.get("Authorization", "")
            record = {"route": route, "status": None, "body": None, "t": time.monotonic(),
                      "auth": bool(auth)}
            with hub.lock:
                hub.requests.append(record)
                hub.seen_tokens.add(auth)
            fault = self._next_fault(route)
            if fault is not None:
                if self._fault(route, fault, record):
                    return
            status, payload, headers = 200, None, ()
            try:
                token = auth[7:] if auth.startswith("Bearer ") else None
                with hub.lock:
                    ok = token is not None and token in hub.tokens
                if not ok:
                    raise Bad(401)
                if length > limit or len(raw) > limit:
                    raise Bad(400, "size")
                try:
                    body = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dups,
                                      parse_constant=_no_const)
                except (ValueError, UnicodeDecodeError):
                    raise Bad(400, "json")
                if not isinstance(body, dict):
                    raise Bad(400, "shape")
                record["body"] = body
                if route == "register" and not hub.new and "project" in body:
                    record["probe"] = True      # the old daemon refuses it: 400
                with hub.lock:
                    payload = hub.handle(route, body,
                                         hashlib.sha256(token.encode()).hexdigest())
            except Bad as exc:
                status = exc.status
                payload = exc.payload if exc.payload is not None else {"error": "refused"}
                headers = exc.headers
            record["status"] = status
            if route == "poll" and status == 200:
                record["delivered"] = [m["msgId"] for m in payload["messages"]]
            self._reply(status, payload, headers=headers)

        def _fault(self, route, fault, record):
            kind = fault["kind"]
            if kind == "status":
                headers = ()
                if fault.get("retry_after") is not None:
                    headers = (("Retry-After", str(fault["retry_after"])),)
                if fault.get("refusal") is not None:
                    headers += (("X-Peer-Refusal", str(fault["refusal"])),)
                record["status"] = fault.get("status", 503)
                self._reply(record["status"], {"error": "fault"}, headers=headers)
                return True
            if kind == "unknown_peer":
                record["status"] = 404
                self._reply(404, {"error": "fault"})
                return True
            if kind == "redirect":
                record["status"] = 302
                target = fault.get("target", hub.url + "/elsewhere")
                self._reply(302, {"error": "moved"}, headers=(("Location", target),))
                return True
            if kind == "drop":
                record["status"] = "dropped"
                self.close_connection = True
                try:
                    self.request.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return True
            if kind == "raw":
                record["status"] = fault.get("status", 200)
                self._reply(record["status"], raw=fault["body"])
                return True
            if kind == "slow":
                time.sleep(fault.get("seconds", 1.0))
                return False
            return False

    return Handler
