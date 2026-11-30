#!/usr/bin/env python3
"""forge_call's function dispatch: the `status` spelling and what it advertises.

`handle_forge_call` in Scripts/mcp-forge.py answers an EMPTY `function` with the
server status, and it does so at four separate points -- a missing config, a
YAML parse error, a config carrying validation errors, and the ordinary status
reply at the end.  `status` is the word a caller reaches for when that is the
answer it wants, and it is folded to "" before any of those points reads the
name.  The risk this suite exists for is a fold placed LATER than that: it would
still pass the ordinary case and quietly fail the other three, where `status`
would be answered as an unknown function or a config error instead.

So group A drives the dispatcher through all four paths, and each path carries
its own control row: the SAME fixture called with a real function (`list` or
`build`) must come back as the error the path exists to produce.  Without that
control a fixture that failed to trigger its path -- a "broken" YAML the parser
happens to accept -- would make the status row pass for the wrong reason.

Group B is the advertising half.  An alias nobody is told about is a feature
nobody calls, so the unknown-function error, the tool description's Functions
block and its closing `Call without 'function'` line, and the inputSchema's
`function` description must each name it.  Each is PARSED -- a list item, a
name-column entry, an exact `function="status"` spelling -- because every one of
those texts already contained the word "status" before the alias existed, and a
substring test would have passed against the old wording.

Groups D-F close three ways a build or test call could report a green it never
earned.  Each fixture command writes what it saw into a file, so the cases read
the EFFECT (which value arrived, whether a command ran at all), never only the
reply.  D: a build or clean target's env_schema is honoured exactly as a test
target's -- defaults reach the command and the child env, a required key no
layer sets refuses the target, an undeclared call env warns, and a requires:
prerequisite gets its OWN defaults.  E: an ${env.X} that no layer defines and
the env_schema does not declare refuses the target before its first command; a
declared-optional key still expands to "", and so (by decision) does an unknown
placeholder outside the env namespace.  F: a cwd (params.cwd, absolute or
relative, or settings.cwd) that lies inside a directory with its own
project-forge.yaml -- a git worktree, typically -- is refused before anything
runs, prerequisites included; a plain subdirectory, the root, and a cwd outside
the root with no descriptor of its own still run.

Imported in-process (`handle_forge_call` is a pure function of its arguments and
the config file), so no server child is started; groups D-F do run the
fixtures' shell commands (`touch`, `printf`) inside the workspace.  Fixtures are
written into a `tempfile.mkdtemp()` workspace; group C asserts the repo tree and
its bytecode are untouched.

Groups:
  A  `status` == the empty call, on every one of the empty call's four paths
  B  `status` is advertised wherever the function list is
  D  env_schema applies to build and clean targets and prerequisites
  E  an undefined ${env.X} is refused, never expanded to ""
  F  a cwd inside another forge project is refused
  C  hygiene
"""

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _harness as H  # noqa: E402

NAME = "forge_dispatch"
SERVER = H.repo_path("Scripts", "mcp-forge.py")
CFG = "project-forge.yaml"

# One fixture per path through handle_forge_call's empty-function branches.
# `None` means no config file at all.  Each carries the real function whose
# answer proves the fixture reached the intended path, and a token that answer
# must contain.
YAML_OK = (
    "version: 1\n"
    "test:\n"
    "  unit:\n"
    "    description: \"a target\"\n"
    "    commands:\n"
    "      - \"true\"\n"
)
YAML_BROKEN = "version: \"unterminated\n"
YAML_INVALID = (
    "version: 1\n"
    "configuration:\n"
    "  settings:\n"
    "    timeout: soon\n"
)
PATHS = (
    # (label,       yaml,         control function, control must say)
    ("ok",          YAML_OK,      None,    None),
    ("missing",     None,         "list",  "config file not found"),
    ("parse-error", YAML_BROKEN,  "list",  "YAML parse error"),
    ("invalid",     YAML_INVALID, "build", "validation error"),
)


def reply_text(reply):
    """The body of a handler reply, whichever key the handler used."""
    if not isinstance(reply, dict):
        return repr(reply)
    return reply.get("__raw_text__") or reply.get("error") or repr(reply)


# ---------------------------------------------------------------------------
# Group A -- `status` answers exactly what the empty call answers
# ---------------------------------------------------------------------------

def group_a(suite, mod, ws):
    for label, yaml_text, ctl_fn, ctl_token in PATHS:
        root = ws.subdir(label)
        if yaml_text is not None:
            ws.write_text(os.path.join(label, CFG), yaml_text)

        empty = mod.handle_forge_call({}, root, CFG)
        by_name = mod.handle_forge_call({"function": "status"}, root, CFG)
        by_short = mod.handle_forge_call({"f": " status "}, root, CFG)
        problems = []
        if "error" in empty or "## mcp-forge status" not in reply_text(empty):
            problems.append("the EMPTY call is not a status reply here: %s"
                            % reply_text(empty)[:160])
        if by_name != empty:
            problems.append("function=status differs from the empty call: %s"
                            % reply_text(by_name)[:160])
        if by_short != empty:
            problems.append("f=' status ' differs from the empty call: %s"
                            % reply_text(by_short)[:160])
        suite.record(
            "A", "status-is-empty-call-%s" % label, problems,
            detail=["path: %s" % label,
                    "the full reply dicts are compared, not a substring, and",
                    "the `f` spelling with padding rides along because the",
                    "fold happens after the strip"],
            text=reply_text(by_name), showable=True)

        if ctl_fn is None:
            continue
        ctl = mod.handle_forge_call({"function": ctl_fn}, root, CFG)
        text = reply_text(ctl)
        problems = []
        if "error" not in ctl:
            problems.append("function=%s was accepted, so the fixture never "
                            "reached the %s path" % (ctl_fn, label))
        elif ctl_token.lower() not in text.lower():
            problems.append("function=%s error does not mention %r"
                            % (ctl_fn, ctl_token))
        suite.record(
            "A", "control-%s-path-reached" % label, problems,
            detail=["CONTROL: the same fixture with a REAL function must be",
                    "refused with the error this path exists for, or the",
                    "status row above passed on a fixture that never took it",
                    "reply: %s" % text[:200]],
            text=text, showable=True)

    # A call with NO function that carries params (or the p form, or a stray key)
    # is refused; an EXPLICIT `status` keeps whatever params ride along, because
    # the fold to "" happens after the check reads the raw spelling; a params of
    # only the ceiling stays the status.
    root = ws.subdir("ok")
    problems = []
    for what, args, want in (
            ("params only", {"params": {"kind": "test"}}, "top level"),
            ("p only", {"p": {"kind": "test"}}, "top level"),
            ("empty f + p", {"f": "", "p": {"kind": "test"}}, "top level"),
            ("stray key", {"other": 1}, "top level"),
            ("nested", {"params": {"function": "list", "kind": "test"}}, "inside params"),
            ("ceiling + stray", {"params": {"max_answer_chars": 5, "kind": "x"}}, "top level")):
        reply = mod.handle_forge_call(args, root, CFG)
        text = reply_text(reply)
        if "error" not in reply or want not in text:
            problems.append("%s: %s" % (what, text[:160]))
    suite.record("A", "function-missing-is-refused", problems,
                 detail=["params / p / stray key without a function: isError-shaped",
                         "{'error': ...} naming 'top level' (and 'inside params' when",
                         "the function sits in params)"])

    empty = mod.handle_forge_call({}, root, CFG)
    problems = []
    for what, args in (
            ("status + params", {"function": "status", "params": {"kind": "x", "zzz": 1}}),
            ("status + p", {"function": "status", "p": {"kind": "x"}}),
            ("f status + params", {"f": " status ", "params": {"zzz": 1}}),
            ("ceiling only", {"params": {"max_answer_chars": 5}}),
            ("empty f + empty p", {"f": "", "p": {}})):
        reply = mod.handle_forge_call(args, root, CFG)
        if reply != empty:
            problems.append("%s differs from the empty call: %s"
                            % (what, reply_text(reply)[:160]))
    suite.record("A", "explicit-status-and-ceiling-keep-the-banner", problems,
                 detail=["CONTROL: function=status folds to the empty call whatever",
                         "params it carries; max_answer_chars alone is neutral"])

    problems = []
    for value in (7, True, [], {}):
        reply = mod.handle_forge_call({"function": value}, root, CFG)
        if "function must be a string" not in reply_text(reply):
            problems.append("function=%r: %s" % (value, reply_text(reply)[:160]))
    suite.record("A", "function-nonstring-is-refused", problems,
                 detail=["function 7 / true / [] / {} is an error-shaped refusal,",
                         "never an AttributeError and never the status banner"])


# ---------------------------------------------------------------------------
# Group B -- the alias is advertised wherever the function list is
# ---------------------------------------------------------------------------

def name_list(text, lead, stop):
    """The comma-separated names between `lead` and `stop`, as a list.

    Parsed to ELEMENTS on purpose.  Every one of these texts already said
    "status" before the alias existed -- as the phrase "or empty for status" or
    "server status" -- so a substring test passes against the old wording and
    gates nothing.  Only `status` standing as its own list item is new.
    """
    body = text.split(lead, 1)[-1] if lead in text else ""
    body = body.split(stop, 1)[0]
    return [item.strip() for item in body.split(",") if item.strip()]


def group_b(suite, mod, ws):
    root = ws.subdir("ok")
    reply = mod.handle_forge_call({"function": "definitely_not_a_function"},
                                  root, CFG)
    text = reply_text(reply)
    names = name_list(text, "Available: ", " (")
    problems = []
    if "error" not in reply:
        problems.append("an unknown function was accepted")
    if "status" not in names:
        problems.append("`status` is not an item of the Available list: %s"
                        % names)
    suite.record("B", "unknown-function-lists-status", problems,
                 detail=["Available items: %s" % names,
                         "the old list ended at `clean` and said `status` only",
                         "inside `(or empty for status)`, which is not an item",
                         "reply: %s" % text[:200]], text=text, showable=True)

    desc = mod.FORGE_CALL_TOOL["description"]
    functions_block = desc.split("Functions:\n", 1)[-1].split("\n\n", 1)[0]
    # The NAME column only: the left side of each `->`, split on `/`.  The old
    # `(empty)` row said "server status" on its RIGHT side.
    listed = [name.strip()
              for row in functions_block.splitlines() if "->" in row
              for name in row.split("->", 1)[0].split("/")]
    suite.record("B", "description-lists-status",
                 [] if "status" in listed else
                 ["`status` is not in the Functions block's name column: %s"
                  % listed],
                 detail=["the block the model reads to pick a function name",
                         "name column: %s" % listed],
                 text=functions_block, showable=True)

    schema = (mod.FORGE_CALL_TOOL["inputSchema"]["properties"]["function"]
              ["description"])
    items = name_list(schema, "Function name: ", ". ")
    suite.record("B", "schema-function-lists-status",
                 [] if "status" in items else
                 ["`status` is not an item of inputSchema.function's list: %s"
                  % items],
                 detail=["items: %s" % items,
                         "the old list's last item was `or empty for status`",
                         "schema: %s" % schema], text=schema)

    # The closing one-liner is the other place the empty call is described.
    call_line = next((ln for ln in desc.splitlines()
                      if ln.startswith("Call without 'function'")), "")
    suite.record("B", "call-line-names-function-status",
                 [] if 'function="status"' in call_line else
                 ["the `Call without 'function'` line does not name "
                  "function=\"status\": %r" % (call_line or "<line missing>")],
                 detail=["the old line was `Call without 'function' for "
                         "status.` -- no spelling a caller could pass",
                         "line: %s" % call_line], text=call_line)


# ---------------------------------------------------------------------------
# Groups D-F -- a run that cannot report a silent green
# ---------------------------------------------------------------------------
#
# Each fixture command writes what it saw into a file in its cwd, so a case
# reads the EFFECT, not the reply: a reply can say SUCCESS over a command that
# ran with an empty argument, and only the file proves which value arrived (or
# that the command never ran at all).

YAML_ENV = (
    "version: 1\n"
    "build:\n"
    "  dflt:\n"
    "    commands:\n"
    "      - \"printf '%s|%s' \\\"${env.BV}\\\" \\\"$BV\\\" > out_dflt.txt\"\n"
    "    env_schema:\n"
    "      BV:\n"
    "        default: \"from-default\"\n"
    "  req:\n"
    "    commands:\n"
    "      - \"touch ran_req.txt\"\n"
    "    env_schema:\n"
    "      NEED:\n"
    "        description: \"must be supplied\"\n"
    "        required: true\n"
    "  pre:\n"
    "    commands:\n"
    "      - \"printf '%s' \\\"${env.PV}\\\" > out_pre.txt\"\n"
    "    env_schema:\n"
    "      PV:\n"
    "        default: \"pre-default\"\n"
    "test:\n"
    "  t:\n"
    "    requires: [pre]\n"
    "    commands:\n"
    "      - \"touch ran_t.txt\"\n"
    "clean:\n"
    "  c:\n"
    "    commands:\n"
    "      - \"printf '%s' \\\"$CV\\\" > out_clean.txt\"\n"
    "    env_schema:\n"
    "      CV:\n"
    "        default: \"clean-default\"\n"
)

YAML_UNDEF = (
    "version: 1\n"
    "configuration:\n"
    "  env:\n"
    "    GV: \"g\"\n"
    "build:\n"
    "  undef:\n"
    "    commands:\n"
    "      - \"touch ran_undef.txt\"\n"
    "      - \"printf '[%s]' \\\"${env.NOPE}\\\" > out_undef.txt\"\n"
    "  after:\n"
    "    commands:\n"
    "      - \"touch ran_after.txt\"\n"
    "  opt:\n"
    "    commands:\n"
    "      - \"printf '[%s]' \\\"${env.OPTV}\\\" > out_opt.txt\"\n"
    "    env_schema:\n"
    "      OPTV: \"declared, no default, not required\"\n"
    "  glob:\n"
    "    commands:\n"
    "      - \"printf '[%s]' \\\"${env.GV}\\\" > out_glob.txt\"\n"
    "  callenv:\n"
    "    commands:\n"
    "      - \"printf '[%s]' \\\"${env.CE}\\\" > out_callenv.txt\"\n"
    "  bogus:\n"
    "    commands:\n"
    "      - \"printf '[%s]' \\\"${bogus}\\\" > out_bogus.txt\"\n"
    "test:\n"
    "  tundef:\n"
    "    commands:\n"
    "      - \"touch ran_tundef.txt\"\n"
    "      - \"printf '[%s]' \\\"${env.TNOPE}\\\" > out_tundef.txt\"\n"
)

YAML_CWD = (
    "version: 1\n"
    "build:\n"
    "  where:\n"
    "    commands:\n"
    "      - \"touch ran_where.txt\"\n"
    "test:\n"
    "  twhere:\n"
    "    requires: [where]\n"
    "    commands:\n"
    "      - \"touch ran_twhere.txt\"\n"
)

YAML_CWD_SETTINGS = (
    "version: 1\n"
    "configuration:\n"
    "  settings:\n"
    "    cwd: wt\n"
    "build:\n"
    "  where:\n"
    "    commands:\n"
    "      - \"touch ran_where.txt\"\n"
)

# A worktree's own descriptor: never read by the forge under test, it exists
# only so the cwd walk can find it.
YAML_FOREIGN = (
    "version: 1\n"
    "build:\n"
    "  where:\n"
    "    commands:\n"
    "      - \"true\"\n"
)


def read_file(path):
    """The file's text, or None when it does not exist."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def group_d(suite, mod, ws):
    """env_schema applies to build and clean targets exactly as to test ones."""
    root = ws.subdir("envd")
    ws.write_text(os.path.join("envd", CFG), YAML_ENV)

    reply = mod.handle_forge_call(
        {"function": "build", "params": {"targets": ["dflt"]}}, root, CFG)
    got = read_file(os.path.join(root, "out_dflt.txt"))
    suite.record("D", "build-default-reaches-command-and-env",
                 [] if got == "from-default|from-default" else
                 ["${env.BV}|$BV on a BUILD target was %r, want "
                  "'from-default|from-default'" % got],
                 detail=["the env_schema default must reach both the "
                         "interpolated command and the child's environment",
                         "reply: %s" % reply_text(reply)[:200]],
                 text=reply_text(reply), showable=True)

    reply = mod.handle_forge_call(
        {"function": "build", "params": {"targets": ["req"]}}, root, CFG)
    text = reply_text(reply)
    ran = os.path.exists(os.path.join(root, "ran_req.txt"))
    problems = []
    if ran:
        problems.append("a build target with a required env var missing RAN")
    if "NEED" not in text or "ERROR" not in text:
        problems.append("the reply does not name NEED as an ERROR: %s"
                        % text[:200])
    suite.record("D", "build-required-missing-is-an-error", problems,
                 detail=["required: true and supplied by no layer: the target "
                         "is not run, and the reply names the variable"],
                 text=text, showable=True)

    reply = mod.handle_forge_call(
        {"function": "build",
         "params": {"targets": ["req"], "env": {"NEED": "yes"}}}, root, CFG)
    ran = os.path.exists(os.path.join(root, "ran_req.txt"))
    suite.record("D", "control-build-required-supplied-runs",
                 [] if ran else
                 ["NEED supplied by params.env and the target still did not "
                  "run: %s" % reply_text(reply)[:200]],
                 detail=["CONTROL: the same target with NEED supplied runs"])

    reply = mod.handle_forge_call(
        {"function": "build",
         "params": {"targets": ["dflt"], "env": {"ZZ_UNDECLARED": "1"}}},
        root, CFG)
    text = reply_text(reply)
    suite.record("D", "build-undeclared-call-env-warns",
                 [] if "passed but not declared in env_schema" in text else
                 ["no undeclared-env warning on a build target that has an "
                  "env_schema: %s" % text[:200]],
                 detail=["the call-env warning a test target already gives"],
                 text=text, showable=True)

    reply = mod.handle_forge_call(
        {"function": "test", "params": {"targets": ["t"]}}, root, CFG)
    got = read_file(os.path.join(root, "out_pre.txt"))
    suite.record("D", "prerequisite-gets-its-own-default",
                 [] if got == "pre-default" else
                 ["the requires: prerequisite saw ${env.PV} = %r, want "
                  "'pre-default'" % got],
                 detail=["a build target run through a test's requires: is "
                         "resolved against its OWN env_schema",
                         "reply: %s" % reply_text(reply)[:200]],
                 text=reply_text(reply), showable=True)

    reply = mod.handle_forge_call(
        {"function": "clean", "params": {"targets": ["c"]}}, root, CFG)
    got = read_file(os.path.join(root, "out_clean.txt"))
    suite.record("D", "clean-default-reaches-env",
                 [] if got == "clean-default" else
                 ["$CV on a CLEAN target was %r, want 'clean-default'" % got],
                 detail=["reply: %s" % reply_text(reply)[:200]],
                 text=reply_text(reply), showable=True)


def group_e(suite, mod, ws):
    """An undefined ${env.X} is an error, never a silent empty string."""
    root = ws.subdir("envu")
    ws.write_text(os.path.join("envu", CFG), YAML_UNDEF)

    reply = mod.handle_forge_call(
        {"function": "build", "params": {"targets": ["undef", "after"]}},
        root, CFG)
    text = reply_text(reply)
    problems = []
    for marker in ("ran_undef.txt", "out_undef.txt"):
        if os.path.exists(os.path.join(root, marker)):
            problems.append("%s exists: a command of the target RAN" % marker)
    if os.path.exists(os.path.join(root, "ran_after.txt")):
        problems.append("the next target ran: the error did not fail the call")
    if "NOPE" not in text or "undef" not in text or "ERROR" not in text:
        problems.append("the reply does not name NOPE and target undef as an "
                        "ERROR: %s" % text[:200])
    suite.record("E", "undefined-env-ref-is-refused", problems,
                 detail=["the reference sits in the SECOND command; the first "
                         "command's marker proves the check precedes every "
                         "command of the target, the next target's marker that "
                         "fail-fast saw the error"],
                 text=text, showable=True)

    reply = mod.handle_forge_call(
        {"function": "test", "params": {"targets": ["tundef"]}}, root, CFG)
    text = reply_text(reply)
    problems = []
    if os.path.exists(os.path.join(root, "ran_tundef.txt")):
        problems.append("a test target with an undefined ${env.TNOPE} RAN")
    if "TNOPE" not in text or "ERROR" not in text:
        problems.append("the reply does not name TNOPE as an ERROR: %s"
                        % text[:200])
    suite.record("E", "undefined-env-ref-on-test-is-refused", problems,
                 text=text, showable=True)

    for cid, target, env, want, why in (
            ("declared-optional-expands-empty", "opt", None, "[]",
             "declared in env_schema, no default, not required, not supplied"),
            ("control-configuration-env-defines", "glob", None, "[g]",
             "CONTROL: configuration.env is a defining layer"),
            ("control-call-env-defines", "callenv", {"CE": "v"}, "[v]",
             "CONTROL: params.env is a defining layer"),
            ("unknown-non-env-placeholder-stays-empty", "bogus", None, "[]",
             "DECISION: only ${env.*} is made strict; an unknown ${name} "
             "outside the env namespace keeps expanding to '' (validate "
             "warns)")):
        params = {"targets": [target]}
        if env:
            params["env"] = env
        reply = mod.handle_forge_call({"function": "build", "params": params},
                                      root, CFG)
        got = read_file(os.path.join(root, "out_%s.txt" % target))
        suite.record("E", cid,
                     [] if got == want else
                     ["target %s wrote %r, want %r: %s"
                      % (target, got, want, reply_text(reply)[:200])],
                     detail=[why], text=reply_text(reply), showable=True)


def group_f(suite, mod, ws):
    """A cwd inside another forge project is refused before anything runs."""
    root = ws.subdir("cwdroot")
    ws.write_text(os.path.join("cwdroot", CFG), YAML_CWD)
    plain = ws.subdir("cwdroot", "plain")
    wt = ws.subdir("cwdroot", "wt")
    deep = ws.subdir("cwdroot", "wt", "deep")
    foreign = ws.write_text(os.path.join("cwdroot", "wt", CFG), YAML_FOREIGN)
    out_plain = ws.subdir("outside-plain")
    out_forge = ws.subdir("outside-forge")
    out_foreign = ws.write_text(os.path.join("outside-forge", CFG),
                                YAML_FOREIGN)

    def refused(cid, function, target, cwd, cwd_dir, foreign_cfg, markers,
                why):
        params = {"targets": [target]}
        if cwd is not None:
            params["cwd"] = cwd
        reply = mod.handle_forge_call({"function": function, "params": params},
                                      root, CFG)
        text = reply_text(reply)
        problems = []
        for marker in markers:
            for d in {cwd_dir, root}:
                if os.path.exists(os.path.join(d, marker)):
                    problems.append("%s exists in %s: something RAN"
                                    % (marker, d))
        if "error" not in reply:
            problems.append("the call was not refused: %s" % text[:200])
        elif (os.path.realpath(foreign_cfg) not in text
              or os.path.realpath(root) not in text):
            problems.append("the refusal does not name %s and the served root: "
                            "%s" % (foreign_cfg, text[:240]))
        suite.record("F", cid, problems, detail=[why], text=text,
                     showable=True)

    refused("worktree-cwd-is-refused", "build", "where", "wt", wt, foreign,
            ["ran_where.txt"],
            "params.cwd names a subdirectory with its own %s" % CFG)
    refused("cwd-below-worktree-is-refused", "build", "where", "wt/deep", deep,
            foreign, ["ran_where.txt"],
            "the walk goes UP from cwd to (excluding) the root")
    refused("prerequisite-not-run-under-refused-cwd", "test", "twhere", wt, wt,
            foreign, ["ran_where.txt", "ran_twhere.txt"],
            "absolute cwd; the refusal comes before the requires: build")
    refused("outside-root-with-own-config-is-refused", "build", "where",
            out_forge, out_forge, out_foreign, ["ran_where.txt"],
            "a cwd outside the root that is itself a forge project")

    for cid, cwd, cwd_dir, why in (
            ("control-plain-subdir-runs", "plain", plain,
             "CONTROL: a subdirectory with no descriptor of its own runs"),
            ("control-root-cwd-runs", None, root,
             "CONTROL: the root's own descriptor is not foreign"),
            ("outside-root-without-config-runs", out_plain, out_plain,
             "DECISION: a cwd outside the root with no descriptor in it or "
             "above it stays allowed")):
        params = {"targets": ["where"]}
        if cwd is not None:
            params["cwd"] = cwd
        reply = mod.handle_forge_call({"function": "build", "params": params},
                                      root, CFG)
        ran = os.path.exists(os.path.join(cwd_dir, "ran_where.txt"))
        suite.record("F", cid,
                     [] if ran and "error" not in reply else
                     ["did not run in %s: %s" % (cwd_dir,
                                                 reply_text(reply)[:200])],
                     detail=[why], text=reply_text(reply), showable=True)

    # settings.cwd is the other spelling of the same cwd.
    root2 = ws.subdir("cwdroot2")
    ws.write_text(os.path.join("cwdroot2", CFG), YAML_CWD_SETTINGS)
    wt2 = ws.subdir("cwdroot2", "wt")
    foreign2 = ws.write_text(os.path.join("cwdroot2", "wt", CFG), YAML_FOREIGN)
    reply = mod.handle_forge_call(
        {"function": "build", "params": {"targets": ["where"]}}, root2, CFG)
    text = reply_text(reply)
    problems = []
    if os.path.exists(os.path.join(wt2, "ran_where.txt")):
        problems.append("ran_where.txt exists: settings.cwd ran in the worktree")
    if "error" not in reply or os.path.realpath(foreign2) not in text:
        problems.append("settings.cwd into a worktree was not refused naming "
                        "%s: %s" % (foreign2, text[:200]))
    suite.record("F", "settings-cwd-worktree-is-refused", problems,
                 detail=["configuration.settings.cwd: wt"], text=text,
                 showable=True)


# ---------------------------------------------------------------------------
# Group C -- hygiene
# ---------------------------------------------------------------------------

def group_c(suite, before, pyc_before):
    after = H.repo_tree()
    new = sorted(after - before)
    suite.record("C", "no-new-repo-paths",
                 [] if not new else
                 ["this suite wrote into the repo tree: %s" % new[:12]],
                 detail=["%d path(s) before, %d after" % (len(before),
                                                          len(after))])
    # A delta, not the absolute form: `tests/test_purity_lsp.py:_pyc_problems`
    # is where zero is asserted outright.
    pyc_after = H.pycache_snapshot()
    changed = sorted(p for p in pyc_after
                     if pyc_before.get(p) != pyc_after[p])
    suite.record("C", "no-new-bytecode",
                 [] if not changed else
                 ["this run wrote or touched bytecode: %s" % changed[:6]],
                 detail=["%d .pyc before, %d after" % (len(pyc_before),
                                                        len(pyc_after))])


# ---------------------------------------------------------------------------

def run(opts=None):
    """Import the server module, drive the dispatcher, return the Suite."""
    opts = opts or H.Options()
    suite = H.Suite(NAME,
                    title="forge_call dispatch: `status` is the empty call on "
                          "all four of its paths, and is advertised wherever "
                          "the function list is; a run cannot report a "
                          "silent green",
                    opts=opts, mode="stream", group_width=3, cid_width=36)

    before = H.repo_tree()
    pyc_before = H.pycache_snapshot()
    mod = H.load_module_from_path("mcp_forge_dispatch", SERVER)

    with H.TempWorkspace("ph-forge-dispatch-", keep=opts.keep) as ws:
        suite.note("      server  : %s" % SERVER)
        suite.note("      fixture : %s" % ws.path)
        group_a(suite, mod, ws)
        group_b(suite, mod, ws)
        group_d(suite, mod, ws)
        group_e(suite, mod, ws)
        group_f(suite, mod, ws)

    group_c(suite, before, pyc_before)
    suite.print_summary()
    return suite


def main(argv=None):
    opts = H.parse_options(argv)
    if opts.help:
        print(__doc__)
        return 0
    return run(opts).exit_code


if __name__ == "__main__":
    sys.exit(main())
