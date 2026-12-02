# tests/

Stdlib-only functional test suites for this repo. No pytest, no third-party
dependencies, no build step. Everything is driven from one entry point:

```bash
python3 tests/run.py
```

Works from any working directory — all paths are derived from `__file__`,
never from `os.getcwd()`.

**Inside a Claude Code session, go through forge instead.** The repo root
carries a `project-forge.yaml`, and the standing rule is that when that file
exists, every build/test/clean goes through `forge_call` rather than Bash:

```
forge_call(function="test", params={"targets":["all"]})
forge_call(function="test", params={"targets":["purity_lsp"]})
forge_call(function="test", params={"targets":["all"],"env":{"RUN_ARGS":"mcp_first_guard --whitebox"}})
forge_call(function="clean", params={"targets":["pycache"]})
```

Each test target `requires` the `syntax` build target, so a broken edit fails in
under a second instead of after a full suite. `RUN_ARGS` on the `all` target is
the full surface — suite names and flags both — because `run.py` already takes
those as positional arguments. The `python3` invocations below remain correct
for a plain shell and for CI.

> **This file is the WHAT and HOW. The WHY lives in the wiki.**
> `docs/subsystems/tests.md` carries the design: why severity is argued per rule
> rather than assumed, what a *suppressor* is and what the removed fourth one
> cost, why the harness is two layers, why some counts are declared and others
> derived, and the invariants a newcomer breaks. Read it before changing how a
> suite decides FAIL versus INFO. Keep that reasoning there, not here — two
> documents arguing the same case will drift, and the wiki page is the one a
> lint pass re-checks against the code.

> **Case counts are not written down here.** They live in exactly one place —
> the `SUITES` table in `run.py` — and `run.py` asserts every declared count
> against what the suite actually reported, failing the run on drift. This
> README deliberately names *groups*, not totals: a count duplicated into prose
> goes stale and then gets quoted as fact. That has already happened six times
> in this repo (a commit message advertising "119 cases" for a 121-case suite,
> an unpushed-commit total, a hardcoded fleet size of 16 after the fleet dropped
> to 15, two "10 canonical" comments, and a "13 `luals_*` names" blurb). Run the
> suite; believe the run. The same rule applies to a module docstring — the
> drift gate compares the `SUITES` table against the run and nothing else, so a
> count written anywhere else is unchecked by construction.

## Suites

One registry entry per suite in `run.py`: the in-process Python suites listed
below plus `smoke`, which runs as a subprocess and reports *servers* rather than
cases. The table is the roster; `run.py` is the registry. (No suite count in
this sentence on purpose — the one it used to carry was already two suites
behind, which is the same failure mode the case-count note above describes.)
Per-suite coverage detail lives in each module's own docstring; the design
rationale lives in `docs/subsystems/tests.md`.

| name | file | groups |
|---|---|---|
| `inspect_validate` | `test_inspect_validate.py` | A–R |
| `mcp_first_guard` | `test_mcp_first_guard.py` | A–O |
| `sbx_gate` | `test_sbx_gate.py` | A–Q |
| `sbx_seccomp` | `test_sbx_seccomp.py` | A–D, H |
| `purity_lsp` | `test_purity_lsp.py` | A–K |
| `purity_file_ops` | `test_purity_file_ops.py` | A–V |
| `mcp_git_params` | `test_mcp_git_params.py` | A–N |
| `name_existence` | `test_name_existence.py` | A–I |
| `spawn_stdin` | `test_spawn_stdin.py` | A–D |
| `mcp_footprint` | `test_mcp_footprint.py` | A–H |
| `wiki_recall` | `test_wiki_recall.py` | A–T |
| `wiki_index` | `test_wiki_index.py` | A–H |
| `wiki_addendum` | `test_wiki_addendum.py` | A–E |
| `jira_cli` | `test_jira_cli.py` | A–M |
| `bitbucket_cli` | `test_bitbucket_cli.py` | A–K |
| `checkpoint` | `test_checkpoint.py` | A–M |
| `roadmap` | `test_roadmap.py` | A–M |
| `roadmap_board` | `test_roadmap_board.py` | A–F |
| `pack_apply` | `test_pack_apply.py` | apply, events, text, readers, digest, gates, hygiene |
| `pack_cli` | `test_pack.py` | body, paths, digest, http, config, cli, commands, fence, apply, hygiene |
| `generated_region` | `test_generated_region.py` | A–H |
| `mcp_websocket` | `test_mcp_websocket.py` | A–F |
| `read_loop` | `test_read_loop.py` | A–F |
| `cancel` | `test_cancel.py` | A–G |
| `wire_log` | `test_wire_log.py` | A–F |
| `handler_crash` | `test_handler_crash.py` | A–E |
| `table_cells` | `test_table_cells.py` | A–G |
| `protocol_version` | `test_protocol_version.py` | A–E |
| `forge_dispatch` | `test_forge_dispatch.py` | A–H |
| `py_deps` | `test_py_deps.py` | A–E |
| `search_parsers` | `test_search_parsers.py` | A–C, E |
| `smoke` | `Scripts/_mcp_smoke_test.py` | — |

## Commands

```bash
python3 tests/run.py                        # every suite
python3 tests/run.py inspect_validate       # one suite
python3 tests/run.py mcp_first_guard smoke  # a subset
python3 tests/run.py --brief                # terse one-line-per-case output
python3 tests/run.py --keep                 # keep the generated fixture dirs
python3 tests/run.py --help                 # usage + valid suite names
```

Every suite file is also runnable standalone, with the same exit-code contract:

```bash
python3 tests/test_inspect_validate.py
python3 tests/test_mcp_first_guard.py
python3 tests/test_sbx_gate.py
python3 tests/test_purity_lsp.py
python3 tests/test_purity_file_ops.py
python3 tests/test_mcp_git_params.py
python3 tests/test_name_existence.py
python3 tests/test_spawn_stdin.py
python3 tests/test_mcp_footprint.py
python3 tests/test_wiki_recall.py
python3 tests/test_wiki_index.py
python3 tests/test_wiki_addendum.py
python3 tests/test_jira_cli.py
python3 tests/test_bitbucket_cli.py
python3 tests/test_checkpoint.py
python3 tests/test_roadmap.py
python3 tests/test_roadmap_board.py
python3 tests/test_pack_apply.py
python3 tests/test_pack.py
python3 tests/test_generated_region.py
python3 tests/test_mcp_websocket.py
python3 tests/test_read_loop.py
python3 tests/test_cancel.py
python3 tests/test_wire_log.py
python3 tests/test_handler_crash.py
python3 tests/test_table_cells.py
python3 tests/test_protocol_version.py
python3 tests/test_forge_dispatch.py
python3 tests/test_py_deps.py
python3 tests/test_search_parsers.py
python3 Scripts/_mcp_smoke_test.py
```

An unknown suite name is a hard error (`exit 2`) that lists the valid names.

`purity_lsp` is the slow one (~45 s): it drives live `clangd` and
`lua-language-server` children through a real handshake. It SKIPs gracefully
when those binaries are absent, so a machine without the toolchain still exits
0. Both backends are off unless mcp-purity is launched with `--clangd` /
`--luals`, so the suite's main child (and `purity_file_ops`'s, and the smoke
row) pass both flags; group K launches its own children to test the flags and
points every enabled backend at a nonexistent binary, so it spawns no language
server and needs no toolchain. Everything else finishes in seconds.

## Exit-code contract

* `0` — every selected suite passed and no declared case count drifted.
* `1` — at least one case/server failed, or a suite's declared count in
  `SUITES` no longer matches its run. Failing suites are named in the
  `AGGREGATE` block; drift is reported separately with the declared and actual
  numbers.
* `2` — bad invocation (unknown suite name).

A case is counted as failing purely on the presence of recorded problems.
`INFO` cases record the actual behaviour of deliberately under-specified edge
cases and never fail — but an `INFO` case that breaks a hard invariant
(non-zero exit, dirty stderr) still fails.

**Read the `INFO` lines.** They are the most interesting output in the suite,
and a green summary hides them — the reasoning is in
`docs/subsystems/tests.md`, but operationally:

```bash
python3 tests/run.py <suite> | grep -iE "INFO|SKIP"
```

Note that `SKIP` is not a harness status. Two suites define it locally as a
plain string, and a `SKIP` row with no recorded problems tallies as a **PASS**;
`purity_lsp` instead records its skips as `INFO`. Two conventions, so read a
tally with that in mind.

## Tests never write into the repo tree

Hard rule, enforced rather than hoped for:

* Fixtures are generated from scratch on every run into a
  `tempfile.mkdtemp()` directory (`_harness.TempWorkspace`) and removed
  afterwards. `--keep` retains the directory and prints its path.
* Suites that need scratch *inside* the repo — `name_existence`,
  `spawn_stdin`, `mcp_footprint`, `read_loop`, `cancel`, `wire_log` — use a per-run
  `.claude/tmp/<suite>/run-<unique>/` directory instead, and that boundary is
  structurally gated: a single write path and a single child launcher record
  every target, and the group fails if any recorded path escapes the sandbox.
  The per-run subdirectory exists because two concurrent instances at a fixed
  path had one instance's teardown deleting the other's fixtures mid-probe.
* `_harness.repo_tree()` is the snapshot behind the `no-new-repo-paths` delta
  check in every suite that takes it — a strict subset of the ones that
  snapshot bytecode, and deliberately not enumerated here, because the set
  grows whenever a suite is added and a list in prose is checked by nobody —
  and it
  **excludes `.claude/tmp` at any depth** as well as `.git`. Without that, the
  per-run directories above are visible to a *different* suite's before/after
  window: serially within one fleet run they are harmless, but two overlapping
  fleet runs put one instance's transient sandbox inside the other's window and
  fail a case no rule was broken to earn. It lived as four hand copies until one
  of them independently grew the exclusion and the other three never learned it
  — homing it beside its twin `pycache_snapshot` is what ended that. Two things
  it records rather than repeats: the any-depth match mirrors `.gitignore:5-9`
  (`**/.claude/tmp`, unanchored for a reason given there) as a **declared**
  divergence — the check is an `os.walk` over names and deliberately never
  consults git — and the match is per path component, never `str.startswith`,
  because `".gitignore".startswith(".git")` is True and the prefix test this
  replaced silently ate that file out of the snapshot.
* `_harness` sets `sys.dont_write_bytecode = True` and exports
  `child_env()`, which puts `PYTHONDONTWRITEBYTECODE=1` into the environment
  of **every** child process, so neither the runner nor any server/hook it
  spawns can drop a `.pyc` anywhere under the repo. `run.py` sets the same flag
  before its own first repo import.
* `--whitebox` needs to import the hook module; it goes through
  `_harness.load_module_from_path()`, which pins `dont_write_bytecode` for the
  duration of the import.
* Two kinds of runtime assertion back this up, and they are **not**
  interchangeable. Most suites check a *delta* — that the run wrote no new and
  touched no existing `.pyc` — which stays silent on a file that was already
  there. A smaller set asserts **zero** absolutely, because a pre-existing file
  reads as "1 before, 1 after" and sails straight through a delta check, which
  is exactly how one hid under `Scripts/__pycache__` until it was found by
  hand. `purity_lsp` group I is the absolute form; `inspect_validate` group D
  is the delta form, split into a `pycache-new` and a `pycache-touched` case.
  No count is given here on purpose: both sets move whenever a suite is added.

Nothing under `Scripts/`, `ClaudeCode/`, `tests/` or the repo root is created
or modified by a test run.

## Layout

```
tests/
  run.py                     single entry point / aggregator + the SUITES table
  _harness.py                shared plumbing, used by every suite
  test_inspect_validate.py   groups A-R
  test_mcp_first_guard.py    groups A-O
  test_sbx_gate.py           groups A-Q   (grant-only gate; the guard's mirror)
  test_purity_lsp.py         groups A-K   (live clangd + lua-language-server; K: the opt-in flags, nothing spawned)
  test_purity_file_ops.py    groups A-V   (stdlib file handlers, no binary, ~2s)
  test_mcp_git_params.py     groups A-N   (offline, subprocess stubbed)
  test_name_existence.py     groups A-I
  test_spawn_stdin.py        groups A-D   (offline, AST only, nothing spawned)
  test_mcp_footprint.py      groups A-H   (AST + one handshake per server)
  test_wiki_recall.py        groups A-T   (synthetic corpus, offline)
  test_wiki_index.py         groups A-H   (the server's INDEX renderer -- archive
                                           pages counted, never listed -- both
                                           copies of the six page-type constants
                                           and the _wikilib helpers compared side
                                           by side, and the freshness.py /
                                           reindex.py wrappers driven against
                                           mkdtemp corpora and fixture git repos)
  test_wiki_addendum.py      groups A-E   (drives addendum.py as a child against
                                           a mkdtemp wiki root; the live docs/
                                           is digested before and after)
  test_jira_cli.py           groups A-M   (transport injected, nothing dialled)
  test_bitbucket_cli.py      groups A-K   (transport injected, nothing dialled
                                           -- the one case that needs the REAL
                                           opener gets it without a socket, by
                                           calling urllib_fetch with a host-less
                                           URL urllib rejects before connecting;
                                           the write set is DERIVED by driving
                                           every handler through a
                                           verb-recording transport rather than
                                           typed a second time, and the merge
                                           gates are measured as zero requests
                                           rather than asserted as statement
                                           order)
  test_checkpoint.py         groups A-M   (drives a WRITER: every path is a
                                           mkdtemp path, never either of the
                                           script's own default targets)
  test_roadmap.py            groups A-M   (drives the roadmap WRITER: every path
                                           is a mkdtemp path and the default
                                           target is unreachable by construction;
                                           group K digests the live roadmap and
                                           archive and runs last, always)
  test_roadmap_board.py      groups A-F   (runs the read-only board as a child
                                           in a mkdtemp sandbox -- markdown
                                           cells decoded back, an html data
                                           block that cannot close its script
                                           tag, --out name/symlink refusals;
                                           the live roadmap is digested)
  test_generated_region.py   groups A-H   (in-memory only, writes nothing --
                                           re-renders every generated region
                                           from the canonical source its own
                                           marker names and demands byte
                                           identity, imports every canonical
                                           module and unit-tests its blocks,
                                           and decides tab re-indentation per
                                           BLOCK rather than per file)
  test_mcp_websocket.py      groups A-F   (loopback only, writes nothing -- the
                                           stdlib WebSocket client against an
                                           oracle written from RFC 6455, then
                                           both hosts' generated copies driven
                                           against a loopback CDP peer)
  test_read_loop.py          groups A-F   (offline, AST only, nothing spawned --
                                           ADR 0008's read-loop shape in every
                                           Scripts/mcp-*.py, with the per-server
                                           pool/coroutine split declared in a
                                           table rather than inferred)
  test_cancel.py             groups A-G   (offline, nothing spawned -- R-0006:
                                           every Scripts/mcp-*.py handles
                                           notifications/cancelled on its read
                                           loop before dispatch, through an id
                                           registry that excludes initialize,
                                           with what a cancel reclaims declared
                                           per server; A-F are AST only, G
                                           drives mcp-postgres.py's CancelRequest
                                           against a loopback fake server
                                           (R-0043); the live half is smoke)
  test_wire_log.py           groups A-F   (offline, AST only, nothing spawned --
                                           F12/CWE-532: both wire sites of every
                                           Scripts/mcp-*.py log protocol
                                           structure and never a payload body or
                                           value, truncation NOT accepted as a
                                           mitigation, the shape each site may
                                           log declared per server, and
                                           MCP_SKELETON.md's own sample lifted
                                           by script and gated the same way)
  test_handler_crash.py      groups A-E   (offline, AST only, nothing spawned --
                                           every tool-handler catch-all leaves a
                                           traceback at a level the default
                                           WARNING configuration emits, at BOTH
                                           site layers, each declared per server
                                           rather than inferred)
  test_table_cells.py        groups A-G   (in-memory only, writes nothing --
                                           imports the real escapers and calls
                                           them, with reversibility a SEPARATE
                                           clause from the column count)
  test_protocol_version.py   groups A-E   (offline, AST only, imports no server
                                           -- the handshake version declared
                                           once as McpServer's first member and
                                           READ by the initialize reply, with
                                           the fleet's agreement asserted
                                           BETWEEN the files so the suite never
                                           holds a copy of the number)
  test_forge_dispatch.py     groups A-H   (in-process, mkdtemp fixtures, starts
                                           no server -- `status` is the empty
                                           call on all four of its paths; D-F:
                                           no silent green from env_schema,
                                           ${env.X} or a foreign cwd; G:
                                           params.project_root names a worktree
                                           under .claude/worktrees/ or is
                                           refused; H: the foreign-cwd walk
                                           under a subdirectory --config)
  test_py_deps.py            groups A-E   (offline, AST only, starts nothing --
                                           pure Python 3.9 + stdlib: allowlisted,
                                           find_spec-guarded third-party imports,
                                           3.9 syntax, and the stdlib Bing parser
                                           pinned to lxml's fields)
  files/                     tf_-prefixed C and Lua fixtures for purity_lsp,
                             plus html/ for py_deps
  README.md
```

Everything under `files/` carries a `tf` prefix, and that is an invariant: a
repo-wide search for a real symbol must not land in a fixture.
`files/c/tf_broken.c` and `files/lua/tf_broken.lua` are **deliberately invalid**
— assertions depend on the language servers reporting problems on them. Never
"repair" them.

## Adding a suite

Three edits, once the suite file exists — there is no auto-discovery:

1. Write `tests/test_<name>.py` exposing `run(opts) -> _harness.Suite`
   (record cases with `suite.record(group, cid, problems, ...)`), plus a
   `main(argv=None)` for standalone use.
2. Add a runner one-liner in `run.py`:
   `def run_<name>(opts): return run_python_suite("test_<name>", opts)`
3. Add its entry to the `SUITES` list in `run.py`:
   `("<name>", run_<name>, "one-line description", <case count>)`

Declare the case count so drift fails loudly. Pass `None` instead **only** when
the count is data-derived rather than a fixed case table — `name_existence`
generates one case per name found in the corpus, `spawn_stdin` one case per
spawn site found under `Scripts/`, and `mcp_footprint` several per server in the
launch table, so pinning any of those totals would fail on every legitimate
change to the very thing it measures. What is typed gets checked; what is
derived gets derived. For those suites the gate is the *invariant*, not the
count: "new spawn site with no explicit stdin at `foo.py:120`" is a far better
error message than "265 != 262".

`read_loop` is the deliberate counter-example, and it is worth understanding
before copying the rule mechanically: it also emits cases per server, yet its
count is **typed**. The difference is what a moved count MEANS. A new spawn site
is ordinary; a new MCP server that has not declared its concurrency decision is
the exact defect that suite exists to catch, so there the drift line is a second
alarm rather than noise.

Once the three edits are in place, `run.py` handles the name, the subset
selection, and the aggregation.
