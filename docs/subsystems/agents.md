---
name: agents
type: subsystem
status: active
title: Minion Agents
description: Delegate-able sub-agents invoked via the Task tool to keep the main context clean.
sources:
  - ClaudeCode/agents
verified:
  commit: 0bbd343
  date: 2026-12-04
links:
  - overview
  - skills
  - 0022-a-someday-maybe-is-a-roadmap-item
  - 0038-the-lsp-backends-are-opt-in
  - 0040-a-worktree-is-a-per-call-root
---

# Minion Agents

The "minions" under `ClaudeCode/agents/` are delegate-able sub-agents invoked
via the Task tool. Each is a markdown file defining role, behavior, constraints,
and MCP tool routing. They iterate in their own sandboxes and return clean
reports, keeping the main context free of build/search/iteration noise — the
core principle stated in `ClaudeCode/CLAUDE.md`.

That routing is granted in each file's `tools:` list, and `tools:` is the only
place it can be granted: the web-facing minions — `minion-web-explorer`,
`minion-deep-researcher`, `minion-watson` and
`minion-inspector-security-officer` — each list
`mcp__mcp-webfetch__webfetch_call` there and keep the built-in `WebFetch` as an
explicit fallback, because the impersonating dispatcher gets through the
Cloudflare/Akamai-style bot detection the built-in cannot (see [[scripts]])
`ClaudeCode/agents/minion-web-explorer.md`. **An `mcpServers:` key grants
nothing** — a plugin agent's frontmatter ignores it at load time, so it reads as
a declared capability while conferring none; no file here has one, and the agent
suite treats writing one as a defect. And `webfetch` is not a tool name: the
dispatcher is `webfetch_call`, routed by `function="fetch"` — the only function
this fleet's prose may name, because it is the one the server advertises when it
refuses an unknown one.

Jenkins is granted the same way and to exactly two minions: `minion-watson` and
`minion-bug-hunter` list `mcp__mcp-jenkins__jenkins_call`, read-only — each
file prohibits `start_build`, `run_and_wait`, `replay_build` and `cancel_build`,
because a CI run is an outward-facing action on shared infrastructure
`ClaudeCode/agents/minion-bug-hunter.md` `ClaudeCode/agents/minion-watson.md`.

Two routing rules are written into many prompts at once rather than into one.
**purity's semantic functions are conditional.** Every minion that routes symbol
work to purity's clangd- or luals-backed functions says they work only when
mcp-purity was launched with `--clangd` / `--luals`, and that on the first
`LSP backend '...' is disabled` refusal it does not retry but falls back to
`search_for_pattern` / `find_file` plus Read and notes the fallback
`ClaudeCode/agents/minion-explorer.md` `ClaudeCode/agents/minion-code-verifier.md`
([[0038-the-lsp-backends-are-opt-in]]). **A worktree is named on every forge
call.** The three minions that build and test -- `minion-builder`, `minion-mason`
and `minion-bug-hunter` -- pass `project_root` with the worktree's path on every
`forge_call` when their working directory is a git worktree under
`<repo>/.claude/worktrees/<name>`, because a `cwd` there is refused and without
it forge builds the main checkout rather than their changes
`ClaudeCode/agents/minion-builder.md` `ClaudeCode/agents/minion-mason.md`
`ClaudeCode/agents/minion-bug-hunter.md` ([[0040-a-worktree-is-a-per-call-root]]).

## Roster

| Agent | Role |
|-------|------|
| `minion-explorer.md` | Read-only multi-round codebase reconnaissance |
| `minion-builder.md` | Build + test + fix cycles (cmake/make/forge) |
| `minion-runner.md` | Script/command run-fix-retry loops |
| `minion-watson.md` | Non-obvious bug/failure investigation, using purity's clangd/luals semantic functions when the server is launched with `--clangd` / `--luals`; on the first `disabled` refusal it falls back to `search_for_pattern` / `find_file` plus Read without retrying `ClaudeCode/agents/minion-watson.md` ([[0038-the-lsp-backends-are-opt-in]]) |
| `minion-inspector-plan.md` | Validate a plan against the live codebase before coding |
| `minion-inspector-implementation.md` | Audit a completed implementation against the plan |
| `minion-inspector-security-officer.md` | OWASP/CWE security review (plan- and code-mode) |
| `minion-web-explorer.md` | Single-shot external/web lookups |
| `minion-deep-researcher.md` | Comprehensive web research (10-15 parallel queries, `ClaudeCode/agents/minion-deep-researcher.md`) |
| `minion-mason.md` | Per-task build executor (LSP + forge) — the engine behind `p:implement`; its brief carries `YAML_PATH` and `DOC_PATH`, passed as `--yaml` to every task script and as `--doc` to `task-implementation-plan.py` (defaults `requirements.yaml` and `feature-implementation-plan.md` at the `docs/` root when a brief omits them) `ClaudeCode/agents/minion-mason.md` |
| `minion-feature-planner.md` | Authoritative feature implementation-plan writer — LSP-verified plan against the live codebase (Vitruvius); in canonical mode an `output_path` without `assigned_perspective` names the plan file, default `feature-implementation-plan.md` at the `docs/` root `ClaudeCode/agents/minion-feature-planner.md` |
| `minion-task-planner.md` | Task-plan writer — emits the task YAML (`requirements.yaml`, or the caller's `yaml_path`) with function-level tasks + dependency graph (Gantt) `ClaudeCode/agents/minion-task-planner.md` |
| `minion-code-reviewer.md` | Single-lens code-review finder — surfaces candidate findings through one lens (Statler) |
| `minion-code-verifier.md` | Single-candidate code-review verifier — CONFIRMED/PLAUSIBLE/REFUTED on a fresh read (Waldorf) |
| `minion-librarian.md` | Executor for the `p:wiki` skill — ingest/lint/query/init/adopt against the `docs/` wiki (Dewey) |
| `minion-bug-hunter.md` | Autonomous bug-closing executor — symptom in, reproduced/diagnosed/fixed/proven out (Quint) |

## When each is used

The delegation heuristic lives in `ClaudeCode/CLAUDE.md`: build/test ->
`minion-builder`; >~3 read/search calls on one topic -> `minion-explorer`;
non-obvious failure -> `minion-watson`; a reported bug to be fixed end-to-end ->
`minion-bug-hunter`; plan written -> `minion-inspector-plan`
then `minion-inspector-security-officer`; implementation finished ->
`minion-inspector-implementation` then `minion-inspector-security-officer`;
external information -> `minion-web-explorer` (quick) or `minion-deep-researcher`
(deep). The same file requires every builder, mason or bug-hunter brief to state
how much testing the change needs, a full suite run being the exception. The
planning chain is written by `minion-feature-planner` (implementation plan) then
`minion-task-planner` (the task YAML, `requirements.yaml` by default); the `p:code-review` / `p:branch-review`
pipeline fans out `minion-code-reviewer` (one per lens) into `minion-code-verifier`
(one per candidate); and `minion-librarian` maintains the `docs/` wiki.

Both `minion-watson` and `minion-bug-hunter` accept a failed Jenkins build
(`job_path` + `build_number`) as input and read it themselves, drilling down to
the failing stage instead of pulling the console
`ClaudeCode/agents/minion-watson.md`; the `p:mcp-jenkins` skill's big-log rule
sends a *why* to Watson, a *fix it* to Quint, and only a code-free log question
to `general-purpose` `ClaudeCode/skills/mcp-jenkins/SKILL.md`.

A *reported* bug — one with a symptom attached — goes to `minion-bug-hunter`, the
fleet's second executor `ClaudeCode/ARCHITECTURE.md`, where `minion-watson`
diagnoses and stops. It reproduces the symptom, employs `minion-watson` for the
root cause rather than re-deriving it, and fixes only a *contained* change: no
public API or signature change, no new dependency, no schema, protocol, or
on-disk-format change, no module-boundary refactor, no data mutation
`ClaudeCode/agents/minion-bug-hunter.md`. Anything past that boundary is reported
as a diagnosis with no code touched; that report may carry an optional
`ROADMAP CANDIDATE:` block, which Quint only proposes — it never runs
`roadmap.py`, and the item is written only if the user approves it
`ClaudeCode/skills/_lib/roadmap-proposal.md` — see
[[0022-a-someday-maybe-is-a-roadmap-item]]. Its evidence gate is a reproduction that
fails before the fix and passes after — promoted into the project's test tree as
a regression test; when no reproduction can be built, `minion-code-verifier` must
judge the root-cause claim before any edit, and no-reproduction plus
not-contained stops the run outright.

Skills that author these files are covered in [[skills]] (`p:writer-agent`).
