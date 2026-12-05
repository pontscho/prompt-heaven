---
name: 0098-mcp-sandbox-pre-check-a-plan-s-reads-against-sbx-s
type: roadmap-item
status: active
title: R-0098 · mcp-sandbox: pre-check a plan's reads against sbx's 256-entry read cap
description: Closed roadmap item R-0098 (done 2026-12-05).
id: R-0098
state: done
horizon: next
origin: user:2026-10-11:mcp-sandbox-read-cap-precheck
spec: spec-sbx-restricted-runner
blocked_by: []
tags: [mcp-sandbox, sbx]
closed: 2026-12-05
commit: f2e7593853c99bfcd27c90ca63c30139a4b59c82
---

# R-0098 · mcp-sandbox: pre-check a plan's reads against sbx's 256-entry read cap

## Why

Deferred item 15 of the Deferred to roadmap list in spec-sbx-restricted-runner, added at close-out from finding C2. mcp-sandbox admits a Mach-O closure of up to 512 images (_CLOSURE_IMAGES_MAX), but sbx refuses more than 256 read paths (_READ_CAP), so a keg with roughly 250 or more native modules makes node unplannable and the failure surfaces only as sbx's too-many-read-entries usage error. mcp-sandbox should count the computed reads against 256 and fail the plan with a named error. Decisions: ADR 0031 and ADR 0032.

## Log

- 2026-10-11 new->next: filed at close-out of spec-sbx-restricted-runner
- 2026-12-05 next->done: commit f2e7593853c99bfcd27c90ca63c30139a4b59c82
