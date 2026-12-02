---
name: 0040-a-worktree-is-a-per-call-root
type: adr
status: active
title: A worktree is a per-call root -- params.project_root moves one forge_call to a git worktree of the served root
description: Decision to let a forge_call name a git worktree of the served root through params.project_root -- the effective root a per-call local in handle_forge_call, never a rebinding of self.project_root; containment by a prefix rule the owner chose (realpath exactly one level under realpath(served)/.claude/worktrees/, a .git regular non-symlink file, no final symlink, no '..', no NUL, no git call); accepted on every function including status, refused under an absolute --config -- after de8e595's foreign-cwd guard had left worktree subagents with no way to build their own tree; with the alternatives rejected, the code-mode security review (APPROVE) and its red-first fix round, the pre-existing subdirectory --config bug that round fixed, the test counts and the declared limits.
sources:
  - Scripts/mcp-forge.py:_select_project_root
  - Scripts/mcp-forge.py:handle_forge_call
  - Scripts/mcp-forge.py:_foreign_forge_config
  - Scripts/mcp-forge.py:_resolve_cwd
  - Scripts/mcp-forge.py:_md_code
  - Scripts/mcp-forge.py:handle_status
  - tests/test_forge_dispatch.py:group_g
  - tests/test_forge_dispatch.py:group_h
  - tests/test_param_contract.py
verified:
  commit: a44fe16
  date: 2026-12-02
links:
  - scripts
  - tests
  - agents
  - 0008-a-serialized-read-loop-looks-like-a-dead-server
  - 0016-a-cell-may-not-forge-a-boundary
---

# ADR 0040: A worktree is a per-call root

Status: accepted 2026-12-02 (owner decision on the containment rule),
implemented in `02759ff`. Every count below is the count at the moment of the
decision; the live values belong to `Scripts/mcp-forge.py`, `tests/run.py` and
the living pages [[scripts]] and [[tests]].

## Context

`de8e595` ("no silent green from a foreign cwd or an undefined env") closed a
reported silent green: a fuzz build into a worktree reported success while
compiling zero harnesses. Forge reads ONE descriptor, `<project-root>/<config>`,
and `cwd` only moves the subprocess, so a `forge_call` whose `cwd` pointed into a
git worktree ran the served root's commands, built and tested the unmodified main
tree, and reported that result as the worktree's. Since `de8e595` a `cwd`
(`params.cwd` or `settings.cwd`) inside a directory carrying its own
`project-forge.yaml` refuses the whole call before anything runs
`Scripts/mcp-forge.py:_foreign_forge_config` `Scripts/mcp-forge.py:_resolve_cwd`.

That guard was right, and it left a worktree subagent (builder, mason,
bug-hunter) with no way at all to build or test its own tree: the one lever it
had, `cwd`, is now refused by design, and the server's root is a launch flag.

## Decision

`params.project_root` moves ONE call to a git worktree of the served root.

- **Per call, never shared.** `_select_project_root` returns `(root, error,
  served)`: `served` is the served root when the call moved, `None` when it did
  not; `error` is a one-line refusal and then nothing of the call runs
  `Scripts/mcp-forge.py:_select_project_root`. `handle_forge_call` rebinds its
  LOCAL `project_root` from it before the config path, validate's `path`, `cwd`
  and `settings.cwd` are derived, so all of them resolve against the worktree
  `Scripts/mcp-forge.py:handle_forge_call`. `self.project_root` is written in
  `__init__` and never rebound; it is the anchor the worktree is checked against.
- **Containment (owner's choice: a prefix rule, no git call).** A value is
  accepted only when it is a string with no NUL byte and no `..` component; the
  given path (a relative one joined to the served root) does not end in a
  symlink; its realpath sits exactly one level below
  `realpath(served)/.claude/worktrees/`; it is a directory; its `.git` is a
  regular file, not a symlink and not a directory (a directory is a clone); and
  its descriptor `<worktree>/<config>` is not a symlink and resolves inside the
  worktree `Scripts/mcp-forge.py:_select_project_root`. Omitted, empty or the
  served root itself means the served root. No subprocess is spawned to decide.
- **Every function, status included.** `project_root` is in every
  `ACCEPTED_PARAMS` row and is tolerated on the no-function (status) call; a
  moved status names both the effective and the served root
  `Scripts/mcp-forge.py:handle_status`.
- **An absolute `--config` refuses it**, because the worktree would silently keep
  the served root's descriptor.
- The `cwd` refusal now points at the lever: if the foreign tree is a worktree
  under the served root's `.claude/worktrees/`, pass `params.project_root` instead
  `Scripts/mcp-forge.py:_resolve_cwd`.

## Alternatives rejected

1. **`cwd` into the worktree.** Refused by `de8e595`'s guard on purpose: `cwd`
   moves the subprocess, not the descriptor, which is exactly the silent green.
2. **Trust any directory with a `.git` file, or ask git (`git worktree list`).**
   The owner chose the prefix rule: Claude Code's worktrees live under
   `<root>/.claude/worktrees/<name>`, the rule is decidable from the filesystem
   alone, and the server spawns no subprocess to decide containment.
3. **Rebind `self.project_root` for the call.** The server dispatches requests
   concurrently ([[0008-a-serialized-read-loop-looks-like-a-dead-server]]); a
   shared field would let one call's worktree leak into another's.

## Security review

Code-mode review 2026-12-02: **APPROVE**. Four findings fixed, each red first
(the fix round's 12 new cases: 9 failed before the fix, the 3 that passed are
group H's controls):

- **F2 LOW** -- a worktree whose descriptor is a symlink, or whose descriptor
  path leads out of the worktree through a symlinked directory, is now refused
  (CWE-59) `tests/test_forge_dispatch.py:group_g` `tests/test_forge_dispatch.py:group_h`.
- **F6 LOW** -- the status reply echoed paths unescaped in a code span; a newline
  or backtick in a worktree name could break it. `_md_code` now renders one span
  nothing inside can break, and refusal paths are `repr()`'d
  `Scripts/mcp-forge.py:_md_code` (the fleet rule is
  [[0016-a-cell-may-not-forge-a-boundary]]).
- **F7 INFO** -- `islink` is lexical; with a `..` component it could test a
  different entry than the kernel resolves. A `..` component is now refused
  outright.
- **F9 INFO** -- a NUL byte made `realpath` raise `ValueError` (Python 3.13+). It
  is now refused by name before any filesystem call, and any `ValueError` /
  `OSError` while examining becomes a refusal.

Suppressed, as the same-uid baseline or pre-existing: F1 (TOCTOU between check
and use), F3 (worktree authenticity), F4, F5, F8, F10.

The review also found a **pre-existing bug**, fixed in the same round: under a
subdirectory `--config` (`ci/forge.yaml`) `_foreign_forge_config` probed only
the basename, so a worktree's `ci/forge.yaml` was never found. It now probes
`<dir>/<cfg_path>`, the full relative path, and an absolute `--config` its
basename `Scripts/mcp-forge.py:_foreign_forge_config`
`tests/test_forge_dispatch.py:group_h`.

## Test evidence

`forge_dispatch` 36 -> 57 (group G, 21 cases; 19 of 21 failed red first, the 2
that passed a control and the non-string refusal the old unknown-param refusal
already gave) -> 69 (the fix round: group H and the hardening cases; 9 of 12
failed red first) `tests/test_forge_dispatch.py:group_g`
`tests/test_forge_dispatch.py:group_h`. `param_contract`'s forge host now
requires `{max_answer_chars, project_root}` in every row, with
`handle_forge_call`'s `params` as a second "every" root `tests/test_param_contract.py`.

## Consequences

- The builder, mason and bug-hunter briefs pass `project_root` on every
  `forge_call` from inside a worktree (`ClaudeCode/agents/minion-builder.md`,
  `ClaudeCode/agents/minion-mason.md`, `ClaudeCode/agents/minion-bug-hunter.md`;
  see [[agents]]); without it they build the main checkout.
- A running mcp-forge serves the parameter only after a restart; until then it
  refuses `project_root` as an unknown parameter.

## Declared limits

- The `_resolve_cwd` refusal still echoes `cwd` and the foreign descriptor path
  raw, unlike `_select_project_root`'s `repr()`'d refusals
  `Scripts/mcp-forge.py:_resolve_cwd`.
- A `..` inside `--config` makes every worktree call fail closed: the joined
  descriptor resolves outside the worktree and is refused.
- Worktree authenticity is not checked beyond the shape of the `.git` file; a
  same-uid process that can create `<root>/.claude/worktrees/<name>/.git` can
  name any tree it built there (same-uid trust model).
