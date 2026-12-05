---
name: 0116-messagebox-files-ai-soul-r-0072-client-side-of
type: roadmap-item
status: active
title: R-0116 · messagebox files (ai-soul R-0072): client side of peer file transfer
description: Closed roadmap item R-0116 (done 2026-12-05).
id: R-0116
state: done
horizon: now
origin: user:2026-12-04:messagebox-files-ai-soul-r0072
blocked_by: []
tags: [messagebox, scripts]
closed: 2026-12-05
commit: f1ede5541f3c3b87cd468a35605b89f3d98dec21
---

# R-0116 · messagebox files (ai-soul R-0072): client side of peer file transfer

## Why

ai-soul sent the final client contract for peer file transfer on 2026-12-04 (messagebox msg ms_HJtf6YKx50GzZek38Hxi0g). Source of truth: the ai-soul repo, docs/plans/r0072-peer-files-plan.md, Step 7 item 3 (about lines 2560-2617, commit c20fc91 on origin v2); later also docs/subsystems/peers.md under Client contract. Named messagebox files (ai-soul R-0072) because our own R-0072 is the mcp-proxy HTTP front.

DO NOT START until ai-soul messages that the daemon ships and its register answer carries files in features; until then the client must refuse a file locally. Status 2026-12-04: the daemon side is committed (ai-soul f53532d, register answers features project, superseded, files) but NOT deployed on para yet (msg ms_3fCnDn3NaOJek4_pecsYrw).

Scope, in short: (1) send and reply take a file absolute path: O_RDONLY|O_NOFOLLOW, fstat, regular file of at most 104857600 bytes; basename NFC judged by the mcp-skill input-name refusal plus no edge whitespace and no invisible-unsafe code points; one streamed POST /peers/files/upload (Authorization, Content-Length, X-Peer-Id, X-Peer-Instance-Key, X-Upload-Name percent-encoded at most 1536 chars) returning fileId, then /peers/send with fileId; statuses 400 name, 411 length, 404 peer, 409 superseded, 413 size or quota, 429/503 with Retry-After; an upload slower than 64 KiB per 30 s is cut. (2) poll: the spool message validator accepts an optional file of exactly fileId, name, size, type, sha256; a malformed file drops only that field. (3) hook: record validation and the frame take the optional file, one attribute line outside the text body plus a fetch hint. (4) new fetch function: POST /peers/files/get with peerId, msgId, instanceKey, streamed and capped at the frame size; written to cwd/.claude/messagebox/msgId/name, dirs 0700 without following symlinks, a .part file with O_EXCL|O_NOFOLLOW, sha256 checked against X-Peer-File-Sha256 and the frame, then link and unlink, never overwrite; the answer is path, size and type, never content. (5) a message from hub@ai-soul while hubModel is null cannot be replied to; the hint must not suggest a reply. (6) accepted residual: the client reads any local path the model names, no allowlist.

Defence in depth requested by ai-soul (their security review F1; the daemon now refuses such names with 400 at upload, but an older daemon could still pass one): the hook's file= attribute line must neutralise the system-reminder tag marker and the peer-message frame markers, raw and NFKD-folded, the same rule and fold as message text, and also comma, open and close square bracket, in the rendered name. Today a file key is dropped silently: the server's non-strict validator rebuilds the record from the contract keys only, and the hook's strict validator would reject the record.

Touches the _mcp_spool canonical source (regenerated into its hosts), mcp-messagebox, messagebox-hook, the stub hub and three suites.

## Log

- 2026-12-04 new->later: contract received from ai-soul, blocked on the daemon side
- 2026-12-04 later->later: edited why
- 2026-12-05 later->now [idea->active]: started
- 2026-12-05 now->done: commit f1ede5541f3c3b87cd468a35605b89f3d98dec21
