---
name: tests
type: subsystem
status: active
title: Test Fleet
description: The stdlib-only functional test fleet — one explicit entry point, a two-layer harness, case counts written down once and machine-checked, and a severity model where FAIL is reserved for rules that cannot flap.
sources:
  - tests
  - project-forge.yaml
verified:
  commit: f1ede55
  date: 2026-12-05
links:
  - agents
  - skills
  - scripts
  - mcp-proxy
  - llm-router
  - 0027-the-proxy-relays-it-never-composes
  - generated-regions
  - layer-contract
  - 0005-approve-the-wrapper-not-the-command
  - 0008-a-serialized-read-loop-looks-like-a-dead-server
  - 0009-the-first-reader-is-a-cold-model
  - 0011-a-truncated-payload-carries-the-first-cookie
  - 0013-the-ceiling-is-a-payload-class
  - 0016-a-cell-may-not-forge-a-boundary
  - 0020-the-prompt-is-its-own-block
  - 0022-a-someday-maybe-is-a-roadmap-item
  - 0023-the-websocket-client-is-a-sixth-domain
  - 0024-pure-python-39-and-the-stdlib
  - 0026-speak-chrome-from-the-stdlib-verify-by-default
  - chrome-profile-refresh
  - 0029-the-http-front-is-a-domain
  - 0030-point-at-the-near-miss-never-resolve-it
  - 0015-ambiguity-is-the-defect
  - 0010-a-handler-failure-must-reach-iserror
  - 0017-a-silent-zero-is-the-defect
  - 0031-sbx-restricted-mode
  - 0032-a-runner-behind-a-proxy
  - 0033-egress-through-an-allowlisting-proxy
  - mcp-sandbox
  - mcp-skill
  - mcp-gd
  - 0036-own-code-not-a-remote-server
  - requirements-yaml
  - gpu-router
  - 0034-sd-router-a-supervisor-and-proxy-for-sd-server
  - 0035-one-gpu-several-apps
  - 0038-the-lsp-backends-are-opt-in
  - mcp-messagebox
  - 0037-a-session-is-an-explicit-host-set
  - 0019-only-gate-on-what-you-can-prove
  - wiki-engine
  - pack
  - 0039-a-mounted-wiki-is-read-only-and-untrusted
  - 0003-the-trigger-travels-with-the-tool
  - 0040-a-worktree-is-a-per-call-root
---

# Test Fleet

`tests/` is a stdlib-only, zero-dependency functional test fleet: one entry point
(`tests/run.py`), one shared plumbing module (`tests/_harness.py`), the in-process
suite modules its `SUITES` table registers plus a subprocess smoke check, and a
committed fixture tree under `tests/files` — C/Lua sources for the language
servers, and recorded measurements for the HTTP client and its decoders. Two organising ideas explain
nearly every design choice in the tree, and both exist because the repo already
paid for the alternative.

## Idea 1 — every typed number is machine-checked

The `SUITES` table in `tests/run.py` is the single place a suite's case count is
written down. The banner prints it, and the runner asserts it against what the
suite actually reported; a mismatch is a hard failure with an error that tells
you to fix the table. The reason is stated where the table is defined: *"A count
that lives in prose and is checked by nobody is a lie waiting to happen — this
repo shipped six of them."*

A declared count of `None` is not laziness — it means the count is **data-derived
rather than a fixed case table**. `spawn_stdin` emits one case per spawn site it
finds, so the gate is the invariant (every site passes an explicit `stdin=`), and
a drift line reading `265 != 262` would be a strictly worse error message than
naming the new site. The rule the tree follows: *"What is typed gets checked;
what is derived gets derived."* `tests/README.md` The same instinct removes the
fleet size from human hands — `tests/run.py` computes it from
`Scripts/_mcp_smoke_test.py`'s own table, because a hand-maintained copy was
wrong within a day of being written.

`None` is **not** the default for a per-server suite, though, and the per-server
rows say so where somebody would go looking: `read_loop`, `wire_log`,
`handler_crash` and `protocol_version` each emit a fixed multiple of the fleet size and each **types** its count anyway
`tests/run.py`. The reason is written beside every one of them, and it is the
exact inverse of `mcp_footprint`'s: there a moved count would fire on a
legitimately added server, so pinning it would buy a false failure; here *a
server appearing without a declared row is the defect*, so a count that moves
when the roster moves is the alarm working rather than noise. Same arithmetic,
opposite verdict — which is why the choice is argued per suite instead of read
off the shape.

Note what this gate does **not** cover: it compares the `SUITES` table against
the run, and nothing else. A case count repeated in a module docstring is
outside it — which is why the convention is to never write one there, and why a
docstring in `tests/test_inspect_validate.py` claiming 94 cases for a suite then
declaring 119 survived fully green runs until `57c1bda` removed it.

## Idea 2 — severity is argued, not assumed

Every rule's severity is a written decision, and the criterion is whether the
rule can **flap on ordinary work**. The clearest statement of the test is in
`tests/test_name_existence.py`, defending a FAIL: the rule fires on a structural
frontmatter key, the corpus now carries zero of them, so *"the rule has no live
subject, so it cannot flap on an ordinary prompt edit. It can only fire on a
REGRESSION — precisely the event worth breaking a build for."*

The inverse governs everything that fires on prose. Rule 3b in the same suite
scans agent bodies for tool prescriptions, and prose editing is this repo's main
activity, so a false FAIL there would fire constantly. INFO is likewise chosen
where a finding is a measurement rather than a verdict (`mcp_footprint` is a
measuring tape almost everywhere), or a knowingly-open gap that has not been
decided yet — turning those into gates *"would report a decision that has not
been made yet as a regression"* (`tests/test_mcp_footprint.py`).

**That last reason can expire, and watching one expire is the useful half.** The
sentence names its own precondition — a decision — so a landed decision does not
merely permit the promotion, it withdraws the argument for the INFO.
[[0013-the-ceiling-is-a-payload-class]] ratified the fleet's three output
ceilings as three payload classes, and exactly one server finding in
`mcp_footprint` became a gated FAIL: `ceiling-deviation-says-why`, which asserts
that a server carrying a non-default ceiling wrote its reason down. It clears the
flap test for the ordinary reason — an int and a comment, both already in the
repo, no environment, no binary, no clock — but the part worth copying is that
the promotion was a **reading** of a condition the suite had itself recorded,
not a fresh argument. Conformance as a whole stays INFO, because that ADR
licenses a deviation on the default alone and leaves the other two criteria open.
The same decision later carried a second finding over:
`every-registered-server-declares-a-ceiling` fails a registered server with no
reply-ceiling constant, or one outside the three classes — the blind spot where
`mcp-forge` and `mcp-gdc` had sat, invisible to the deviation gate because it
could only judge a constant that existed.

INFO rows are printed, not swallowed, and that is the point: a knowingly-open
gap stays **visible**, so promoting a tree to gated later is a scope decision on
printed data rather than a fresh audit (`tests/test_spawn_stdin.py`).

## The suppressor — and the one that was removed

A **suppressor** is a documented contextual condition that demotes a candidate
FAIL to an INFO-with-evidence row. The live ones are documented in
`tests/test_name_existence.py`:
a tool whose server is not registered cannot be granted, so naming it is a
retirement note; an illustrative context on the mention line (`e.g.`, `for
example`, `such as`, `etc.`); and a negative or delegating context — a
"does-not-exist" sentence nearby, or another agent named on the line, where the
agent's own name pointedly does not count. The window is asymmetric on purpose:
negative context counts within ±1 line, the other two must be line-exact, so a
neighbouring `e.g.` cannot excuse a prescription of its own.

The subsystem's cautionary tale is the **fourth suppressor, since removed**. It
excused a missing grant whenever the agent's frontmatter disagreed, and its only
live subject turned out to be a real defect it was hiding — leaving one minion
silently unable to perform the documentation lookup its own routing table
prescribed. The conclusion is recorded in the source and is the reason the
related rule now fails on the key rather than reasoning about it: *"That is the
cost of answering a platform question with a suppressor instead of a fact."*

Suppressors are themselves negative-controlled. A synthetic agent corpus pins
the exact expected severity of every case, and **INFO and silence are asserted as
hard as FAIL** `tests/test_name_existence.py` — because an over-eager suppressor
produces exactly the same "no FAIL" as a correct one.

## The harness contract

`tests/_harness.py` is deliberately two layers rather than one abstraction,
*"because the suites do NOT speak the same protocol and must not be forced
through one"*: a protocol-agnostic layer (options, suites, results, temp
workspaces, process running) and a JSON-RPC client used only by suites that
drive an MCP server child.

The single most load-bearing detail: **status is the display verdict, `problems`
is the actual one.** Pass/fail accounting is driven by `problems` alone, so an
INFO case that trips a hard invariant — non-zero exit, dirty stderr — still
counts as a failure while keeping its informational label.

There is also an undeclared fourth status. `SKIP` is not a harness constant;
`name_existence` and `mcp_footprint` define it locally as a plain string, and because a `SKIP` row carries no
problems and is not `INFO`, the group tally counts it as a **PASS**. `purity_lsp`
does the opposite, recording its skips as `INFO` so a host without clangd or
lua-language-server stays green without inflating the pass count; its group K
needs neither binary and never skips. Two
incompatible conventions — worth knowing before reading a tally.

Rendering has two modes so neither ported driver lost its output shape: streamed
one-line-per-case, or buffered and grouped into `=== group (pass N, fail N, info
N) ===` blocks.

The harness also owns the fleet's **repo-pollution detectors**, and they are a
pair with a deliberate asymmetry: `pycache_snapshot` for bytecode
`tests/_harness.py:pycache_snapshot` and `repo_tree` for path names
`tests/_harness.py:repo_tree`. Both walk from the repo root and both skip
`.git`, which churns on its own. Only `repo_tree` also skips the scratch area,
and that difference is the point rather than an oversight: a write under
`.claude/tmp` is legitimate work by a suite that owns a sandbox there, while a
`.pyc` under it is litter like any other — so the bytecode half deliberately
sees `ClaudeCode/`, `docs/` and the scratch area too.

A suite takes the snapshot at its start and again in its hygiene group, failing
on `after - before`. Neither set of users is written down here, and both are
open: every suite that snapshots path names also snapshots bytecode, but not the
reverse — the bytecode half is strictly the larger set. The case id is not a
reliable handle either, because the same check is registered as
`no-new-repo-paths`, `k-no-new-repo-paths` and `no new repo paths` in different
suites; read the hygiene group, do not grep the name. `repo_tree` lived as four
hand copies until one of them independently grew the scratch-area exclusion and
the other three never learned it; homing it beside its twin is what ended that.
The `SUITES` table was not touched by that move `tests/run.py`, so Idea 1's own
gate is what certifies those four kept their case counts.

Two details of the homed version are recorded decisions rather than incidental.
The scratch area is excluded **at any depth** `tests/_harness.py:SCRATCH_DIR`,
mirroring `.gitignore`'s deliberately unanchored `**/.claude/tmp`, because a
root-anchored skip would be *narrower than the concept it is named after* — and
that mirroring is a **declared** divergence, not a silent hand-copy: the check
is an `os.walk` over path names that deliberately never consults git, since a
git dependency would change what it measures into "did some future `.gitignore`
excuse this mess". And the match is on whole path components, never
`str.startswith` `tests/_harness.py:_is_scratch_dir` — `".gitignore"` starts
with `".git"`, and the prefix test this replaced silently ate that file out of
the snapshot.

## The roster

One registry entry per suite in `tests/run.py`: the in-process Python suites
listed below plus `smoke`, which runs `Scripts/_mcp_smoke_test.py` as a
subprocess and reports *servers* rather than cases. Every suite has a matching
`forge` target in `project-forge.yaml`, each requiring the `syntax` prerequisite.
That direction does **not** invert, and the table below is keyed on suites only:
forge's `test` group also carries targets that are not suites and have no row
here — `test.amalgamate_check` wraps `Scripts/amalgamate.py --check`, the
generator's own CLI staleness gate, which takes the same `syntax` prerequisite
but reports an exit code rather than a case count `project-forge.yaml`.

There is no suite count in that sentence on purpose. The one it used to carry was
two suites behind by the time anyone noticed — Idea 1's own failure mode, showing
up in the page that argues for it. The table below is the roster, `tests/run.py`
is the registry, and the run is the only thing that knows the totals.

| Suite | What it verifies |
|---|---|
| `inspect_validate` | the `mcp-inspect` validation family against fixtures, including the reported error line number; the JSON validator keeps the stdlib's verdict (`NaN` still OK) but refuses an integer literal over `Scripts/mcp-inspect.py:JSON_INT_LITERAL_LIMIT` (4300) characters as a FAIL row at its line and column, never a crashed validator, with a literal of exactly that length accepted (R-0092); and the param gate live, where `versions` takes `tools` / `tool` / `name` / `names` and two or more of them in one call are refused, naming the spellings sorted whichever order they arrived in ([[0015-ambiguity-is-the-defect]]); and group S, `md_outline`: the `wc -l` count and the exact header rows of a fixture that puts one trap per line — a `#` inside a backtick, a tilde and a longer fence, a fence that a different or shorter mark does not close, `#nospace`, a four-space indent, seven hashes, a Setext title skipped by design — then `max_level` / `limit` / `offset` paging, CRLF, no final newline, an empty file, the count cross-checked against the bytes of `docs/INDEX.md`, the aliases, and every refusal `tests/test_inspect_validate.py:OUTLINE_EXPECT` `tests/test_inspect_validate.py` |
| `mcp_first_guard` | the deny-guard hook: DENY iff the permission decision says so |
| `sbx_gate` | the grant-only gate — the guard suite's inverted mirror, where empty stdout is the safe outcome; plus the helper's offline containment group, which pins the Seatbelt `/dev/null` sink as a literal write-allow emitted with and without `--ro`, the only write-allow `--ro` keeps and shadowed by no later write-deny, and a live Seatbelt group on macOS with `sandbox-exec` (INFO elsewhere, and when a nested sandbox refuses to apply a profile) that runs the real helper and proves `stdin=DEVNULL` and an `O_RDWR` open of `/dev/null` work under `--write .` and under `--ro` while a write outside the scope is still EPERM `tests/test_sbx_gate.py:_run_live_seatbelt`; and the security review round 1 rows in the whitebox group `tests/test_sbx_gate.py:_run_whitebox` — a form feed, vertical tab, carriage return, U+00A0 or U+2003 forging a phantom bare `--` before `--net` (G1), a `[x]` bracket glob in a scope or a value (G2), `~+`, `~-` and `~user` scopes (G3), a non-zero `--rlimit-core` (R1) and the `+N` form of `--rlimit-nproc` (R2) all prompting, each beside a control that keeps the narrow form auto-allowed (a tab-separated command, a target `~/x`, `--rlimit-core 0`, `--rlimit-nproc 512`); round 3 added H1, a `--write` scope that equals or contains a socket directory (`/`, `/var`, `/tmp`, a `/var/run/..` spelling, with no `.git` so the project root is the cwd), and R2, a scope under `/run`, `/var/run` or `/var/snap`, all prompting; the egress work added EG1-EG5, `--egress-port` and `--egress-socket` prompting in the bare, `=` and abbreviated forms, beside the EG-ctl control that keeps `--restrict-reads --clean-env` auto-allowed `tests/test_sbx_gate.py` — [[0005-approve-the-wrapper-not-the-command]], [[0031-sbx-restricted-mode]], [[0033-egress-through-an-allowlisting-proxy]] |
| `sbx_seccomp` | `sbx --seccomp`: the x86_64 BPF allowlist run through the suite's own BPF interpreter against an independent copy of the syscall header, on any OS; `_bwrap_argv` kept a pure `Scope -> argv` function whose golden argv carries the fresh `/dev`, the empty `/run`, `/tmp` and `/var/snap` tmpfs mounts and their read-only remounts, the `--ro-bind-data` file masks, `--unshare-ipc` and `--new-session`, refusing a FILE secret without its mask fd; `main()` in-process with exec stubbed, refusing off Linux x86_64 and wiring an inheritable, empty mask fd; the live prctl probe on Linux (INFO elsewhere); and the probe's header cross-check, where a name an older header lacks is INFO and only a different number FAILs `tests/test_sbx_seccomp.py` — [[0005-approve-the-wrapper-not-the-command]] |
| `sbx_restrict` | `sbx` restricted mode: the new flags' parser and validation, the read spelling and its metadata ancestors, argv0 and cwd, dry-run, and the legacy output **byte-identical** when no new flag is given; the Seatbelt and bwrap profile goldens, where no restricted profile carries a read of `/`, a global metadata read, an unfiltered `process-exec` or a carve-out, and every deny stays after every allow because Seatbelt is last-match-wins; the supervised timeout and its status protocol, the strict rlimits and the clean environment; then a live restricted Seatbelt group — reads, stat and exec denied, `python3` / `bash` / `node` still running, an ACL write denied while a flags write is not, and the literal 100-group depth cap refusing level 101 (L12) — the gate grammar for the new flags, and group X, the security review round 1 rows, all pure or in-process: an SBPL payload in the cwd refused in restricted and legacy mode and by the Seatbelt builder, a `--read` that resolves into a socket directory or to a socket refused, a strict limit that never raises the soft limit, a status record never byte-sliced, the `--write` tilde forms refused, and the `--env` help declaring the argv exposure; round 2 added X10, an ancestor `--read` that cannot bury the socket tmpfs, and round 3 X11-X14: a write scope burying a socket directory refused, a fresh `/dev` mounted after the reads so no read can bury it, a carve-out or shadow target in a socket directory refused, and a write scope under `/run`, `/var/run` or `/var/snap` refused `tests/test_sbx_restrict.py`. The egress work added group N — the `--egress-port` / `--egress-socket` grammar and platform split, the socket's ownership and every-ancestor rules with the user-private-group exception (N14), both builder goldens, the forwarder and its survival of a failed thread start (N13), and one live row per platform (N10 Seatbelt, N11 the bwrap forwarder) — plus S17 (the gate prompts for both flags) and X15 (`--rlimit-nproc +N` counts Linux tasks, not processes). A live row that cannot run here, on the other OS or under a nested sandbox that refuses to apply a profile, is recorded INFO and never omitted, so the count is the same on macOS and Linux — [[0031-sbx-restricted-mode]] |
| `purity_lsp` | that `purity_call` really absorbed the retired clangd/luals servers, driven against live language servers by a child launched with `--clangd --luals`, because both backends are off unless the launch line says so; and group K, the opt-in itself with no language server spawned: the off launch (every disabled refusal names its flag, the legacy and `*_init` names included, an unknown key is refused before the disabled refusal, a non-C non-Lua path is `no LSP backend handles this file type`, `clang_tidy` unchanged, and the status reply, `Available:` list, near-miss pool and tool description free of semantic names), a luals-only launch, `--clangd-path` / `--luals-path` each implying their flag, a both-on description equal to `PURITY_CALL_TOOL`, an in-process run that spawns nothing while off, and the `--list` tags; every launch that switches a backend on points its `--*-path` at a nonexistent binary, so routing is proven by reaching the binary check `tests/test_purity_lsp.py:group_k`. Group J's in-process rows set `_ENABLED_BACKENDS` by hand, since an import starts with everything off `tests/test_purity_lsp.py:group_j` — [[0038-the-lsp-backends-are-opt-in]] |
| `purity_file_ops` | the gitignore-aware file handlers: the `.claude/tmp` exemption **and** its narrowness, now across `find_file` too (off by default, `skip_ignored_files` / its inverse `no_ignore` to turn it on, `.git` never listed); `read_file`'s paging — `limit` as a line count from the resolved start, a resume hint that round-trips from a negative offset, a fractional float refused rather than truncated, and an offset past EOF answered with the past-the-end note instead of an inverted range, the same note `list_dir` and `find_file` now give past their last row; a missing directory — or a missing `search_for_pattern` root, whose file roots stay legal — reaching the caller as an error rather than as an empty reply; and a walk rooted at or inside `.git` refused in `list_dir`, `find_file` and `search_for_pattern`, with `.github` / `x.git` and `read_file .git/HEAD` as the controls; a `search_for_pattern` root **outside** the project root — which the server admitted and then read nothing of — now searched as a file, a directory and one element of a list, with a symlink escaping *that* root still dropped (paired with the control rooted one level up, where the same link is read) and the escape refused under `--strict` by a second, strict server child `tests/test_purity_file_ops.py:group_k`; and search's two globs taken as a string or a list of strings, a non-string, empty or brace element refused by name, and a non-string `find_file` mask or `list_dir` filter refused the same way instead of surfacing as a raw `TypeError` `tests/test_purity_file_ops.py:group_g` — [[0017-a-silent-zero-is-the-defect]]; `regex:false` as a real literal search, `max_results` / `max` as `head_limit` — and in search `count` / `max_matches` / `limit` too — and `paths_include` / `paths_exclude` as the glob filters, each refused beside its canonical spelling `tests/test_purity_file_ops.py:group_d`; and `only_matching` — one row per match, paged by match rows, refused beside `count` / `files_with_matches` or context lines `tests/test_purity_file_ops.py:group_n`; `find_file`'s path-style mask honouring character classes exactly as the bare mask does `tests/test_purity_file_ops.py:group_o`; and a catastrophic caller regex answered with an error inside the call's time budget, the same server answering the next search `tests/test_purity_file_ops.py:group_p`; and `replace_content`'s regex mode bounded the same way, the file's bytes untouched on overrun and backrefs / match-count answers unchanged `tests/test_purity_file_ops.py:group_q`; a metacharacter-free regex matched in-process with no worker spawned and its rows byte-identical to the worker's across every output mode, and a budget overrun named as the whole call's — after how many files, from a fake clock — with backtracking blamed only when the file in flight used half the budget `tests/test_purity_file_ops.py:group_r`; and a worktree, submodule or nested clone below the search root skipped unless the ignore filter is off, the search root itself always walked, and an out-of-root root filtered by its own repository's `.gitignore` measured from that repository's toplevel, with a `no_ignore` control reaching every hidden file `tests/test_purity_file_ops.py:group_s`; and an exclude glob ending in `/**` or `/*` pruning whole directories during the walk, so the walk time that counts against the 5 s budget is never spent below them — proved by a counting `os.walk`, with the `**/` spelling, the list form, a non-subtree glob (`*.md`) that still filters only per file, the search root itself always walked, and the reply byte-identical with the prune forced off `tests/test_purity_file_ops.py:group_t`; `max_depth` on `find_file`, `list_dir` and `search_for_pattern` — depth below the search root, 0 meaning its own entries, each walker cut by the same `dirnames[:]` prune as the ignore and exclude rules, omitted byte-identical to a depth of 99, a negative, boolean, fractional or non-numeric value refused by name, `list_dir` walking when only a depth is given and refusing an explicit `recursive:false` beside a depth of 1 or more, the list-of-roots case measured per root, and the accepted-param tables and the near-miss pointer (`maxdepth` is pointed at `max_depth`, never resolved) checked over the wire `tests/test_purity_file_ops.py:group_u`; and search's `multiline` — the pattern run over the whole file text with MULTILINE and DOTALL, one row per non-empty match at its START line with each newline shown as `\n`, context around the start line, `only_matching` / count / files / paging counting matches, a literal pattern still literal over the whole text, the in-process matcher and the worker child answering identically across every pattern and mode, the default line-by-line answer untouched, and a total-budget overrun still named as the whole call's `tests/test_purity_file_ops.py:group_v` — [[0017-a-silent-zero-is-the-defect]], [[0030-point-at-the-near-miss-never-resolve-it]] |
| `mcp_git_params` | named params → `git` argv, fully offline with `subprocess` stubbed; also that a mutating stash is never adopted by the cancel reclaim `Scripts/mcp-git.py:_run_git_mutating`; and group O, what a refusal points at: a real git subcommand off the whitelist (`rebase`, `commit`, `checkout`, `push`, `cherry-pick`, `reset`) refused with no near-miss pointer while a typo (`stauts`, `shortog`) keeps it, the no-pointer set held disjoint from the whitelist `Scripts/mcp-git.py:UNEXPOSED_GIT_SUBCOMMANDS`; and the flag channel's one hole closed — an empty key (which became a bare `--` and turned `range` into a path), a leading-dash key and a key with a space refused unspawned, with snake, dashed, `=value` and digit-led keys (`3way`) still reaching git as flags as the control `Scripts/mcp-git.py:_check_flag_keys`. The channel itself stays: `unknown-key-still-becomes-a-flag` pins it; and group K's no-match rule, strictly `git grep`: an exit 1 with no stdout and no stderr is a plain `no matches` answer with no exit echo and no error envelope (`grep-exit-1-no-match-is-not-error`), while grep with any stderr or an exit such as 128 stays an error beside it and `merge-base --is-ancestor` exit 1 stays an error (`error-reply-keeps-exit-and-argv`), since exit 1 means a different verdict there — [[0010-a-handler-failure-must-reach-iserror]], [[0030-point-at-the-near-miss-never-resolve-it]] |
| `name_existence` | prompt corpus + server text ↔ live MCP inventory, plus agent grants vs their own prescriptions. R4's tool namespaces are derived from the live inventory per owning server: a prefix `X_` counts only if the server that owns `X_call` itself has `X_` functions, so purity's `search_for_pattern` does not make `search_` a namespace of mcp-search's `search_call` `tests/test_name_existence.py:Checker` |
| `spawn_stdin` | every spawn site under `Scripts/` passes an explicit `stdin=` — AST-based, one case per site |
| `mcp_footprint` | fleet token cost: description tax, result ceilings, boilerplate. A tape measure, not a gate — with two exceptions, the ceiling-deviation and ceiling-declaration rules of [[0013-the-ceiling-is-a-payload-class]], each with its own negative control; and one server-scoped gated group, W (`535ea8e`), which holds `mcp-wiki`'s live `tools/list` description under a declared character ceiling `tests/test_mcp_footprint.py:WIKI_DESC_CEILING` — the suite's one description size gate, a declared proposal rather than a measured optimum — and pins the ADR 0003 trigger sentences `tests/test_mcp_footprint.py:WIKI_TRIGGER_PINS`, the `mount` / `unmount` / `instances` function lines and the untrusted-text escape clause `tests/test_mcp_footprint.py:group_wiki_description` — [[0003-the-trigger-travels-with-the-tool]], [[0039-a-mounted-wiki-is-read-only-and-untrusted]] |
| `wiki_recall` | the wiki search relevance gate on a synthetic corpus — silence, calibration, type signal, aliases; also `verify`'s anchor matcher, including a dotted Python `Class.member` anchor resolved as a class member rather than a bare name, and a weak pass when the file does not parse (R-0094) `tests/test_wiki_recall.py`; and groups U-AA, the mounted wiki instances, written red first on a workspace of their own so a mount never moves group D's calibration window `tests/test_wiki_recall.py:run_mount_groups`: U the registry, naming, resolver and static gates, V mount validation, the contained walk, its bounds and echo hygiene, W the `wiki` param per function, `root` folding and anonymous instances, X the one-line refusals and the execution boundary, Y the search merge and the nonce frame, Z the owner's mounts-file loader and concurrency, and AA the security fix round, each case naming the finding it closes `tests/test_wiki_recall.py:uz_group_aa` — [[wiki-engine]], [[0039-a-mounted-wiki-is-read-only-and-untrusted]] |
| `wiki_index` | the server's INDEX renderer and orphan rule, the page-type vocabulary and helpers the server vendors from `_wikilib.py` compared side by side with it, and the `freshness.py` / `reindex.py` wrappers over the server: the six page-type constants equal between the copies and homed once on the skill side, a `roadmap-item` page counted in one line and never listed, the orphan exemption for archive pages but not for an unlinked `roadmap` page, both roadmap types freshness-untracked only while they carry no `sources:`, the `freshness.py` exit code equal to the server's `gating:` number (a dead body anchor gates, git lag never does), `reindex.py` failing on a duplicate slug through the server's answer, `reindex.py:render_index` kept only as a delegate, and exit 2 with no server, each oracle with a negative control that proves it can fire — [[0022-a-someday-maybe-is-a-roadmap-item]], [[0019-only-gate-on-what-you-can-prove]] |
| `wiki_addendum` | `addendum.py`, the one legal write to an accepted ADR, driven as a child against a `mkdtemp` wiki root: the appended bytes exact and every old byte kept, the file mode kept and the inode fresh (temp file + `os.replace`); only an `active` `type: adr` page under the git top-level's `docs/` is written — a draft, another type, a missing page, and a path or symlink out of the root are refused; the staged item is exactly `title` + `body`, and a body line that is a level 1-2 heading (ATX or setext) is refused while `###` passes; the same heading is never appended twice; every refusal is exit 2, one stderr line, the page byte-identical `ClaudeCode/skills/wiki/scripts/addendum.py` |
| `jira_cli` | the Jira CLI fully offline with the transport injected: auth mode, context-path URL join, lazy deployment probe, **every** pager — the Cloud token model and the DC offset model behind one iterator, the agile `isLast`/`startAt` envelope that serves boards, sprints and create metadata, and `list_projects`, which is that same envelope hand-rolled a second time and was never counted with its siblings, walked past page one with the caller's query re-sent every time and **bounded**, because a server that ignores `startAt` defeats all three stop conditions at once and the unbounded walk was measured at 5.58 GB before it was killed — `JIRA_READ_ONLY`, `--dry-run`, the error mappings and the byte-pinned multipart body |
| `bitbucket_cli` | the Bitbucket Server/DC CLI fully offline with the transport injected: the context-path URL join, the refusals at the door — an `http://` scheme that would hand the bearer PAT to the network in cleartext, and a userinfo base URL whose refusal is asserted **not** to reproduce the secret — the same-origin redirect handler gated component by component, `BITBUCKET_READ_ONLY` at **both** layers with `WRITE_COMMANDS` compared against the set *measured* by driving every handler through a verb-recording transport rather than against a second typed list, the merge refusals each measured as **zero requests** rather than asserted as statement order, `pr-builds`' exit code pinned in Markdown **and** `--json` in one case, and byte parity with `jira.py`'s `_profile_path` — a copy that is deliberate and is gated on identity so the eventual unification stays mechanical, which is exactly what it bought: the copy was taken carrying a `$HOME` boundary that bound on neither side, and the identity gate is what forced the repair through **both** files in one change rather than one, with the boundary itself then *driven* through a real symlinked `$HOME` because identical text is not the same claim as identical behaviour; and `pr-comment-edit` (`173b8d6`) — the comment read first for its version and author, a foreign author refused by name and an unknown current user (no username header, or `anonymous`) refused, each with no `PUT`, the read version passed through, the command in the measured write set, `--dry-run` sending no `PUT` and `-` reading the text from stdin `tests/test_bitbucket_cli.py:group_f_comment_edit` `ClaudeCode/skills/bitbucket/scripts/bitbucket.py:cmd_pr_comment_edit`, stub-tested only and never run against a live server |
| `jenkins_job_cli` | the Jenkins job CLI `ClaudeCode/skills/jenkins-job/scripts/jenkins_job.py` fully offline against a fake Jenkins on `127.0.0.1`, reachable only through the test-only `JENKINS_JOB_ALLOW_INSECURE_LOOPBACK` override, with every refusal judged on the fake's request log rather than on the shape of the source `tests/test_jenkins_job_cli.py`: A the door — a non-loopback `http://` endpoint refused even with the override, loopback refused without it, a userinfo endpoint refused without echoing the password, the missing variable named, `..` / `.` / empty path segments and bad new job names refused with zero requests, no `--raw` flag, the two webhook-token flags exclusive, and a real child's refusal one stderr line with no traceback `tests/test_jenkins_job_cli.py:group_a`; B reads — `whoami`'s identity and its `newJob` 200 / 403 verdict, a bad token one line and exit 1, `get-config` with every secret masked and no crumb fetched, a 404 one line `tests/test_jenkins_job_cli.py:group_b`; C dry runs of `clone`, `set-config` and `scan` sending no write, a remote's password never echoed in the summary `tests/test_jenkins_job_cli.py:group_c`; D `--apply` — `createItem` with `mode=copy` then the config POST, each write carrying the crumb and the session cookie, the patch applied and the untouched parts kept, a new webhook token stored in the config and printed once with the invoke URL, never on stderr and in no file, the PR-refs template landing inside the Git source's `<traits>`, tokens differing between runs, an explicit token honoured and refused when it equals the source's, a disabled crumb issuer tolerated, `set-config` posting the file's bytes and refusing a malformed, DOCTYPE or oversize file unsent, `scan` posting `build?delay=0` and its failure one line `tests/test_jenkins_job_cli.py:group_d`; E failures — a duplicate name and a source with no webhook trigger or no Git source refused before anything is created, a half-created job reported by name with nothing deleted, a failed config POST that never prints the token, a `createItem` 403, a cross-origin redirect not followed with the other host never reached, the response size cap, hostile server text sanitised to one line, a missing source `tests/test_jenkins_job_cli.py:group_e`; F hygiene, and `SKILL.md` naming every subcommand and variable and the PR-refs template with its not-yet-observed status `tests/test_jenkins_job_cli.py:group_f` — [[skills]] |
| `documents` | the documents skill's scripts `ClaudeCode/skills/documents/scripts` (the PDF replica workflow on the Typst flow) fully offline and without the private liteparser project: plain `unittest` case classes in `tests/documents_cases_typst.py`, `tests/documents_cases_compare.py` and `tests/documents_cases_measure.py`, with synthetic-dump builders in `tests/documents_helpers.py`, loaded by this module alone (no name starts with `test_`) and recorded one harness case per test method `tests/test_documents.py`: A `replica.py` against a stub liteparser package written under a `mkdtemp` (the font map, the package lookup, the CLI exit codes, the subset error mapped to one `line:col` line, same-stem outputs, the text check), B `compare.py`'s structure checks and exit codes, C `measure.py`'s page analysis, the rotation refusal and the dependency lookup, which exits 2 with one stderr line naming the missing module and never falls back, D hygiene. The one integration test (emit, build and compare a real page) needs `$LITEPDF_DIR` and the Liberation Serif TTFs and is recorded INFO without them, so the count is the same on every host — [[skills]] |
| `checkpoint` | `checkpoint.py` as a **writer**: `Start`/`End` land on the block and nothing else, the numbers describe the file *after* the region was inserted, `prepend` lands the block and the table it describes in one `os.replace`, a stale or duplicate-id segment is refused on content, and every refusal exits 2 leaving the file alone — [[0009-the-first-reader-is-a-cold-model]]. It also pins the **shape** of a new segment: every session must be followed at once by its own `## ACTIVATION S<NNN>` block, in fresh and `--overwrite` mode too, and the order in which the refusals fire is fixed `ClaudeCode/skills/checkpoint/scripts/checkpoint.py:check_segment_shape`. A `### ACTIVATION` quoted inside a fenced code block does not count as the old in-block form. A group of its own `tests/test_checkpoint.py:group_l` covers the activation block's `A<NNN>` row read back through `session`, `activate`'s de-quoting, `nexts`' order with nothing printed on a refusal, and the read-only fallback to the old subsection. An empty prompt is refused on write and on read alike, and a file that is not UTF-8 is refused through the exit-2 route rather than crashing `ClaudeCode/skills/checkpoint/scripts/checkpoint.py:read_lines` |
| `roadmap` | `roadmap.py` as the single writer of the roadmap and its archive, run only inside a `mkdtemp` sandbox — the live roadmap is unreachable by construction, with the guards proven to bite before the script existed: round trip against a hand-written expected file, both wiki frontmatter parsers reading what it writes, the invariants and the WIP cap, the dependency graph and `ready`, the optimistic lock with its controls, `close`'s archive-first order and the archive-wins repair of a crash between its two writes, a golden export reproduced byte for byte, the section-7 refusals as one stderr line with the files byte-unchanged, and the CLI under an ASCII locale, a reader that closes early and an IO error on stdout; the security rules (stdlib only, one git spawn site with read-only subcommands, no shell, exact write-route callers) are gated on the source by AST — [[0022-a-someday-maybe-is-a-roadmap-item]] |
| `roadmap_board` | `board.py`, the read-only kanban board, run as a child in a `mkdtemp` sandbox `tests/test_roadmap_board.py`: any schema but `roadmap-export/2` refused with one line, the markdown board byte for byte with its ADR 0016 cells decoded back and the reverse `blocks` edges, an HTML page whose embedded data cannot close its script block and which renders without `v-html`, and `--out` held to the `roadmap-board-*.html` name and refused through a symlink; the live roadmap is digested to prove it is never touched — [[0022-a-someday-maybe-is-a-roadmap-item]] |
| `pack_apply` | the pack skill's offline core `tests/test_pack_apply.py`: every repo event kind applied through the real `roadmap.py` in a `mkdtemp` git repo, once and twice byte-identical, with the WIP / state / lane / dropped pre-checks, the end-of-lane rank expansion and the archive's sha winning a close; every hostile event field refused before an argv; the text judge's parity rows with a mutation; the export and task-YAML readers; the digest write site fd-relative and `O_EXCL`; and the AST gates outside and inside the generated region with a planted control group — [[pack]] |
| `pack_cli` | the pack skill's network client against the stub pack hub on loopback `tests/test_pack.py`: the exact `pack-sync/1` body with the server's marker rule, path safety with no subprocess, the request digest's rules with mutations that must go red, the plan-set dedupe and cap, the 404 / 429 retries and `Retry-After` through a recorded sleep seam, redirect, oversize answer, config and token-file refusals, member precedence (`MESSAGEBOX_NAME` before `CLAUDE_LOOP_ENTITY`) and project precedence (`MESSAGEBOX_PROJECT` after `--project` for the identity commands, sync and apply refusing one that differs from the repository's), the token in no output; the pull / claim / assign / plan-ready / impl-ready / ack bodies and exits, the fresh-nonce pack-data fence with planted markers neutralised in every form, and apply's validate, apply, ack with one `--commit` per close, an add applied twice leaving one item whether its origin is live or archived; and the `propose` member / squad / task bodies with their local refusals before any request and their exits `ClaudeCode/skills/pack/scripts/pack.py:cmd_propose`, against the stub's `/pack/propose` route — [[pack]] |
| `generated_region` | every live generated region still matches its canonical source, and the source named on a region's `BEGIN` line is the one its names resolve against; a whole source (the Chrome client, its two decoders, the two search domains and the messagebox spool contract `Scripts/_mcp_spool.py`, as `tests/test_generated_region.py:WHOLE_SOURCES` lists them) taken by every host whole, in source order, on one marker — the spool contract by `Scripts/mcp-messagebox.py`, `Scripts/messagebox-hook.py` and, since `24bc918`, `ClaudeCode/skills/pack/scripts/pack.py`, the first declared host outside `Scripts/` `tests/test_generated_region.py:DECLARED_HOSTS`, whose census spelling is its resolved repo-relative path rather than `Scripts/<basename>` — and every top-level statement of it a shape the generator can take — plus a behavioural group so a shared helper is unit-tested once rather than only drift-checked, among them a symlink at the `--log-file` path refused with its target untouched (`log-file-symlink-refused`) and the ready file written through a unique temp that leaves a planted `<path>.tmp` alone and no temp behind on a failed replace (`httpfront-ready-file-unique-tmp`) — [[generated-regions]]; group H, strict JSON: every bare json parse in a server declared in `tests/test_generated_region.py:STRICT_JSON_EXCEPTIONS`, and each site in `tests/test_generated_region.py:STRICT_SITES` — the peer sites R-0092 made strict and, since `535ea8e`, mcp-wiki's owner `--mounts-file` loader, a declared exception that runs the same three strict hooks — driven in-process with a finite, a `NaN` and an over-long-integer body `tests/test_generated_region.py:group_strict_sites`; plus group I, the HTTP front's pins: every stdlib member mcp-proxy's, llm-router's and gpu-router's front classes override is generated from `Scripts/_mcp_httpfront.py` or declared with its reason in `tests/test_generated_region.py:HTTPFRONT_ADAPTATIONS`, and each hand `process_request_thread` releases its slot in a `finally` — [[0029-the-http-front-is-a-domain]]; plus the near-miss block: `_did_you_mean` unit-tested in group E (near miss, far miss, alias, several keys, table order) and required in group A to be generated into, and called outside its region by, every server `tests/test_generated_region.py:group_dispatch_blocks`; and the second dispatch block, `_unknown_params_refusal`, unit-tested in group E (the sentence with keys and accepted names sorted, several keys each answered, `(none)` for a function taking nothing, silence when every key is known, an alias matched and its canonical name suggested) and required in group A to be called outside its region by every host that carries it `tests/test_generated_region.py:group_unknown_params_block`; and the third, `_missing_function_refusal`, unit-tested (a function-less call carrying params or a stray key refused, the nested-`function` sentence, the empty call and each host's neutral status keys left to the banner) and required to be called by every dispatcher `tests/test_generated_region.py:group_missing_function_block` — [[0030-point-at-the-near-miss-never-resolve-it]] |
| `mcp_chrome` | the stdlib HTTP client in `Scripts/_mcp_chrome.py` against oracles that are not the module: crypto known-answer vectors pasted from the RFCs and Wycheproof (X25519, P-256 and P-384 ECDH among them), ML-KEM cross-checked both ways with OpenSSL where it is new enough; a HelloRetryRequest that selects P-256 or P-384 completed per suite, the second ClientHello judged against the committed `hrr-p384/` capture, every refused HelloRetryRequest, and a P-256-only and a P-384-only TLS server `tests/test_mcp_chrome.py:group_hrr`; the ClientHello, HPACK blocks, h2 first flight and HTTP/1.1 head judged by `Scripts/chrome_capture.py`'s independent parser against the committed Chrome 154 captures; real TLS stacks and scripted TLS 1.3, h2 and HTTP/1.1 peers written in the suite; every `CH_*` ceiling read off the module and probed at its bound; the per-hop SSRF policy one row per bypass form; the TLS 1.2 fallback and the default verified transport against a loopback server whose only trust anchor is the committed test CA, and the label a redirect chain across transports earns; then each search CLI's generated copy over loopback — the captured requests, `create_session()`'s policy on its one Chrome transport, a DDG block switching the run to Bing and a Bing or grep.app block ending the query with no second attempt, rotation and a session dropped after a failure, the F32 cap — and both CLIs' `main()` exiting 1 on a block with one blocked line; `mcp-search.py`'s copy is driven by `mcp_search` instead; mcp-webfetch's `handle_fetch` over loopback, including the POST and session rows of [[0037-a-session-is-an-explicit-host-set]] (the body cap, the session lifecycle and idle clock, cookie continuity and visible Set-Cookie, the host set, the 307 body rule pinned to the client's redirect log line, concurrency, no secret in logs or errors, a `cookies` name already in the session's jar refused before any request, and the absolute lifetime cap `Scripts/mcp-webfetch.py:SESSION_MAX_LIFETIME` that ends a session however often its idle clock is refreshed). A host without the needed `openssl` records INFO, never a missing row `tests/test_mcp_chrome.py` |
| `mcp_decoders` | the `ctypes` brotli and zstd decoders: the per-platform load order under a stubbed platform (Linux never calls `find_library`; darwin hands `dlopen` only absolute paths, so a library planted in the working directory is never loaded), the committed fixtures byte-exact, decode bombs, corrupt input and an over-window zstd frame refused, a legacy or unknown zstd frame magic refused at the start and mid-stream, a missing library as one line, lying stub libraries refused, and two threads racing the first load. Rows that need the real library are INFO on a host without it `tests/test_mcp_decoders.py` |
| `chrome_capture` | the capture harness checked as an oracle in its own right, against a ClientHello walker and JA4 written from the RFC and the FoxIO definition rather than from the module: one fixed fixture, the RFC 7541 HPACK vectors, `serve` on loopback for h2, h1 over TLS, plaintext h1 and a scripted HelloRetryRequest, owner-only records and control bytes escaped in the summary, `diff` and `export` with their refusals — a foreign cookie name or value, a credential header, an unscripted request body — an `export` that a planted `.tmp` symlink cannot redirect and whose fixture lands `0600`, and every non-loopback bind refused `tests/test_chrome_capture.py` |
| `mcp_websocket` | the stdlib WebSocket client in `Scripts/_mcp_websocket.py` against an oracle written from RFC 6455 rather than from the module — the upgrade request with no `Origin`, the response checked by **exact** status line, `Upgrade`, `Connection` token and accept key (the RFC's own worked example pinned), every frame length form, the mask against a per-byte oracle, every refusal a frame header earns, fragments assembled around a ping, ping answered with its own payload, close echoed, the size caps and strict UTF-8, the asyncio and the blocking-socket wrapper — then the one host's generated copy, `mcp-gdc`'s `CdpSession`, driven against a loopback CDP peer; that host group was run red against the hand-written client first. The search script's `CDPSearcher` host group left with the `cdp` backend in `8dde3a6`, so the blocking-socket wrapper is exercised from the canonical source only — [[0023-the-websocket-client-is-a-sixth-domain]] |
| `mcp_oauth` | the stdlib OAuth 2.0 core in `Scripts/_mcp_oauth.py` against an oracle written from the RFCs rather than from the module, and written red before the module existed: PKCE and state with RFC 7636's own published vector pinned `tests/test_mcp_oauth.py:group_a`, the authorize URL `tests/test_mcp_oauth.py:group_b`, the exchange, refresh and device request builders `tests/test_mcp_oauth.py:group_c`, the token response with every refusal, the relogin codes and the allow-listed error codes `tests/test_mcp_oauth.py:group_d`, the JWT and ID-token checks `tests/test_mcp_oauth.py:group_e`, the callback parse `tests/test_mcp_oauth.py:group_f`, the device flow `tests/test_mcp_oauth.py:group_g`, the callback listener over real 127.0.0.1 sockets with a fake clock and every read and join bounded `tests/test_mcp_oauth.py:group_h`, and an AST contract over the source — no clock, HTTP, asyncio or environ, tab-safe blocks `tests/test_mcp_oauth.py:group_i`. Every provider row is a test row against `*.tf.invalid` names; the real rows live in the two hosts, `Scripts/llm-router.py` and `Scripts/mcp-gd.py`, whose generated copies `generated_region` drift-checks; the optional `client_secret` of the code and refresh builders is pinned in group C — appended last when given, refused by name when not a clean string, and with none the body byte-identical to a golden capture `tests/test_mcp_oauth.py:group_c` — [[generated-regions]], [[llm-router]], [[mcp-gd]] |
| `read_loop` | every server's read loop carries the shape [[0008-a-serialized-read-loop-looks-like-a-dead-server]] decided: a single-thread reader executor no handler can take, and one task per message — with the pool/coroutine split declared per server rather than inferred |
| `cancel` | every server honours `notifications/cancelled` on its read loop, by AST `tests/test_cancel.py`: an id-to-task registry filled after dispatch and emptied by a done-callback, the hook on the loop thread before the task factory, a `requestId` that is a str or a non-bool int, `initialize` never registered, nothing written in reply, and a dispatch target that lets the `CancelledError` through. What a cancel **reclaims** is declared per server as one class `tests/test_cancel.py:CLASSES`: `task` (the coroutine stops at its next await), `kill` (the request's child process group is signalled, with a declared exemption list `tests/test_cancel.py:KILL_EXEMPT` held to its word — an exempt spawn that adopts its child, or an entry naming no spawning function, fails), `lsp-cancel` (the generated `_request` drops its pending entry and sends `$/cancelRequest`), `pg-cancel` (a `CancelRequest` on a second socket stops the statement, checked by AST `tests/test_cancel.py:analyse_pg` and end to end against a loopback fake PostgreSQL `tests/test_cancel.py:group_behaviour`), and `reply-only` (the reply is suppressed and the work runs on). Every class but `reply-only` is measured before a row may claim it. Planted defects prove each problem code can fire, the suite was written red, and `Scripts/MCP_SKELETON.md`'s sample is lifted by script and analysed like a server. `_request`'s cancel arm is exercised behaviourally in `generated_region` `tests/test_generated_region.py:group_blocks` — [[0008-a-serialized-read-loop-looks-like-a-dead-server]] |
| `wire_log` | wire logging is structure only at both sites — protocol metadata and argument *keys*, never a payload body or value (F12/CWE-532) — with the shape each site may log declared per server, and `Scripts/MCP_SKELETON.md`'s own sample lifted by script and run through the same analyser — [[0011-a-truncated-payload-carries-the-first-cookie]] |
| `handler_crash` | every tool-handler catch-all leaves a traceback at a level the default WARNING configuration emits, at **both** site layers — the `McpServer` wrap, which every server has, and the module-level dispatcher, in the servers that carry one — each declared per server, plus one security clause: the format string must be a literal, so a payload cannot be interpolated into the one log that IS written |
| `table_cells` | every table renderer either escapes its own delimiter and documents the scheme where the model reads it, or is whitespace-delimited and has none to escape — one declared row per renderer carrying the class and the reason, the real escapers imported and round-tripped rather than restated, and reversibility as a **separate** clause because an encoder that does not escape its own escape character still passes a column count — [[0016-a-cell-may-not-forge-a-boundary]] |
| `protocol_version` | every server declares the handshake protocol version **once**, as the first member of `class McpServer`, and the `initialize` reply *reads* that member instead of restating the literal — the shape the live smoke handshake structurally cannot see, since a server inlining the **right** string is indistinguishable on the wire from one reading the constant, with the fleet's agreement asserted *between* the files so the suite never holds a copy of the number it polices |
| `forge_dispatch` | `forge_call`'s own dispatcher, in-process: `status` answers exactly what the empty call answers on **every one** of its paths — missing config, parse error, validation errors, the ordinary reply — each with a control proving the fixture took that path, and the alias is named wherever the function list is — asserted as a parsed list item or exact spelling, because every one of those texts already said "status" before the alias existed; then groups D-F, no silent green, each proved by marker files the fixture commands write in a `mkdtemp` workspace: D, a build or clean target's `env_schema` — defaults into the command and the child's environment, `required` with no value refusing the target, the undeclared-call-env warning — honoured exactly as a test target's, and a `requires:` prerequisite resolved against its own `env_schema` `tests/test_forge_dispatch.py:group_d`; E, an `${env.X}` that no layer defines and the `env_schema` does not declare refusing the target before its first command, the next target fail-fast, while a declared-optional key and an unknown non-`env.` placeholder still expand to empty `tests/test_forge_dispatch.py:group_e` `Scripts/mcp-forge.py:_undefined_env_refs`; F, a `cwd` (`params.cwd` or `settings.cwd`) inside a directory with its own `project-forge.yaml` — a git worktree, below one, or an outside-root forge project — refused before anything runs, prerequisites included, with a plain subdirectory, the root and an outside cwd with no descriptor as the runs that must still happen `tests/test_forge_dispatch.py:group_f` `Scripts/mcp-forge.py:_foreign_forge_config`; G, `params.project_root` moving one call to a git worktree of the served root — exactly one level under its `.claude/worktrees/`, absolute or root-relative, a `.git` regular file — whose own descriptor runs with `cwd` resolved inside it, while a nested, outside, `.git`-directory, `.git`-less, `.git`-symlink, symlinked, non-directory or missing path, a `..` component, a NUL byte, a non-string, a worktree descriptor that is a symlink or resolves outside it, and an absolute `--config` are each refused on every function, `status` included, with nothing run, and an echoed path with a newline or a backtick cannot break the one-line refusal or the status code span `tests/test_forge_dispatch.py:group_g` `Scripts/mcp-forge.py:_select_project_root` `Scripts/mcp-forge.py:_md_code` ([[0040-a-worktree-is-a-per-call-root]]); H, under a subdirectory `--config` (`ci/forge.yaml`) the foreign-cwd walk probing the full relative path, so a `cwd` into a worktree, back into the served root or into a sibling worktree is refused `tests/test_forge_dispatch.py:group_h` |
| `param_contract` | the hand `ACCEPTED_PARAMS` tables of the hosts that learned to refuse an unknown key (forge, jenkins, tshark, context7, lldb, gdc, the three legacy LSP servers and webfetch — one of the six original refusers, its `ACCEPTED_FETCH_PARAMS` / `ACCEPTED_SESSION_PARAMS` rebuilt into one table per function with `get` / `wget` / `curl` mapped to `fetch` `tests/test_param_contract.py:webfetch_table` `tests/test_param_contract.py:webfetch_rows`, and `bs4` / `markdownify` stubbed for the load `tests/test_param_contract.py:load_host`), each imported in-process and read by AST, where nothing trusts the table and every rule compares it with something else: every callable spelling, aliases included, has a row and every row names a real function; every key a handler reads, followed through every helper and method the params dict is handed to, is accepted, because a miss is a **false refusal** of a call that works today; nothing accepted goes unread, because accept-and-ignore is the silent drop wearing a table; every parameter the host's skill and its own tool description name is accepted for that function; every alias lands on an accepted key `tests/test_param_contract.py:check_host`; forge's `every` set is `max_answer_chars` and `project_root`, the latter read by `handle_forge_call` for every function before the config path is computed (`02759ff`) `tests/test_param_contract.py:HOSTS`. A doc word that is not a parameter is declared with its reason and goes stale when the docs stop naming it: forge's `filter` sub-keys `grep` / `grep_context` / `invert_grep`, jenkins' `buildWithParameters` endpoint, and lua-lsp's `relative_path` on two functions whose skill documents `purity_call`, refused because the handler never read a path `tests/test_param_contract.py:HOSTS`. Jenkins' injected project-scope `job_path` is proven never to be what is judged `tests/test_param_contract.py:group_judged_keys`, every jenkins function on an unconfigured install answers the configuration error rather than a crash (`3b91159`) `tests/test_param_contract.py:group_unconfigured`, jenkins' `_err` never lets an `error=` extra overwrite the message it was given `tests/test_param_contract.py:group_err_marker`, and each rule is proven to fire on a planted defect in a synthetic host `tests/test_param_contract.py:group_controls`. The live half — the refusal on the wire and a documented call not refused — is `smoke`'s. Declared weak spot: the docs rule reads no parameter from webfetch's tool description, whose prose is not in a shape the doc reader parses, so webfetch's docs row is green and proves nothing — [[0030-point-at-the-near-miss-never-resolve-it]] |
| `py_deps` | the fleet is pure Python 3.9 + stdlib: every import under `Scripts/`, `ClaudeCode/` and `tests/` whose top-level name is neither embedded 3.9 stdlib nor a repo module must be allowlisted and preceded by a literal `find_spec` guard, never `except ImportError`; no stdlib module removed since 3.9; every file parses with `feature_version=(3, 9)` — **syntax only**; `mcp-webfetch.py` a per-name declared exception, with every requirement in its PEP 723 block bounded `>=` / `<` and every `BeautifulSoup()` call naming a declared `lxml` builder `tests/test_py_deps.py:group_webfetch_deps`; every `ctypes`-loaded system library, a literal `CDLL` / `find_library` name or a `*SONAMES*` / `*FILES*` tuple element, registered with its reason `tests/test_py_deps.py:SYSTEM_LIBS`, a declared stem no file names failing as a stale licence; **no 3.10+ stdlib API** in the Chrome client, its two decoders, the capture tool, `mcp-proxy.py`, `llm-router.py`, the OAuth core `_mcp_oauth.py`, the HTTP front `_mcp_httpfront.py`, `mcp-sandbox.py`, `mcp-skill.py`, `mcp-gd.py`, `fetch.py` and `gpu-router.py` `tests/test_py_deps.py:NEW_39_SCOPE`, checked against a *list* of known APIs (`int.bit_count`, `zip(strict=)`, the 3.11 optional `to_bytes` / `from_bytes` arguments, `bisect` `key=`, `itertools.pairwise`, `X | Y` annotations, ...) with planted controls — 3.10+ API use outside the files that tuple names, and any API the list does not name, stay a declared blind spot; and the stdlib Bing parser pinned to lxml's recorded fields on `tests/files/html/` — [[0024-pure-python-39-and-the-stdlib]] |
| `search_parsers` | the DDG lite and grep.app result parsers as single `html.parser` passes (R-0057, F32), imported in-process: `parse_lite_results` and `extract_code_from_snippet` / `parse_grep_results` must return exactly the fields the regex parsers they replaced produced — recorded from those parsers before they were deleted and pinned as literals: the `uddg` redirect unwrapped, a direct href kept as written (`&amp;` and all), the default snippet, a row's link winning over a snippet cell in the same row, an unterminated row dropped, a grep.app line whose `<pre>` sits in a later row `tests/test_search_parsers.py:group_a` `tests/test_search_parsers.py:group_b`; since `8dde3a6` also the `href` attribute read rather than the first `href=` substring, an over-long line number refused and every level of the grep.app JSON type-checked; then hostile bodies shaped from the old patterns' worst case and from the Bing tree builder's end-tag scan, each sized just under the module's own `SEARCH_MAX_BYTES` `tests/test_search_parsers.py:UNDER_CAP` and parsed in a child process that must finish within a wall-time bound `tests/test_search_parsers.py:BOUND_S` — run red first: the regex parsers ran past the child timeout on all four `tests/test_search_parsers.py:group_c`. No fixture is committed; the lite page's row structure is written in the suite. Declared divergence: on CPython 3.14 an unclosed `<title>` swallows the rest of the page, so such a page parses to no results where the regex still found some — [[0026-speak-chrome-from-the-stdlib-verify-by-default]] |
| `mcp_search` | the search MCP server `Scripts/mcp-search.py` loaded in-process with stub sessions and no network, every call through the real envelope: the dispatcher, its status text and its exact one-line unknown-function answer, params, aliases and the collision refusal; the CLIs' markdown; a Bing or grep.app block making the call `isError` with the other queries' results kept, the DDG-to-Bing switch, no results as a success; two threads never inside one endpoint's session at once, a transport error dropping the session behind the fixed `transport error` notice, the busy endpoint and the call deadline each keeping the gathered results; every cap — filters and refused Unicode included — answered before any lock; the ceiling, a cut that closes its fence, block and stop notices outside the cap; a snippet fence the snippet cannot close; notes and wire values logged as structure only; the kwargs of the first, rotated and post-error sessions; the render sanitizer — one-line fields, http(s)-only IDNA URLs, every invisible Unicode class dropped — with `sanitizer-copies-agree` holding the web and code copies to one corpus `tests/test_mcp_search.py:group_f`; `-32602` for non-object params, the grep.app schema check, pacing before the warm-up, and the `run()` catch-all answering `-32603` live (`run-catch-all-live-32603`) `tests/test_mcp_search.py:group_g` — [[scripts]] |
| `webfetch_roots` | `mcp-webfetch`'s two roots (R-0054), in-process with the network stubbed: `--cache-root` names the cache directory itself, defaulting to `$XDG_CACHE_HOME/web-fetch` (absolute values only) else `~/.cache/web-fetch` and never the project root, while `save_to` stays contained by the project root — a `save_to` into the cache dir, absolute or `../`, refused before any fetch — and the dispatcher, the status reply, the tool description and both CLI entry points (`~` expanded) carry it; `HOME` and `XDG_CACHE_HOME` are pinned into the sandbox and the real default directory is asserted untouched `tests/test_webfetch_roots.py` |
| `mcp_proxy` | the aggregating proxy `Scripts/mcp-proxy.py` driven live over stdio and Streamable HTTP against stub children `tests/files/mcp_proxy/tf_stub_child.py`, every case under a hard deadline with proxy and stubs killed in a `finally`: config refusals and child argv/env built in-process, eager start with the merged tool listing and a duplicate tool or a child crashing on init, concurrent calls with the upstream id remapped to the child's own, `notifications/cancelled` forwarded with the child's own request id `tests/test_mcp_proxy.py:group_d`, `progressToken` mapped both ways, a child killed mid-call answered with `isError` and restarted under a new pid inside its restart budget or disabled past it, a 5 MiB result relayed above the default stream limit with the frame limit and stdout pollution handled, `call_timeout` cancelling the child call, orphan-free shutdown on stdin EOF and SIGTERM including the always-on child-group sweep that reaches a grandchild `tests/test_mcp_proxy.py:group_i`, the HTTP front by a stdlib client replaying the SDK's headers — refused starts (no token source or both, a 0644 token file, a token shorter than `Scripts/mcp-proxy.py:_TOKEN_MIN_LEN` characters or holding a space, a token of fewer than `Scripts/mcp-proxy.py:_TOKEN_MIN_DISTINCT` distinct characters from either source (J49, R-0090), a non-loopback, IPv6 or host-name bind), every pre-body refusal (401, a foreign `Origin` or `Host` 403, 405, a batch 400, 413, chunked 411, 415), sessions and the `MCP-Protocol-Version` header, every `tools/call` as SSE with progress then response and every other request as JSON, a disconnect that does not cancel while `notifications/cancelled`, DELETE and idle eviction do, the session and in-flight caps `tests/test_mcp_proxy.py:group_j`, then a constant-time bearer compare, structure-only handler logs with no token or full session id, the pre-auth header timeout freeing its slot, the bounded progress sink, SSE headers at once then a keepalive, and a SIGTERM with a call streaming and an idle keep-alive connection `tests/test_mcp_proxy.py:group_j_hardening`, then the total header deadline — the shorter `Scripts/mcp-proxy.py:_HTTP_PREAUTH_TIMEOUT_S` until a request has authenticated, the header bound for a later request on an authenticated keep-alive (J48, R-0089) — deep nesting answered -32700 on both fronts, a repeated session, version or `Content-Type` header and a prefix media type refused, malformed header lines refused, an id-less `initialize` refused, a request id that is not a string or integer refused -32600 with id null on both fronts (an `initialize` so refused opens no session, a deep list id is still answered), and no session left by an `initialize` refused at the in-flight cap `tests/test_mcp_proxy.py:group_j_strict` — and static AST rules over the source — spawn shape, structure-only child-side logging, the 3.9 API floor, and the front's injected policy (`front_log`, the reader cap, the token floor) with its own plant — plus sandbox hygiene `tests/test_mcp_proxy.py`; and group M, the opt-in per-child relist (`"relist": true`): bool-only, off by default and then byte-identical, a changed tool-name set disabling the child, concurrent relists coalesced behind an attempt-stamped minimum interval, the stale list served on a failure and during a restart, over the HTTP front too, and cancelled on stop — run before the hygiene group `tests/test_mcp_proxy.py`; and J50, `--require-token-file` refusing a set `MCP_PROXY_TOKEN` even beside `--token-file`, a missing `--token-file` and a missing `--http` `tests/test_mcp_proxy.py:j50_require_token_file`; and J51-J54, the lingering close after an authenticated 413, 415 or 405: an oversize body written whole before the client reads still gets its status, an `Expect: 100-continue` refusal is answered at once, an unauthenticated 401 never lingers, and the byte cap, the deadline and EOF each end the drain with a FIN, in-process with `Scripts/mcp-proxy.py:_HTTP_LINGER_BYTES` and `Scripts/mcp-proxy.py:_HTTP_LINGER_S` shrunk `tests/test_mcp_proxy.py:j51_linger`; and A14 and B8, `MCP_PROXY_FRAME_LIMIT` set in every child's environment to its frame limit (in the built environment, a config `env` naming it refused, and seen by a live child, the default when `frame_limit` is unset) `Scripts/mcp-proxy.py:build_child_env` — [[mcp-proxy]], [[0027-the-proxy-relays-it-never-composes]] |
| `mcp_sandbox` | the sandboxed script runner `Scripts/mcp-sandbox.py` behind its one `sandbox_call` tool, in ten groups `tests/test_mcp_sandbox.py`: A the one JSON config file (unknown keys, every numeric range at its edges, the file's mode and symlink rules, the worst-case response bound at exactly 16 MiB); B the stdlib Mach-O reader on synthetic thin and fat images plus the live `python3` dylib closure; C `run_script` validation, every `invalid_params` naming the member and never the value; D the `sbx` argv golden; E the spec's acceptance escape suite run live through `sbx` restricted mode (E1-E18) plus the risk rows (E19-E34), each case contained and beside a positive control; F the MCP surface — did-you-mean, unknown params, non-object params `-32602`, layer D `internal` with `log.exception` in-process (F7) and as a framed `tools/call` through `McpServer.run()` that keeps serving (F9), the unflagged status reply; G startup plans and refresh; H the workdir lifecycle — `O_EXCL`/`O_NOFOLLOW` materialisation, `out/` collection skipping links and FIFOs, the startup sweep, the quarantine, and the flatten remover against `chmod 000`, `uchg`, deny ACEs and rename-chained deep trees, H11 a tree of over 10 000 levels and H19 a ~2079-level tree removed inside the 10 s cleanup deadline under a soft `NOFILE` of 256; I live runs in `python3`, `bash` and `node`; N the egress proxy in-process against a stub resolver and connector `tests/test_mcp_sandbox.py:_run_n`. Security review round 1 added A11 (the worst-case reply serialized through the real tool-result path stays inside 16 MiB), B21-B23 (the closure's rpath stack, keg-walk directories, depth and entries capped, the plan deadline and cancel honoured) and H20-H24 (the `out/` and remover listings bounded, the macOS fallbacks fd-relative only, the survivor sweep before removal, an over-long `out/` path skipped; H22 and H23 INFO off macOS). Live rows are INFO off macOS and under a nested Seatbelt, counted either way. One row is INFO **by declaration**, not by environment: E28 records that a script can read another process's argv and environment through `KERN_PROCARGS2` — a declared limit of restricted mode, so it is printed, never gated. `network.internal` (2026-10-30, [[0033-egress-through-an-allowlisting-proxy]] addendum) moved `mcp_sandbox` 192 to 194: A20 (the entry grammar and the `allow`-optional rule) and N23 (a listed `IP:port` is admitted without a lookup, every other literal, port and private-resolving name is 403), written after the code. The per-file `out/` encoding choice ([[0032-a-runner-behind-a-proxy]] addendum) added A21, H27 and H28: each out file sent as UTF-8 or base64 by its serialised cost, and the worst-case reply bound charging an out byte at that cost `Scripts/mcp-sandbox.py:collect_out`. The egress work added A13-A19 (the `network` key, NAT64 prefixes, `extra_reads` over the work root), D6-D7 (the egress argv), H25-H26 (the `egress/` sweep), group N and I13-I17 (live: an allowed HTTPS fetch through the proxy, a host off the list, direct sockets and DNS denied, no `network` unchanged; I13 INFO when the host itself cannot reach the test host). Group M `tests/test_mcp_sandbox.py:_run_m` pins the per-skill `out/` cap override (R-0069): `skill_out_overrides` with its 20 MiB / 128 ceilings and its wildcard, tier, duplicate and unknown-key refusals, the 64 MiB override reply bound at its edge, `run_script`'s `skill` member refused when malformed, 65 files / about 18 MiB untruncated for the allowlisted skill only, in-process and live (M1-M13); both reply bounds capped by mcp-proxy's `MCP_PROXY_FRAME_LIMIT`, absent unchanged, malformed or out of range refusing start (M14-M18), at its exact edge (M19-M20), and mcp-proxy's `_MAX_FRAME`, the runner's `_OVERRIDE_RESPONSE_BOUND` and mcp-skill's `_RUNNER_OVERRIDE_RESPONSE_BOUND` pinned to one value (M21) `Scripts/mcp-sandbox.py:_cfg_skill_out`. R-0098 added D8-D10: sbx's `--read` / `--exec` caps mirrored by `Scripts/mcp-sandbox.py:_SBX_READ_CAP` and `Scripts/mcp-sandbox.py:_SBX_EXEC_CAP` and pinned to sbx's text, and a plan over either refused by `Scripts/mcp-sandbox.py:plan_interpreter` naming the count and the cap before any spawn; and H29 pins the natural `out/` order under the file cap `Scripts/mcp-sandbox.py:_natural_key` — [[0031-sbx-restricted-mode]], [[0033-egress-through-an-allowlisting-proxy]], [[mcp-sandbox]] |
| `mcp_skill` | the read-only skill loader `Scripts/mcp-skill.py` behind its one `skill_call` tool `tests/test_mcp_skill.py`: startup flags, the exact `skills.json` schema with tier errors and per-entry reasons, the four-line `SKILL.md` frontmatter, the rendered tool description (`[private]` shadowing, UTF-16 units, the over-ceiling refusal while `tools/list` still succeeds), the tier-root rules (a root that does not exist yet, or holds no `skills.json` yet, an empty tier with no error and seen once it appears, while a root through a regular file still refuses start: A6-A9, E4-E5), `load`'s file hygiene (dotdot, absolute, nested, symlink, hardlink, FIFO, over-cap, binary, a directory swapped between operations), the sanitized body returned bare with no frame, no note and no nonce drawn (G1, G3), the sanitizer hand copy's parity with `Scripts/_mcp_websearch.py`, the runner HTTP client (loopback-only URL, the token file re-read per run and never logged, no redirect, the answer cap of the runner's 16 MiB bound plus a 64 KiB framing allowance (I12), SSE keepalive, one retry on 404), `run` end to end through the real sandbox, the security review round 1 rows — an index entry's scripts capped at 64 and unique and checked by `fstat` only (B9, B10), the bundle listing bounded (J11), the run answer held to 100000 characters with each cut named on a line of its own, plus the unframed run contract by literal (a clean run is its stdout alone, a failing run opens with one status line of the abnormal facts, `[stderr]` only when stderr is not empty, `(no output)` when nothing is left; J12), and the runner's refusal message sanitized on the line after the fixed text, unframed (J13) — and a handler crash answered `internal` with `log.exception` in-process (K1) and through `McpServer.run()` while the next request is still served (K2), and the flat params schema — a schema key the called function does not read dropped before dispatch, a key outside the schema refused with the did-you-mean pointer (L1-L3), and a schema key holding its type's empty value (`""`, `[]`, `0`) counted as omitted, so `load` and `run` with every key empty answer as the plain call and `name` `""` is refused `name is required` (L4-L6) `tests/test_mcp_skill.py:_run_schema`; group M, the produced documents: a `.pdf` or, since `004a296` (M15), a `.docx` of any case out file as a blob under its own MIME and a `.typ` or `.md` as a text EmbeddedResource block after the text block under a `skill-out://` uri, a bad `.typ` or `.md` not emitted and said so, no base64 in the text part `Scripts/mcp-skill.py:_doc_block`, and the blocks in natural path order per component (M16) `Scripts/mcp-skill.py:_natural_path_key`; and group N, the optional `inputs` run parameter: files staged as top-level files beside the bundle, an unresolved ref refused by index and never sent, flat safe names unique ignoring case, strict base64, count and byte bounds shared with the bundle, content never logged, and the runner body cap still applied `Scripts/mcp-skill.py:_validate_inputs`; and group P `tests/test_mcp_skill.py:_run_images`, the `--image-skill TIER:SKILL` allowlist: a `.png` or `.jpg`/`.jpeg` out file as an `image/png` or `image/jpeg` blob resource only for a listed `(tier, skill)`, `.json` never, an invalid or repeated entry refusing start, every `run_script` carrying `skill` `<tier>/<name>`, an allowlisted run's answer cap at the runner's 64 MiB override bound plus 64 KiB, 128 out files shown, and an image whose leading bytes miss its extension's PNG/JPEG signature not emitted and said so `Scripts/mcp-skill.py:_IMAGE_MAGIC`. The one live row, J1, is INFO off macOS and under a nested Seatbelt, counted either way — [[0032-a-runner-behind-a-proxy]], [[mcp-skill]] |
| `mcp_gd` | the Google Drive / Calendar / Sheets server `Scripts/mcp-gd.py` behind its one `gd_call` tool `tests/test_mcp_gd.py`, imported in-process and pointed at a plain-HTTP loopback fake Google by swapping the connection factory, its one seam, so no real Google host is ever contacted `Scripts/mcp-gd.py:_GD_CONNECTION_FACTORY`: the strict 0600 config with every required, unknown and optional key (A), the launch flags `--download-dir`, `--upload-root` inside `--project-root` and the `login` arguments (B), the protocol and the dispatcher with its near-miss pointers that never resolve (C, D), argument validation before any token read or socket, proven by a trap (E), the transport — host allowlist before any socket, the TLS context inspected, no proxy, no redirect followed, no `Authorization` replay, error text reduced to one clean line (F), a handler crash at layers D and W (G), the token store — skew and floor, one forced refresh per 401 and never a re-sent mutation, exactly one refresh under threads and under two stores sharing the `flock`, an atomic 0600 write-back under injected failures (H), `login` — PKCE, state, the client secret, a refresh token required, `127.0.0.1` only, the timeout (I), a canary scan for planted secrets in every log, output and error (J), all twenty functions' parameter layer with the `send_updates`, `attendee_domains` and formula refusals (K), the local-file containment and protected classes (L), the reply envelope — `untrusted` on every function, the cleaner, tail truncation, base64 never cut (M), the Drive, transfer, Calendar and Sheets handlers against the fake peer, the policy refusals reaching zero peer requests (N-Q), `McpServer.run()` live — a reply-only cancel, the crash layers, a debug-level wire-log canary (R) — and one row per theme of the code-mode security review's fix list, each run red first (S) `tests/test_mcp_gd.py:_run_s`, and the `init` subcommand (T): a `client_secret_*.json` turned into the 0600 config, the installed client type only, the host table, symlink and size refusals, no overwrite without `--force`, no secret printed and no partial file `Scripts/mcp-gd.py:_init_main`. A4 is INFO when not run as root, counted either way — [[0036-own-code-not-a-remote-server]], [[mcp-gd]] |
| `messagebox` | the peer-messaging client `Scripts/mcp-messagebox.py` behind its one `messagebox_call` tool, against `tests/_stub_messagebox_hub.py`, an in-memory stand-in for the hub's `/peers/*` routes on loopback whose own state machine is a group of the suite `tests/test_messagebox.py`: the protocol envelope of a plain launch; the text rule (every refused class, the `system-reminder` tag and ai-soul's folded markers, CRLF, NFC, the code-point and byte limits) `Scripts/_mcp_spool.py:unsafe_text_reason`; the token file rules; owner detection (`cli`, `sdk-cli`, `MESSAGEBOX_FORCE`, `MESSAGEBOX_DISABLE`, a missing or ambiguous sessions file, the parent-chain walk) `Scripts/_mcp_spool.py:_find_owner`, and the register name taken from a valid `CLAUDE_LOOP_ENTITY`, an invalid one or none falling back to the working directory's basename (D14-D16, `24bc918`); register, poll, the spool write and ack folding, a duplicate delivery and the 404 re-register; the `send`, `reply`, `ack` and `status` flows, an `unknown` status row with a null stamp accepted; every tool result's text rendered as Markdown fields — never a JSON object, no brace and no peer id — with `structuredContent` unchanged, a refusal reading `error (<code>): <message>`, and a `summary` param on `send` accepted and never sent to the hub (E17-E20, `5772c10`) `Scripts/mcp-messagebox.py:_result_markdown`; no redirect followed and the token in no output; backoff and `Retry-After`; hostile hub payloads refused with no spool write; spool hygiene and the second-server `flock`; `bye` on stdin EOF and SIGTERM; the start-up sweep; the handler-crash layers; a slow hub call that does not block the read loop, and a cancel; and group N, R-0074's (name, project) identity: the old-daemon 400 probe and the legacy latch, the `instanceKey` on poll, send and bye only, `name:project` addressing, takeover, `superseded` and `name-taken` against the stub's new-daemon mode, and N12, `owner.json` written before `info` can say registered `tests/test_messagebox.py:_run_n`; and R-0116's peer files: group O, the raw and folded marker check and the daemon's file-name rule in process `tests/test_messagebox.py:_run_o`, group P, the streamed upload, its local and hub refusals, the features gate, an early 413 with a lingering close and the two-transfer cap `tests/test_messagebox.py:_run_p`, and group Q, `fetch` under the session cwd, its directory, `.part`, checksum and existing-target refusals and the deadline `tests/test_messagebox.py:_run_q`, against the stub's `files=True` mode. The suite was written red first — [[mcp-messagebox]], [[scripts]] |
| `messagebox_hook` | `Scripts/messagebox-hook.py`, the asyncRewake hand-off from a session's spool to the model, run as a real `python3 -I` subprocess against temp sessions and spool roots `tests/test_messagebox_hook.py`: every quiet exit 0 (disabled, no spool, a missing or invalid sessions file, an entrypoint that is not `cli`, an `owner.json` naming another pid or start, `hook.lock` held, symlinked or loose directories); a young session's wait for its spool, which delivers a late spool and exits quiet at the deadline `Scripts/messagebox-hook.py:await_spool`; the owner walk through `sh` wrappers and its hop limit; the exact stderr frame with a fresh nonce and the `.json` to `.delivered` rename; seq order; the per-wake message and byte caps with the first message always delivered; every failing file renamed `.rejected` and never injected (a symlink, an oversize file and a FIFO among them); the text rule compared with the server's code point by code point; the idempotent fence transform over hostile texts; the claim race between threads and processes; an AST proof that the hook imports no `socket`, `urllib` or `http`; the `from=NAME:PROJECT@HOST` header (`NAME@HOST` for an empty or absent project) and the strict `from.project` rule; group I, R-0116 files: the nonce-anchored file line with its neutralised name, the hub's no-reply hint, a malformed `file` rejecting its record whole, a folded-marker text rejected and a forged `<<peer-file` neutralised in any folded spelling `tests/test_messagebox_hook.py:_run_i`; and end-to-end runs with the real server and the stub hub, old and new daemon, and a file sent, framed and fetched. The hook is not an MCP server, so no per-server roster sees it — [[mcp-messagebox]], [[scripts]], [[generated-regions]] |
| `llm_router` | the LLM router `Scripts/llm-router.py`, its live cases driven against a scripted loopback backend peer (`ScriptedPeer`), which replays a wire fixture from `tests/files/llm_router/` where a case names one; the deadline cases run on an in-process router with its deadline constants patched to milliseconds, and only the real SIGTERM drain stays a subprocess `project-forge.yaml`. Its groups: config `tests/test_llm_router.py:group_a`, the front — and in it B36-B39, the lingering close after an authenticated 413, 415 or 405: an oversize body written whole before the client reads still gets its status, an `Expect: 100-continue` refusal is answered at once, an unauthenticated 401 never lingers, and the byte cap, the deadline and EOF each end the drain with a FIN, in-process with `Scripts/llm-router.py:_HTTP_LINGER_BYTES` and `Scripts/llm-router.py:_HTTP_LINGER_S` shrunk `tests/test_llm_router.py:gb_linger_bounds` — `tests/test_llm_router.py:group_b`, the outbound request — including a shutdown that cuts a stalled resolve, a stalled connect, and a non-stream call or a stream still waiting for its head, each answered 5xx before the drain runs out (C15, C16, R-0095) `tests/test_llm_router.py:group_c`, passthrough `tests/test_llm_router.py:group_d`, the llama.cpp request and event quirks `tests/test_llm_router.py:group_e`, the Mistral request — Anthropic to chat-completions translation and the 422 rewrite `tests/test_llm_router.py:group_f`, the Mistral stream — chat-completions SSE to Anthropic SSE, a call to a tool the request did not offer refused on the stream and the non-stream path (case G23; review finding F26 of R-0093, not test case F26, which is the image estimate in group F), and a tool call cut by the output cap dropped with the answer ending `max_tokens` on both paths (G24) `tests/test_llm_router.py:group_g`, timeouts and client disconnect per kind `tests/test_llm_router.py:group_h`, the Anthropic to Responses request translation for the codex and openai kinds `tests/test_llm_router.py:group_k`, the OAuth config write-back — flock, merge, directory-relative rename `tests/test_llm_router.py:group_l`, the Responses SSE to Anthropic SSE stream, with a `function_call` cut by the output cap dropped under `max_output_tokens` and refused under any other ending (M26), then the structure-only DEBUG lines and the opt-in route options: one terminal-event line carrying the stream's event counts and the done call facts, one request-shape line, the `capture_dir` last body, and the `max_output_tokens` and `parallel_tool_calls` options (M27-M33) `tests/test_llm_router.py:group_m`, the OAuth token store — single-flight refresh, a forced refresh on 401, the negative cache, a bounded wait `tests/test_llm_router.py:group_n`, the `login` subcommand `tests/test_llm_router.py:group_o`, the structure-only `upstream failed:` WARNING for a pre-head close, a stream ended early, a 429, an idle stall and a translator's own refusal, named `translator_refused:` in its reason (P5) `tests/test_llm_router.py:group_p`, the image endpoints `/v1/images/generations` and `/v1/images/edits` on an `openai` api_key backend — the `modality` route key, byte-exact forwarding and raw relay, the per-endpoint 415 and the boundary 400, the OpenAI error envelope and the upstream error hygiene, the `/v1/models` additions and `?modality=` filter, the canonical-only multipart sniffer in-process, the size bounds, a log sweep with Q-local sentinels, the rebuilt `Content-Type`, the idle timeout, the `--max-image-requests` cap and the fixed upstream path (Q1-Q18 with Q8b; there is no Q13, folded into Q1) `tests/test_llm_router.py:group_q`, the `sdcpp` kind on a scripted peer whose fixtures follow a live sd-server probe — its config rules, an optional `api_key` accepted only as a bearer (`auth_header` omitted or `authorization`), every request guard, the prompt-marker refusal, the rebuilt answer and the error mapping, exactly `Authorization: Bearer <key>` at the peer with a key and no credential header without one, a fixed upstream path, and the key absent from stderr, the log file, the answer, the route repr and the upstream-failure WARNING (R14) `tests/test_llm_router.py:group_r` `tests/test_llm_router.py:GR_IDS`, the codex image routes through the N group's TLS auth and codex peers with synthetic fixtures — the `/codex/images/...` paths, byte-identical bodies, the login headers without `session_id`, one 401 refresh resending the same body, the usage-limit and plan mapping, the token and account-id scrub `tests/test_llm_router.py:group_s` `tests/test_llm_router.py:GS_IDS`, the streamed image answers on an `openai` route — events relayed byte for byte, the line, event and line-count limits, the completion rules (by event name or a data-only `type`), the `: ping` comment, the slot freed on every exit, in-band errors, the relay hardening `tests/test_llm_router.py:group_t` `tests/test_llm_router.py:GT_IDS`, the advertised image sizes — an image route's declarative `sizes` and `default_size` accepted on every image kind and refused by path on a chat or the default route and in every malformed shape, the `/v1/models` entry keys under each `?modality` filter, and a size outside the list or none at all reaching the peer byte for byte, nothing enforced or injected, plus U4, an image entry's `edit_formats` read off the adapter's `IMAGE_EDIT_JSON` / `IMAGE_EDIT_MULTIPART` flags (json first; `[]` for a kind with neither) and never on a chat route `tests/test_llm_router.py:gu_u4` `tests/test_llm_router.py:group_u` `tests/test_llm_router.py:GU_IDS`, the `rawllm` kind relayed raw on `/v1/chat/completions`, `/v1/embeddings`, `/v1/rerank` and `/v1/messages`, written threat-table first — the response-head allow-list as its first red case, a truncated upstream never read as complete, the per-endpoint body caps with 411 before 413, bearer, method, media type and query, strict JSON with the `model` and `stream` rules, `--max-llm-requests` keyed on the backend's kind, the exact upstream request with its fixed path, the `anthropic-*` headers, a non-SSE answer to a stream request, the byte-exact SSE relay with its terminators and limits, upstream errors and 3xx, the config rules, the `/v1/models` listing and the `count_tokens` refusal, log hygiene, a case-variant `model` or `stream` key on `/v1/messages` refused (V15, security finding F1), and an upstream 413 on the head alone, arriving while the body is still being written, answered as the client's 413 with an early 500 or a bare close still the 502 (V16, against the scripted peer's `head_only` mode) `tests/test_llm_router.py:gv_v16` `tests/test_llm_router.py:group_v` `tests/test_llm_router.py:GV_IDS`, secret leak `tests/test_llm_router.py:group_i`, then static rules over the source — the image cases J42 (chat kinds inherit the image hooks; it also pins the codex image paths beside the profile row's path, `sdcpp` as image-only, and `IMAGE_STREAMING` with the two stream hooks on the `openai` kind alone `tests/test_llm_router.py:GJ_IMG_STREAM_HOOKS`), J43 (nothing formats the request or its raw bytes and fields `tests/test_llm_router.py:rule_j43`) and J44 (an upstream image path only from `IMAGE_PATHS` `tests/test_llm_router.py:rule_j44`) among them — and sandbox hygiene, with a sweep of the fixture directory for the key prefix and every `TF_*` sentinel `tests/test_llm_router.py:group_j`. Every fixture is synthetic — the llama.cpp and Mistral ones until the user-gated captures M4 and M5 run, the Responses ones typed from the event contract pending a live capture — so a case resting on one is labelled "defensive, not observed" `tests/files/llm_router/README.md` — [[llm-router]] |
| `gpu_router` | the GPU app supervisor `Scripts/gpu-router.py` against two adversarial stub children, the sd-server stand-in `tests/files/gpu_router/tf_stub_sd.py` and the inferNO-style LLM stand-in `tests/files/gpu_router/tf_stub_llm.py`, which serves several model ids from one process, does not listen while it loads and streams SSE on command, as a subprocess for the CLI, exit-code, ready-file and signal cases and as a privately loaded module with its timing constants and seams patched where the observable is one of the router's own windows. Its groups, in run order `tests/test_gpu_router.py:GROUP_ORDER`: config and CLI refusals, the listener keys and their precedence and the app keys (kind, `model_ids` and the index collisions, `ready_path` / `ready_status`, the per-kind deadline caps, `child_port`, the opt-in `embed_capable` key, llm only and a real bool, L50) `tests/test_gpu_router.py:GL_CASES`, routing and the model sniffer, the llm routes' tokens, caps and kind check `tests/test_gpu_router.py:GR_CASES`, the pure FIFO decision with the abort matrix, the strict de-chunker, the stream head parser, the bounded stream queue and the embeddings/rerank retarget as a pure decision (D27) `tests/test_gpu_router.py:GD_CASES`, spawn, readiness with its probe path and a fixed child port, the kill-before-reap stop ladder and the restart budget `tests/test_gpu_router.py:GS_CASES`, and the child's merged stdout+stderr in the router log (S23-S31: one reader thread per child, DEBUG rows with an app and pid prefix, sanitized so child text cannot forge a log line, capped per line and rate-limited, a flood that never blocks the child, a WARNING tail on a failed start, a grandchild holding the pipe, the reader ended by a stop flag and never by EOF, a surviving group's members read from a fake `/proc`, and a failed start whose group survived the ladder recorded rather than forgotten) `tests/test_gpu_router.py:GS_OUT`, one request in flight, queued and forced unloads, a cancel that kills nothing and the admission race, then the zombie diagnostics — a rate-limited WARNING, a crash after a send dumping the tail, a failed start whose surviving group is left a DEAD zombie (QS17-QS19) — and the `embed_capable` retarget: an embeddings or rerank request served by a resident READY `embed_capable` app with no swap and the body untouched, a start as before when none is resident, and chat paths never retargeted (QS20-QS22), and a leader that dies after the stop ladder gave up reaped by the re-probe so its zombie clears, while a live group member keeps it a zombie (QS23-QS24) `tests/test_gpu_router.py:GQS_CASES`, retries, `request_timeout`, the poison prompt, a squatter that never sees a request and the llm deadlines that abort without a kill `tests/test_gpu_router.py:GT_CASES`, auth, framing, the byte-exact relay, the per-kind body caps, the `anthropic-*` headers, the stream head allow-list, an incremental chunked stream, a mid-stream EOF never replayed, the closed error table, and P50-P54, the lingering close after an authenticated 413, 415, 405 or 503 `queue_full`: an oversize body written whole before the client reads still gets its status, the 401, a post-bearer 400 and the 411 close at once and are not drained, and the byte cap, the deadline and EOF each end the drain with a FIN, in-process with `Scripts/gpu-router.py:_SD_LINGER_BYTES` and `Scripts/gpu-router.py:_SD_LINGER_S` shrunk `tests/test_gpu_router.py:p53` `tests/test_gpu_router.py:GP_CASES`, departed clients, a client that leaves a stream and racing unloads `tests/test_gpu_router.py:GQH_CASES`, `/v1/unload` through any id, a force mid-stream and the aggregated `/v1/models` `tests/test_gpu_router.py:GU_CASES`, the injected front policy ([[0029-the-http-front-is-a-domain]]) `tests/test_gpu_router.py:GG_CASES`, end to end through llm-router's `sdcpp` and `rawllm` kinds with a bearer key to the stub apps, chat, image and embedding requests interleaved in strict FIFO `tests/test_gpu_router.py:GE_CASES`, and static AST rules over the router source, among them the lock discipline, units 1-3 reading no clock, randomness, socket or subprocess, and a stream abort that never kills `tests/test_gpu_router.py:GA_CASES` — [[gpu-router]], [[0035-one-gpu-several-apps]] |
| `tshark_fields` | `mcp-tshark`'s `analyze` `fields` parameter, with the server imported in-process and `_get_tshark` / `_run_tshark` swapped for a recorder, so no tshark binary and no capture is needed: a JSON list and the documented comma-separated string build the same `-e` argv, and any other type is a `ValueError` refusal answered as an error reply — never the `AttributeError` a list used to raise from `.split(",")`, which escaped the handler's refusal envelope as an internal error `Scripts/mcp-tshark.py:_run_analyze`; then hygiene `tests/test_tshark_fields.py` |
| `fetch` | `Scripts/fetch.py`'s own half — the generated Chrome client inside it is `generated_region`'s and `mcp_chrome`'s — fully offline: a real child only for a URL the public-only connect policy refuses or a cache hit, and a scripted session with fake `sleep` / `clock` / `rand` everywhere else, so a schedule is read off rather than waited for `tests/test_fetch.py`. A no import side effects, `--help` and usage errors; B a refused URL as exit 1 and exactly one `fetch.py:` stderr line with no retry sleep; C the sha256 cache — a pre-seeded hit with no network, `--out`, `--meta`, binary stdout, damaged and non-2xx entries ignored; D the backoff schedule, `Retry-After` and the stderr sanitizer; E the `Fetcher` loop — pacing, retries, the session rebuild, caching; F `main()` in-process — `--meta` on an HTTP-error exit, stdout bytes, exit codes; H the POST path — method / data / header validation, the header parser, the cache bypass, the cors-mode request on a scripted session and the CLI usage errors; G hygiene — [[scripts]] |
| `task_scripts` | the task-script family's explicit `--yaml PATH` — `task-update.py`, `task-show-details.py` and `task-implementation-plan.py` — each run as a child process whose cwd holds a **decoy** `requirements.yaml` and a decoy plan document, so a script that ignores the flag and falls back to the cwd is caught by the decoy changing or showing up rather than by an exit code `tests/test_task_scripts.py`: A `task-update.py`'s `--yaml` / `-y` / `--yaml=` at any position, the default unchanged, an unreadable file as one stderr line and exit 1 with no fallback `tests/test_task_scripts.py:group_a`; B `task-show-details.py`'s `--yaml` read as named with no walk-up, the default walk-up unchanged `tests/test_task_scripts.py:group_b`; C `task-implementation-plan.py` with `--yaml` and no `--doc` printing no plan document and exactly one stderr warning naming `--doc` and `--no-doc`, `--doc` injecting that one document and no other, `--no-doc` silent, the no-flag default still injecting the default document, and `--doc` beside `--no-doc` an argparse usage error (exit 2, nothing on stdout) `tests/test_task_scripts.py:group_c`; D the deployed copy `ClaudeCode/scripts/task-implementation-plan.py` byte-identical to `Scripts/` `tests/test_task_scripts.py:group_d`; E hygiene — no new path in the repo tree and no bytecode written `tests/test_task_scripts.py:group_e` — [[requirements-yaml]], [[scripts]] |
| `smoke` | JSON-RPC plumbing invariants across every server file, including the error-envelope contract ([[scripts]]), and the near-miss pointer: a function (on the proxy, a tool) one typo away from a real one is answered `Did you mean '<real>'?`, a name resembling nothing is not, and on every host whose source refuses an unknown parameter a near-miss key is refused with the shared `Unknown params for` sentence and draws the canonical name (`context_chars` -> `context_lines` on purity) `Scripts/_mcp_smoke_test.py:near_miss_checks`, while on every host that learned to refuse one later a call spelled as its documentation spells it is not refused `Scripts/_mcp_smoke_test.py:DOCUMENTED_CALL`; plus mcp-gdc's `open_pages` alias dispatching as `list_pages` with no uncallable `gdc_call` offered `Scripts/_mcp_smoke_test.py:gdc_open_pages_checks`, and mcp-context7's and mcp-lldb's unknown-function lists checked the same way for an uncallable `context7_call` / `lldb_call` `Scripts/_mcp_smoke_test.py:uncallable_dispatcher_checks`. Every server with a function layer is also sent a function-less call carrying params, a stray key or a `function` nested inside params, each refused, while the empty call and the host's neutral status params keep the banner `Scripts/_mcp_smoke_test.py:missing_function_checks`, and a `function` of `7`, `true`, `[]` and `{}`, each answered `function must be a string` with `isError` set and never by the `-32603` catch-all `Scripts/_mcp_smoke_test.py:nonstring_function_checks`. A server row may declare what its forced-exception probe answers (`forced_exc_code`, `-32603` by default): mcp-search, mcp-sandbox, mcp-skill, mcp-gd and mcp-messagebox declare `-32602`, because each refuses a non-object `params` before any handler runs; mcp-search's `run()` catch-all is proven live by `mcp_search`'s `run-catch-all-live-32603` row instead, and the two runners' layer D by `mcp_sandbox` F9 and `mcp_skill` K2. mcp-sandbox's row launches against a config generated at runtime in place of the `{sandbox_config}` placeholder `Scripts/_mcp_smoke_test.py:SANDBOX_CONFIG_TOKEN`, and mcp-gd's in place of the `{gd_config}` placeholder `Scripts/_mcp_smoke_test.py:GD_CONFIG_TOKEN` — a 0600 config written from one pure text helper `Scripts/_mcp_smoke_test.py:_gd_smoke_config_text` whose token file is never created, so its near-miss and documented-call probes end before any token read or socket — as do the `mcp_footprint` and `name_existence` probes `Scripts/_mcp_smoke_test.py`; mcp-messagebox's row strips every `MESSAGEBOX_*` variable from the child's environment and sets `MESSAGEBOX_DISABLE=1`, so the server starts inactive and its probes end at the inactive refusal, never at a hub, and mcp-purity's row launches with `--clangd --luals`, since both LSP backends are off without them ([[0038-the-lsp-backends-are-opt-in]]) `Scripts/_mcp_smoke_test.py:SERVERS` |

There is **no auto-discovery**: adding a suite is three edits — the module, a
wrapper function, and the `SUITES` row `tests/run.py`.

Adding a server is the same discipline seen from the other side. When
`Scripts/mcp-search.py` arrived (`8dde3a6`), every per-server suite had to be given
a declared row for it before it could pass: `read_loop` (a worker pool)
`tests/test_read_loop.py`, `cancel` (`reply-only`) `tests/test_cancel.py`,
`wire_log` `tests/test_wire_log.py`, `handler_crash` `tests/test_handler_crash.py`
and `protocol_version`. Each of those typed counts moved with it — Idea 1's alarm
working, not noise — and the new values live only in `tests/run.py:SUITES`.

`Scripts/mcp-sandbox.py` and `Scripts/mcp-skill.py` repeated it, with one rule
added because those five suites **discover** `Scripts/mcp-*.py` by glob: the
declared row and the moved count land in the commit that creates the server's
file, never later, since the file alone already turns the suites red. The
sandbox is `kill` in `cancel` (every request-scoped child adopted and its
group signalled) and the skill loader `reply-only`; `py_deps` moved too, its
3.10+ API scope widened to both files. After both landed `tests/run.py:SUITES`
typed `read_loop` 55, `cancel` 92, `wire_log` 68, `handler_crash` 68,
`protocol_version` 83 and `py_deps` 63, beside the three new suites
`sbx_restrict` 104, `mcp_sandbox` 142 and `mcp_skill` 77 and `mcp_proxy` at 123
with group M — `mcp_sandbox` F9 and `mcp_skill` K1-K2 drive layer D live,
because the smoke probe answers -32602 now and no longer reaches it. Security
review round 1 then moved five of them, every added row run red first:
`sbx_gate` 105 to 128, `sbx_restrict` 104 to 113, `mcp_sandbox` 142 to 151,
`mcp_skill` 77 to 83 and `mcp_proxy` 123 to 124. Security review rounds 2 and
3 moved two more, red first again: `sbx_gate` 128 to 135 (group M, H1 and R2)
and `sbx_restrict` 113 to 118 (group X, X10 in round 2 and X11-X14 in round
3). Measured on 2026-10-11 the fleet ran 6256 cases in 42 suites. The lazily
created tier root then moved `mcp_skill` 83 to 89 (A6-A9 and E4-E5: a missing
root or `skills.json` is an empty tier with no error), red first, and the
python3 `site` key moved `mcp_sandbox` 151 to 154 (A12 config, D5 golden argv,
I12 a live venv import), red first. Network egress
(2026-10-12, uncommitted when this was written,
[[0033-egress-through-an-allowlisting-proxy]]) then moved three, red first:
`mcp_sandbox` 154 to 192, `sbx_restrict` 118 to 134 (group N, S17 and X15)
and `sbx_gate` 135 to 141 (EG-ctl and EG1-EG5). The flat `skill_call` params
schema (`a3601b1`) then moved `mcp_skill` 89 to 92 (group L, L1-L3: a schema
key the called function does not read is dropped, a key outside the schema is
still refused), red first, and the empty-value rule (`731e149`) moved it 92 to
95 (L4-L6: a schema key holding `""`, `[]` or `0` counts as omitted, so
`name` `""` is `name is required`), red first. Three suites were then added rather than moved, and four moved. `tshark_fields`
(`c1d496a`) landed at 10 (A 7, E 3), red first. The exclude-glob prune and the
`git grep` no-match answer (`c58a905`) moved `purity_file_ops` 230 to 236
(group T) and `mcp_git_params` 314 to 317 (group K), and `max_depth` and
`multiline` (`65b0c2a`) moved `purity_file_ops` 236 to 317 (groups U 51 and V
30), red first. `fetch` landed with `Scripts/fetch.py` (`e03045a`) at 43, which
also moved `py_deps` 63 to 64 by widening its 3.10+ API scope to the new file,
and POST support (`309544a`) moved `fetch` 43 to 59 (group H). The per-feature
task YAML (`d2b8ebf`) added `task_scripts`, typed 29 when it landed (groups A
12, B 6, C 8, D 1, E 2), and `pr-update` (`49e4f35`) moved `bitbucket_cli` 132
to 133. Making `task-implementation-plan.py`'s `--doc` and `--no-doc` mutually
exclusive (2026-10-16, uncommitted when this was written) then moved
`task_scripts` 29 to 30 (C9, `plan-doc-no-doc-exclusive`: groups A 12, B 6, C 9,
D 1, E 2, as the comment above its row says) `tests/run.py:SUITES`.
The Jenkins job CLI (`fc63561`) then added `jenkins_job_cli`, typed 49 when it
landed (groups A 9, B 6, C 4, D 15, E 10, F 5).
`md_outline` (`12eed32`) then moved `inspect_validate` 280 to 313 (group S 29,
plus 4 rows from the registry-driven gates that cover every function).
The sd-server supervisor (`91ff40b`,
[[0034-sd-router-a-supervisor-and-proxy-for-sd-server]]) then added
`sd_router`, typed 211 when it landed (groups A 17, L 32, R 20, D 22, S 20,
Q-sched 16, Q-http 5, T 13, P 38, U 18, G 6, E2E 4, as the comment above its
row says), moved `py_deps` 64 to 65 by widening its 3.10+ API scope to the new
file, moved `generated_region` 140 to 142 (`log-file-symlink-refused` and
`httpfront-ready-file-unique-tmp`, with sd-router a third HTTP-front host), and
moved `llm_router` 459 to 460 (R14: the `sdcpp` bearer key never leaks; the
credential rows were run red first) `tests/run.py:SUITES`.
The listener options in the config (`ea5bdc8`) then moved `sd_router` 211 to
220 (L 39, P 40), a count `project-forge.yaml` kept at 211 until the rename
(`bde9876`) mirrored it, keeping 220 under the new name `gpu_router`. The GPU
app generalisation ([[0035-one-gpu-several-apps]]) moved it three times, red
first: 220 to 239 with the llm kind (`ef2ea0d`), 239 to 251 with streaming and
the abort matrix (`da9eb1e`), and 251 to 252 with the rawllm chain E6
(`f43a052`), which also moved `llm_router` 460 to 475 (group V, 15 cases)
`tests/run.py:SUITES`. The process and listener options as config keys then
moved `gpu_router` 252 to 255 (L46-L48: `ready_file`, `log_file`, `debug`) and
`llm_router` 475 to 479 (A51-A54: the eleven listener keys, their precedence,
their refusals and the OAuth write-back keeping them; A9 now takes
`max_requests` as its unknown-key example, `body_limit` being a key now)
`tests/run.py:SUITES`. Several listeners on one port then moved `gpu_router`
255 to 259 (L49, P47-P49) and `llm_router` 479 to 483 (A55, B33-B35); L34 and
A53 no longer list a one-element `bind` list as a bad type, and the live
two-address cases bind `127.0.0.2` only where the host can (Linux), exercising
`127.0.0.1` alone on macOS `tests/run.py:SUITES`.
The `embedding` and `rerank` route modalities left `llm_router` at 483: they
extend cases A55, V5, V12 and V13 (accept/refuse matrix, each raw endpoint
admitting only its modality, the listing and its filter) rather than add one.
The readable upstream error detail (`47dd15e`) added M24, an upstream overload
typed `overloaded_error`, and M25, the upstream code and a scrubbed message on
the failure line, without touching the table: `llm_router` stayed typed 483
until the messagebox commit (`2191df6`) moved it to 485. The Responses fixes and debug lines then moved
it 485 to 488 with the tool call cut by the output cap (`a6cdfc1`: G24, M26 and
P5) and 488 to 495 one case per commit (M27-M33: the terminal-event line, the
request-shape line, `capture_dir`, the event counts, the done call facts,
`max_output_tokens` and `parallel_tool_calls`), and `edit_formats` in
`/v1/models` (`bf8b180`) moved it 495 to 496 (U 3 to 4), and an upstream 413
that arrives on a broken pipe answered as the client's 413 (`9d8cfa7`) moved it
496 to 497 (V 15 to 16: V16) `tests/run.py:SUITES`; the same commit raised the
chat body cap to 32 MiB in both routers, widening llm_router's V3 and
gpu_router's P42 and R21 in place, so `gpu_router` stayed at 276.
The webfetch session's duplicate-cookie refusal and lifetime cap (`66e2731`,
[[0037-a-session-is-an-explicit-host-set]] addendum) moved `mcp_chrome` 902
to 904 `tests/run.py:SUITES`.
Making purity's LSP backends opt-in (`8717044`,
[[0038-the-lsp-backends-are-opt-in]]) moved `purity_lsp` 155 to 187 (group K,
32 cases), and the smoke row and both purity suites now launch with
`--clangd --luals` `tests/run.py:SUITES` `Scripts/_mcp_smoke_test.py:SERVERS`.
The child's output in gpu-router's log and the zombie after a failed start
(`5de1f34`) moved `gpu_router` 259 to 271 (S 22 to 31, Q-sched 16 to 19)
`tests/run.py:SUITES`. The opt-in `embed_capable` app key (`8e8638c`) then
moved it 271 to 276 (L 49 to 50, D 26 to 27, Q-sched 19 to 22: L50, D27,
QS20-QS22) `tests/run.py:SUITES`. Reaping a leader that dies after the stop
ladder gave up (`26f6b20`) moved it 276 to 278 (Q-sched 22 to 24: QS23, QS24)
`tests/run.py:SUITES`. A `.docx` out file as a blob resource (`004a296`)
moved `mcp_skill` 135 to 136 (M15). Markdown tool-result text and the
swallowed `summary` param (`5772c10`) moved `messagebox` 167 to 171
(E17-E20). The mounted wiki instances (`535ea8e`,
[[0039-a-mounted-wiki-is-read-only-and-untrusted]]) moved `wiki_recall` 173
to 363 (groups U-AA), red first, and `generated_region` 147 to 148 (the
`--mounts-file` strict site); `mcp_footprint`'s new group W moved no typed
count, since that suite declares none. `pr-comment-edit` (`173b8d6`) moved
`bitbucket_cli` 133 to 142. The pack skill ([[pack]]) added two suites:
`24bc918` landed `pack_apply` at 42 and `pack_cli` at 48 and moved
`messagebox` 171 to 174 (D14-D16, `CLAUDE_LOOP_ENTITY` as the register
name); Milestone B (`0555d6b`) moved `pack_cli` 48 to 68 and Milestone C's
`propose` (`8296a49`) 68 to 76 `tests/run.py:SUITES`. The lingering close after an authenticated pre-body
refusal (`c699ee2`) moved `mcp_proxy` 124 to 128 (J 50 to 54: J51-J54), red
first `tests/run.py:SUITES`, and its port to llm-router (`323b66c`) moved
`llm_router` 497 to 501 (B 35 to 39: B36-B39), red first
`tests/run.py:SUITES`, and its port to gpu-router (`e3a15a5`) moved
`gpu_router` 278 to 283 (P 49 to 54: P50-P54), red first
`tests/run.py:SUITES`. The forge no-silent-green fix (`de8e595`: `env_schema` on build
and clean targets, an undefined `${env.X}` refused, a cwd inside another forge
project refused) moved `forge_dispatch` 16 to 36 (groups D 6, E 6, F 8), run
red first: 12 of the 20 new cases failed, and the 8 that passed are the
controls and the two declared decisions `tests/run.py:SUITES`. The mcp-jenkins
`_err` fix (`3b91159`) moved `param_contract` 53 to 54, red first: all 12
jenkins functions answered a TypeError when unconfigured `tests/run.py:SUITES`.
The forge per-call `project_root` (`02759ff`) moved `forge_dispatch` 36 to 57
(group G, 21 cases), run red first: 19 of the 21 failed, the 2 that passed a
control and the non-string refusal the old unknown-param refusal already gave;
its security fix round moved it 57 to 69 (group H and the hardening cases), red
first: 9 of 12 failed, the 3 that passed group H's controls
`tests/run.py:SUITES`.
The `--image-skill` image resources and the per-skill `out/` cap override
(`e9f387e`, R-0069, [[0032-a-runner-behind-a-proxy]] addendum of 2026-12-02)
moved three suites: `mcp_skill` 136 to 152 (group P: P1-P7 7 of 7 red first,
P8-P12 with P10 a no-regression guard, P13-P16 from the security fix round 3
of 4 red first), `mcp_sandbox` 197 to 218 (group M: M1-M13, then the fix
round's M14-M18 red first 4 of 5, then the review round's pins M19-M21) and
`mcp_proxy` 128 to 130 (A14, B8, red first 2 of 2) `tests/run.py:SUITES`.
The typed-table comment above the `mcp_sandbox` row lagged at `M 18` = 215
until `3ac41f2` brought it to `M 21` = 218; the declared count is the one the
run checks either way.
R-0074, the (name, project) peer identity (`5857bcf`, [[mcp-messagebox]],
[[pack]]), moved three suites, red first: `messagebox` 174 to 193 (group N:
the old-daemon probe, the keyed protocol, takeover, `superseded` and
`name-taken`, with the stub hub in both daemon modes), `messagebox_hook` 88 to
96 (the `from=NAME:PROJECT@HOST` header, the strict `from.project` rule and an
end-to-end run against the new daemon) and `pack_cli` 76 to 80
(`MESSAGEBOX_NAME` / `MESSAGEBOX_PROJECT` in the member and project precedence,
sync and apply refusing a differing `MESSAGEBOX_PROJECT`) `tests/run.py:SUITES`.
A four-fix pass (uncommitted when this was written) then moved four suites,
every added row run red first: `mcp_sandbox` 218 to 222 (R-0098's D8-D10, the
sbx cap mirrors and the over-cap plan refusal, and H29, the natural `out/`
order), `mcp_skill` 152 to 153 (M16, documents in natural path order),
`messagebox` 193 to 194 (N12, `owner.json` before the session reports
registered) and `param_contract` 54 to 55 (jenkins' `_err` keeping its message
over an `error=` extra; `_err('x', error='y')` carried error `y`)
`tests/run.py:SUITES`.
R-0116, peer files (after `96c4f67`, [[mcp-messagebox]]), moved two suites,
every added row run red first: `messagebox` 194 to 235 with the plan's rows
(A +2, H +3, O 10, P 12, Q 11, S +3; B2, A2 and the hook's E4 re-pointed,
count-neutral)
and then to 246 with the code-mode review's fix round (P13-P16, Q12-Q18), and
`messagebox_hook` 96 to 103 (group I) and then to 104 (I8, the folded
`<<peer-file`) [[security-review-20261205-160000]] `tests/run.py:SUITES`.
mcp-webfetch joining `param_contract` as its tenth host (uncommitted when
this was written, after `0c29ba0`) moved it 55 to 60, its 5 rule rows: the
first run was red 5 of 5 on the instrument alone (`bs4` missing at load, now
stubbed), and with the host loaded no contract row was red
`tests/run.py:SUITES`.
These are a snapshot copied for the reader, not a second authority: the
table wins wherever the two disagree, and the fleet total is computed by the
run, never typed `tests/run.py:main`.

`Scripts/mcp-gd.py` (`7787308`) and `Scripts/mcp-messagebox.py` (`2191df6`)
repeated the rule, each landing its rows in the commit that created the file: a
worker pool in `read_loop` `tests/test_read_loop.py`, `reply-only` in `cancel`
(a cancelled Google mutation or hub `send` still completes) `tests/test_cancel.py:FLEET`,
the out site at full shape in `wire_log` `tests/test_wire_log.py:WIRE`, layer W
and layer D in `handler_crash` `tests/test_handler_crash.py`, and
`protocol_version`, which finds them by glob; mcp-gd also widened `py_deps`'s
3.10+ API scope `tests/test_py_deps.py:NEW_39_SCOPE`. Their own suites,
`mcp_gd`, `messagebox` and `messagebox_hook`, were added rather than moved, and
so was `documents`, which came with the documents skill (`3a40ce3`). The two
fleet-wide dispatcher fixes, the function-less call carrying params (`95ea101`)
and the non-string `function` (`877f54c`), then added rows to `generated_region`
and to every in-process suite that drives a dispatcher (`inspect_validate`,
`purity_file_ops`, `mcp_git_params`, `wiki_recall`, `forge_dispatch`,
`mcp_search`, `tshark_fields`, webfetch's half of `mcp_chrome`, `mcp_gd` and
`messagebox`). Apart from the `llm_router` catch-up above, none of the counts
those commits set or moved is repeated here: they live only in
`tests/run.py:SUITES`.

### Why the smoke check is still standalone

`Scripts/_mcp_smoke_test.py` sits outside `tests/`, and the runner treats its
**interface** as frozen: it invokes the script as a subprocess, consumes its
exit code, and surfaces its output only on failure `tests/run.py`. That is also
why it reports *servers* rather than cases — the aggregate sums the two units
separately instead of inventing a case count for it.

A frozen interface is not a frozen file. Its launch table has since gained a
`registered` flag per entry, recording whether Claude Code actually starts that
server as opposed to merely whether the file exists
`Scripts/_mcp_smoke_test.py`. The table enumerates server *files*, the two sets
are **not** equal, and conflating them has already produced one wrong fleet-wide
conclusion here — which is why `mcp_footprint` sums only over registered servers
while the smoke check deliberately ignores the flag: its job is that every server
file still speaks the protocol, registered or not.

The same harness carries the **live** half of the cancel gate, which `cancel`
cannot reach because it only reads the AST. Every server gets malformed or unknown
`notifications/cancelled` messages, each followed by a ping, and must answer the
ping and never the cancel `Scripts/_mcp_smoke_test.py:cancel_notification_checks`.
Two probes then cancel a call that is really in flight. On jenkins, two calls are
held open by a loopback HTTP peer: the one cancelled for real is never answered,
and a sibling targeted only by ill-typed ids (`true`, `1.0`, `"1"`) still is
`Scripts/_mcp_smoke_test.py:inflight_cancel_probe`. This proves reply suppression
only, because jenkins is `reply-only`. On forge and on wiki, a cancelled call's
child pid (a test command, a `measure` command) must be gone well before its sleep
ends, and the cancelled id must never be answered
`Scripts/_mcp_smoke_test.py:inflight_kill_probe`. Nothing proves live that the
`task` servers stop their work or that the tshark, git or inspect children die:
those are declared and AST-checked only, and `pg-cancel` is proven against a fake
server in `cancel`, not a live PostgreSQL.

The smoke check is also the fleet's one deliberate exception to the child-env
rule, and the exception is argued rather than inherited: its `Popen` passes no
`env=` and no `-B` `Scripts/_mcp_smoke_test.py`. That is safe by **architecture**
— a server runs as `__main__`, which CPython never caches, and the
generated-region design means it imports no sibling from this repo
[[generated-regions]], so there is nothing here for CPython to write bytecode
for. Measured, not reasoned: a standalone run with `PYTHONDONTWRITEBYTECODE`
unset starts every server in the launch table and leaves the tree bytecode-free.
The note records its own expiry condition — the first server to grow a
repo-local import breaks the premise, and the suites asserting zero absolutely
are what would say so.

## Fixtures

`tests/files` holds committed fixtures, not code: nothing there is compiled,
linked, shipped or imported. Two kinds live side by side, and they follow
different rules `tests/files/README.md`.

The C and Lua sources under `c/` and `lua/` are for `purity_lsp`.

The `tf` prefix on every symbol is an **invariant, not a style choice** — a
repo-wide search for a real symbol must never match this directory.
`tests/files/c/tf_broken.c` and `tests/files/lua/tf_broken.lua` are
**deliberately broken** and carry a header telling you so: *"Do not fix this
file. A test asserts that clangd reports a problem here; repairing it would
silently disable that assertion."* Their defects are asserted at their planted
lines.

No `compile_commands.json` is committed, and that omission is load-bearing twice
over: it is why the language server emits no progress notifications against this
repo, and why a cache-exception list can stay empty while its group asserts
strictly.

Everything else is a **recorded measurement**, and the rule for those is the
opposite of "keep it working": never regenerate one from the code it judges,
because a fixture rebuilt from the module would agree with whatever the module
does. `html/` pins the stdlib Bing parser to what lxml returned (`py_deps`);
`enc/` holds `br` / `zst` / `gz` bodies produced once by the `brotli`, `zstd`
and `gzip` CLIs, with bombs, truncated input and an over-window zstd frame
(`mcp_decoders`); `chrome_capture/` is ONE historical Chrome 153 ClientHello
(R-0017) read by name, so its suite's case count cannot move when captures are
added and a refresh leaves it alone (`chrome_capture`); `chrome/154/` is the
growing set — one reduced JSON fixture
per connection, one subdirectory per capture set, exported from a real Chrome on
loopback (every set from Chrome 154 except `hrr-p384/`, the P-384
HelloRetryRequest set, which came from Chrome 157.0.8103.51 and is recorded as
such in `tests/files/chrome/154/README.md`) — which is the only place `mcp_chrome` learns what Chrome sends, and is
refreshed from a browser as [[chrome-profile-refresh]] describes. `tls/` is not
a measurement but test-only loopback material: a test CA whose private key is
deliberately not committed and a localhost leaf signed by it, never to be added
to a trust store `tests/files/tls/README.md`. `mcp_proxy/` is not a measurement
either: `tests/files/mcp_proxy/tf_stub_child.py` is the adversarial stub MCP
child that crashes, stalls, floods and paginates on command, run as `__main__` by
the `mcp_proxy` suite and by the proxy's smoke row `Scripts/_mcp_smoke_test.py`
and never imported `tests/files/README.md`. `llm_router/` holds the backend
wire fixtures — llama.cpp and Mistral SSE streams and error bodies, which the
`llm_router` suite's scripted loopback peer replays by name, and OpenAI
Responses SSE streams, which its Responses group reads in-process; none is a
measurement yet: every one is hand-written from the documented wire shapes —
the first two kinds pending the user-gated captures M4 and M5, the Responses ones
from the event contract with invented ids and a placeholder
`encrypted_content` — the cases resting on them are labelled "defensive, not
observed", and no fixture ever holds a key, token or account value
`tests/files/llm_router/README.md`. `gpu_router/` is not a measurement either:
`tests/files/gpu_router/tf_stub_sd.py` is the adversarial stub sd-server child
that serves the four image routes with canned sd-shaped JSON and crashes,
stalls, keeps generating, spawns a grandchild or fails its first starts on
command, and writes fixed texts to its stdout or stderr for the output reader
(colour escapes, a bare CR, a line shaped like a router log record, bad UTF-8,
a 7000-byte line with no newline, a flood larger than a pipe holds) or leaves a
grandchild in its own session holding the output pipe `tests/files/gpu_router/tf_stub_sd.py:TF_EMIT_WORDS`, and `tests/files/gpu_router/tf_stub_llm.py` its inferNO-style twin: one
process serving several model ids on the four llm routes, silent while it
"loads", streaming SSE chunked or close-delimited, dropping a stream or
planting a hostile head on command, with a start and request ledger the no-kill
cases read; both run as `__main__` by the `gpu_router` suite and are never
imported `tests/files/README.md`. The `rawllm` SSE streams
`tests/files/llm_router/tf_rawllm_chat.sse` and
`tests/files/llm_router/tf_rawllm_messages.sse` are hand-written like the other
`llm_router` fixtures.

Support code a suite imports, rather than a recording it replays, sits beside
the suites in `tests/` instead of under `tests/files`. `tests/_stub_messagebox_hub.py`
is an in-memory stand-in for the hub's `/peers/*` routes, one loopback
`ThreadingHTTPServer` with the hub's ack state machine and per-route fault
injection, imported by `tests/test_messagebox.py`. Its `files=True` option
(always with `new=True`) adds the R-0072 file routes, `/peers/files/upload` and
`/peers/files/get`, and the `files` feature, with four fault modes of their
own: `early` (upload refused before the body is read, then a lingering close),
`tamper` (the get answer's `sha=`, `length=` or `body=` overridden, extra
`headers=` pairs sent), `stall` and `drip` `tests/_stub_messagebox_hub.py:StubHub`. `tests/_stub_pack_hub.py`
is its counterpart for the pack board: an in-memory stand-in for the hub's
`/pack/sync`, `/pack/pull`, `/pack/claim`, `/pack/update` and `/pack/propose`
routes on one loopback `ThreadingHTTPServer`, taking the `pack-sync/1` body as
strictly as the board does, with per-route fault injection, imported by `tests/test_pack.py` alone
`tests/_stub_pack_hub.py`. The `documents` case modules
and `tests/documents_helpers.py` hold `unittest` classes and synthetic-dump
builders that only `tests/test_documents.py` loads; none of their names starts
with `test_`, so nothing else discovers them.

## Invariants a newcomer breaks

- **Never write a case count into a module docstring.** It is written once, in
  `tests/run.py`, where it is checked against the run. A second copy is a number
  nobody verifies.
- **Every scanner suite must carry a negative control.** *"A checker that
  silently matches nothing is indistinguishable from a clean tree."*
  `tests/test_spawn_stdin.py`
- **AST, never regex, for source-scanning suites** — both regex false-positive
  shapes are live in this repo, so the justification is empirical, not aesthetic.
- **Bytecode discipline comes in two kinds, and they are not interchangeable.**
  `sys.dont_write_bytecode` is set before the first repo import `tests/run.py`,
  and every child process inherits `PYTHONDONTWRITEBYTECODE=1`
  `tests/_harness.py:child_env`. What backs that up at runtime is two different
  assertions. Most snapshotting suites check a **delta** — nothing created,
  nothing touched since the suite started — which stays silent on a file that
  was already there, because it reads as "1 before, 1 after". A smaller set
  asserts **zero, absolutely**, so a pre-existing artifact is a finding no
  matter who wrote it; `tests/test_purity_lsp.py:_pyc_problems` is that check
  with its reasoning attached, and it reports pre-existing files separately from
  newly written ones because the fix differs — delete the litter versus stop
  producing it. The delta sites in `tests/test_mcp_footprint.py` and
  `tests/test_spawn_stdin.py` carry a note saying which kind they are and where
  the absolute form lives. A third shape exists in exactly one place:
  `name_existence` pairs its delta FAIL with an INFO row listing stale `.pyc`
  for the modules it imports `tests/test_name_existence.py:IMPORTED_MODULES` —
  unattributable to this run, but it must stay visible.
- **Neither bytecode set gets a count written down here.** Both move whenever a
  suite is added, and the number this page used to carry was not a measurement
  but one stale ancestor copied three ways — the same wrong "two" sat in
  `project-forge.yaml` and `tests/README.md`. The fleet's sources now state it
  structurally instead: *a tree every suite that snapshots bytecode asserts
  stays empty* `project-forge.yaml` `Scripts/MCP_SKELETON.md`, and
  `tests/README.md` names one example of each kind with no count at all. This
  is also why `py_compile` must never be reintroduced `project-forge.yaml`.
- **Two sandbox conventions coexist and are not interchangeable.** Some suites
  use a system temp workspace; others use a per-run `.claude/tmp/<suite>/`
  directory whose escape is structurally gated — a single write path and a single
  child launcher record every target, and the group fails if any recorded path
  leaves the sandbox.
- **No clean target wipes `.claude/tmp`.** It holds the session handoff document
  and is gitignored, so it is not recoverable; suites clean their own
  subdirectories in a `finally`.
- **Nothing numeric may be typed if the module under test publishes it** —
  `wiki_recall` reads the live constants, because a hardcoded copy would still
  pass after somebody swapped the real values out, which is the exact edit its
  group exists to catch.
