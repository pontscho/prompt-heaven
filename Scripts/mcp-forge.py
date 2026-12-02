#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""MCP-Forge: Build and test orchestration MCP server.

Single-tool dispatcher pattern: exposes one MCP tool (forge_call) that routes
to internal handler functions via the 'function' parameter.

Reads project-forge.yaml (custom minimal YAML subset, see PARSER section).
Requires only Python 3.9+ stdlib modules.

Usage:
  python3 mcp-forge.py --project-root <path>
                       [--config <yaml-path>]    # default: project-forge.yaml
                       [--debug]
                       [--log-file <path>]       # implies --debug

  --project-root  Required. Project root containing project-forge.yaml.
                  A call may move to a git worktree of it,
                  <root>/.claude/worktrees/<name>, with params.project_root.
  --config        Override the YAML descriptor (path is relative to
                  --project-root, or absolute; an absolute one refuses
                  params.project_root).
"""

import argparse
import asyncio
import contextvars
import difflib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple, Union

log = logging.getLogger("mcp-forge")


# Every peer-chosen method, id, tool name or argument key reaches a log line
# through _log_value: a line break in one would forge a line (CWE-117, R-0070).
# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_logging.py :: _LOG_VALUE_WIDTH, _LOG_KEYS_SHOWN, _log_value
_LOG_VALUE_WIDTH = 80


_LOG_KEYS_SHOWN = 16


def _log_value(value: Any) -> str:
	"""A peer-chosen STRUCTURAL value as a log line may carry it (CWE-117).

	For a method, an id, a tool name or the argument keys. A str is cut to
	_LOG_VALUE_WIDTH characters before repr(), so every control character is
	escaped, then capped at 4 * _LOG_VALUE_WIDTH; "..." follows whenever
	either cut happened. An int or None as itself (a huge int as its bit
	length); a list of keys item by item, at most _LOG_KEYS_SHOWN, one level
	deep; anything else as its type name. Never handed a payload VALUE (ADR
	0011). `Scripts/_mcp_logging.py` says why the block is here.
	"""
	if isinstance(value, str):
		cut = len(value) > _LOG_VALUE_WIDTH
		r = repr(value[:_LOG_VALUE_WIDTH] if cut else value)
		text = r[:4 * _LOG_VALUE_WIDTH]
		return text + "..." if (cut or len(r) > 4 * _LOG_VALUE_WIDTH) else text
	if value is None or isinstance(value, bool):
		return str(value)
	if isinstance(value, int):
		return str(value) if value.bit_length() <= 64 else "int(%d bits)" % value.bit_length()
	if isinstance(value, list):
		shown = [type(item).__name__ if isinstance(item, list) else _log_value(item) for item in value[:_LOG_KEYS_SHOWN]]
		if len(value) > _LOG_KEYS_SHOWN:
			shown.append("+%d more" % (len(value) - _LOG_KEYS_SHOWN))
		return "[" + ", ".join(shown) + "]"
	return type(value).__name__
# END GENERATED: 65c755395293


# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_logging.py :: _configure_logging
def _configure_logging(debug, log_file):
	"""DEBUG to *log_file* (mode 0600) or to stderr, else WARNING. Never stdout.

	Either flag enables DEBUG: `--log-file` does not redirect the log, it turns
	it on. A symlink at the path, or anything but a regular file this euid
	owns, is refused with OSError (CWE-59). `Scripts/_mcp_logging.py` carries
	the rest -- why the 0600 pair needs both calls, and what stays out.
	"""
	import stat
	level = logging.DEBUG if (debug or log_file) else logging.WARNING
	handlers = []
	if log_file:
		fd = os.open(log_file, os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
		st = os.fstat(fd)
		if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid():
			os.close(fd)
			raise OSError("--log-file: not a regular file owned by this user")
		os.fchmod(fd, 0o600)
		handlers.append(logging.StreamHandler(os.fdopen(fd, "a")))
	else:
		handlers.append(logging.StreamHandler(sys.stderr))
	fmt = "%(asctime)s %(name)s %(levelname)s %(message)s"
	logging.basicConfig(level=level, format=fmt, handlers=handlers)
# END GENERATED: a8685c92616f


# ===========================================================================
# Constants and parameter aliases
# ===========================================================================
PARAM_ALIASES = {
	"t": "targets",
	"e": "env",
	"f": "filter",
	"j": "ncpu",
	"ab": "auto_build",
	"k": "kind",
	"type": "kind",
	"name": "target",
	"file": "path",
	"timeout_sec": "timeout",
}

FILTER_ALIASES = {
	"pattern": "grep",
	"regex": "grep",
	"context": "grep_context",
	"invert": "invert_grep",
}

# Truly destructive patterns only. YAML clean targets need `rm -rf build`,
# so we don't blanket-ban rm; we only block root-level deletes and similar.
DANGEROUS_PATTERNS = [
	r'\brm\s+-[a-zA-Z]*r[a-zA-Z]*\s+/(?:\s|$|\*)',
	r'\bsudo\b',
	r'\bmkfs\b',
	r'\bdd\s+if=',
	r'\b:\(\)\s*\{',
	r'>\s*/dev/sd',
	r'\bshred\b',
	r'\bfdisk\b',
	r'\bparted\b',
	r'\bcurl\b.*\|\s*sh',
	r'\bwget\b.*\|\s*sh',
	r'\breboot\b',
	r'\bshutdown\b',
	r'\binit\s+[0-6]\b',
]

_DANGEROUS_RE = re.compile('|'.join(DANGEROUS_PATTERNS), re.IGNORECASE)

MAX_OUTPUT_BYTES = 50 * 1024 * 1024  # 50 MB cap per command

# The REPLY ceiling -- not MAX_OUTPUT_BYTES above, which bounds one command's
# captured bytes and never the answer. Deliberately NOT the fleet's 24000, and
# it does not take that shared block -- the block renders the reader together
# with its own 24000, so adopting it would adopt the value. What a build or test
# call returns is a VERBATIM subprocess transcript this server did not compose:
# the filter narrows it, but every line that survives is the tool's own. The
# recovery the 24000 class relies on -- ask again, narrower -- is not available
# from the answer, because asking again means RUNNING the build again: minutes
# of work, and a second test run is a new measurement (a flaky case, a changed
# tree), not the remainder of the first one. The three payload classes are
# ratified in ADR 0013; the cut is `_cap_text`, applied in `_handle_tool_call`.
# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_paging.py :: DEFAULT_MAX_CHARS
DEFAULT_MAX_CHARS = 100_000
# END GENERATED: 4a4d02ccb7a4

TOP_LEVEL_KEYS = {"version", "configuration", "build", "test", "clean"}
TARGET_KINDS = ("build", "test", "clean")


# ===========================================================================
# YAML Subset Parser
#
# Supports:
#   - Block mappings (key: value, with nested indented children)
#   - Block sequences (- item) of scalar items
#   - Flow sequences [a, b, c] (scalars only, no nesting)
#   - Flow mappings {k: v, k: v} (scalar -> scalar, no nesting)
#   - Block scalars | (literal) and > (folded), default chomping
#   - Scalars: bare, double-quoted, single-quoted, int, bool, null
#   - Comments: # to end-of-line (outside quoted strings)
#   - Indent: 2 spaces, 4 spaces, or single tab (consistent within file)
#
# Not supported (parse error):
#   - Mixed tab/space indent
#   - Anchors/aliases, document separators, tags, merge keys
#   - Nested flow style
#   - Chomping indicators (|-, |+, >-, >+) or explicit indent (|2)
#   - Block sequences of mappings (- key: value)
# ===========================================================================

class YAMLParseError(Exception):
	"""YAML subset parse error with line/column."""

	def __init__(self, line: int, col: int, msg: str):
		super().__init__(f"parse error at line {line}, col {col}: {msg}")
		self.line = line
		self.col = col
		self.msg = msg


class YAMLParser:
	"""Recursive-descent parser for the project-forge YAML subset."""

	def __init__(self, text: str):
		# Normalise line endings, strip BOM
		if text.startswith('\ufeff'):
			text = text[1:]
		text = text.replace('\r\n', '\n').replace('\r', '\n')
		self.lines = text.split('\n')
		self.idx = 0
		self.indent_unit: Optional[str] = None  # "  ", "    ", or "\t"
		self.indent_is_tab = False

	def parse(self) -> Any:
		self._skip_blank_and_comment()
		if self.idx >= len(self.lines):
			return {}
		# Top-level must be a mapping for project-forge.yaml
		return self._parse_mapping(0)

	# ---- low-level helpers --------------------------------------------------

	def _line_no(self) -> int:
		return self.idx + 1

	def _peek(self) -> Optional[str]:
		if self.idx >= len(self.lines):
			return None
		return self.lines[self.idx]

	def _consume(self) -> None:
		self.idx += 1

	def _skip_blank_and_comment(self) -> None:
		while self.idx < len(self.lines):
			line = self.lines[self.idx]
			stripped = line.strip()
			if not stripped or stripped.startswith('#'):
				self.idx += 1
			else:
				break

	def _measure_indent(self, line: str) -> Tuple[int, str]:
		for i, c in enumerate(line):
			if c not in (' ', '\t'):
				return i, line[:i]
		return len(line), line

	def _set_indent_unit(self, indent_str: str) -> None:
		if self.indent_unit is not None or not indent_str:
			return
		if '\t' in indent_str and ' ' in indent_str:
			raise YAMLParseError(self._line_no(), 1, "mixed tabs and spaces in indent")
		if indent_str.startswith('\t'):
			self.indent_unit = '\t'
			self.indent_is_tab = True
		else:
			if len(indent_str) not in (2, 4):
				raise YAMLParseError(self._line_no(), 1,
					f"indent unit must be 2 or 4 spaces (got {len(indent_str)})")
			self.indent_unit = indent_str
			self.indent_is_tab = False

	def _level_of(self, indent_str: str) -> int:
		if not indent_str:
			return 0
		if self.indent_unit is None:
			self._set_indent_unit(indent_str)
		if self.indent_is_tab:
			if not all(c == '\t' for c in indent_str):
				raise YAMLParseError(self._line_no(), 1,
					"expected tab indent, found spaces or mix")
			return len(indent_str)
		if not all(c == ' ' for c in indent_str):
			raise YAMLParseError(self._line_no(), 1,
				"expected space indent, found tabs or mix")
		unit_len = len(self.indent_unit)  # type: ignore[arg-type]
		if len(indent_str) % unit_len != 0:
			raise YAMLParseError(self._line_no(), 1,
				f"indent width {len(indent_str)} is not a multiple of {unit_len}")
		return len(indent_str) // unit_len

	def _strip_trailing_comment(self, content: str) -> str:
		"""Strip a trailing `# comment`, respecting quoted strings."""
		in_single = False
		in_double = False
		i = 0
		while i < len(content):
			c = content[i]
			if c == '\\' and in_double and i + 1 < len(content):
				i += 2
				continue
			if c == "'" and not in_double:
				in_single = not in_single
			elif c == '"' and not in_single:
				in_double = not in_double
			elif c == '#' and not in_single and not in_double:
				if i == 0 or content[i - 1].isspace():
					return content[:i].rstrip()
			i += 1
		return content.rstrip()

	# ---- block mapping -----------------------------------------------------

	def _parse_mapping(self, expected_level: int) -> Dict[str, Any]:
		result: Dict[str, Any] = {}
		while True:
			self._skip_blank_and_comment()
			line = self._peek()
			if line is None:
				break
			indent_count, indent_str = self._measure_indent(line)
			level = self._level_of(indent_str)
			if level < expected_level:
				break
			if level > expected_level:
				raise YAMLParseError(self._line_no(), indent_count + 1,
					f"unexpected indent level {level}, expected {expected_level}")
			content = self._strip_trailing_comment(line[indent_count:])
			if not content:
				self._consume()
				continue
			if content.startswith('-') and (len(content) == 1 or content[1] == ' '):
				raise YAMLParseError(self._line_no(), indent_count + 1,
					"expected mapping key, got sequence item ('-')")
			key, value_inline = self._split_mapping_line(content, indent_count)
			if key in result:
				raise YAMLParseError(self._line_no(), indent_count + 1,
					f"duplicate mapping key '{key}'")
			self._consume()
			value = self._parse_value(value_inline, expected_level + 1)
			result[key] = value
		return result

	def _split_mapping_line(self, content: str, indent_count: int) -> Tuple[str, str]:
		"""Split `key: value` honouring quoted keys."""
		if content.startswith('"') or content.startswith("'"):
			# Quoted key
			quote = content[0]
			end = 1
			while end < len(content):
				if content[end] == '\\' and quote == '"' and end + 1 < len(content):
					end += 2
					continue
				if content[end] == quote:
					break
				end += 1
			if end >= len(content) or content[end] != quote:
				raise YAMLParseError(self._line_no(), indent_count + 1,
					"unterminated quoted key")
			key_raw = content[:end + 1]
			rest = content[end + 1:].lstrip()
			if not rest.startswith(':'):
				raise YAMLParseError(self._line_no(), indent_count + 1,
					"expected ':' after quoted mapping key")
			value_inline = rest[1:].strip()
			key = self._unquote(key_raw, indent_count + 1)
			return key, value_inline
		# Bare key: find first ':' followed by space or end-of-line
		for i, c in enumerate(content):
			if c == ':' and (i + 1 == len(content) or content[i + 1] in (' ', '\t')):
				key = content[:i].strip()
				value_inline = content[i + 1:].strip()
				if not key:
					raise YAMLParseError(self._line_no(), indent_count + 1,
						"empty mapping key")
				return key, value_inline
			if c == ':' and i + 1 == len(content):
				key = content[:i].strip()
				return key, ""
		# No colon found
		raise YAMLParseError(self._line_no(), indent_count + 1,
			f"expected ':' in mapping line, got {content!r}")

	# ---- value dispatch ----------------------------------------------------

	def _parse_value(self, inline: str, child_level: int) -> Any:
		if not inline:
			# Look at next non-blank line
			self._skip_blank_and_comment()
			line = self._peek()
			if line is None:
				return None
			indent_count, indent_str = self._measure_indent(line)
			level = self._level_of(indent_str)
			if level < child_level:
				return None
			if level > child_level:
				raise YAMLParseError(self._line_no(), indent_count + 1,
					f"unexpected indent level {level}, expected {child_level}")
			content = self._strip_trailing_comment(line[indent_count:])
			if content.startswith('-') and (len(content) == 1 or content[1] == ' '):
				return self._parse_sequence(child_level)
			return self._parse_mapping(child_level)
		if inline == '|' or inline == '>':
			return self._parse_block_scalar(inline, child_level)
		if inline[0] in ('|', '>') and len(inline) > 1:
			raise YAMLParseError(self._line_no(), 1,
				"block scalar chomping/indent indicators are not supported")
		if inline.startswith('['):
			return self._parse_flow_sequence(inline)
		if inline.startswith('{'):
			return self._parse_flow_mapping(inline)
		return self._parse_plain_scalar(inline)

	# ---- block sequence ----------------------------------------------------

	def _parse_sequence(self, expected_level: int) -> List[Any]:
		result: List[Any] = []
		while True:
			self._skip_blank_and_comment()
			line = self._peek()
			if line is None:
				break
			indent_count, indent_str = self._measure_indent(line)
			level = self._level_of(indent_str)
			if level < expected_level:
				break
			if level > expected_level:
				raise YAMLParseError(self._line_no(), indent_count + 1,
					f"unexpected indent in sequence at level {level}")
			content = self._strip_trailing_comment(line[indent_count:])
			if not (content.startswith('-') and (len(content) == 1 or content[1] == ' ')):
				break
			if content == '-':
				item_inline = ""
			else:
				item_inline = content[2:].strip()
			self._consume()
			if not item_inline:
				# Nested value on subsequent lines — only block scalar variant supported
				# (project-forge.yaml never needs sequence-of-mappings)
				self._skip_blank_and_comment()
				next_line = self._peek()
				if next_line is None:
					result.append(None)
					continue
				next_count, next_indent = self._measure_indent(next_line)
				next_level = self._level_of(next_indent)
				if next_level <= expected_level:
					result.append(None)
					continue
				raise YAMLParseError(self._line_no(), next_count + 1,
					"empty '-' item with nested content is not supported "
					"(use '- |' for block scalar or inline value)")
			if item_inline == '|' or item_inline == '>':
				value = self._parse_block_scalar(item_inline, expected_level + 1)
			elif item_inline[0] in ('|', '>') and len(item_inline) > 1:
				raise YAMLParseError(self._line_no(), indent_count + 1,
					"block scalar chomping/indent indicators are not supported")
			elif item_inline.startswith('['):
				value = self._parse_flow_sequence(item_inline)
			elif item_inline.startswith('{'):
				value = self._parse_flow_mapping(item_inline)
			else:
				value = self._parse_plain_scalar(item_inline)
			result.append(value)
		return result

	# ---- block scalar (| literal, > folded) --------------------------------

	def _parse_block_scalar(self, style: str, min_level: int) -> str:
		"""Parse '|' literal or '>' folded block scalar with default chomping."""
		content_lines: List[str] = []
		content_indent: Optional[int] = None
		while self.idx < len(self.lines):
			line = self.lines[self.idx]
			if not line.strip():
				content_lines.append("")
				self.idx += 1
				continue
			count, indent_str = self._measure_indent(line)
			level = self._level_of(indent_str)
			if level < min_level:
				break
			# Establish content indent on first content line
			if content_indent is None:
				content_indent = count
			if count < content_indent:
				break
			content_lines.append(line[content_indent:])
			self.idx += 1
		# Trim trailing blank lines
		while content_lines and not content_lines[-1].strip():
			content_lines.pop()
		if style == '|':
			# Literal: join with newlines (no trailing newline — default chomping = strip)
			return "\n".join(content_lines)
		# Folded: blank line = newline; consecutive non-blank lines joined with space
		folded: List[str] = []
		buf: List[str] = []
		for cl in content_lines:
			if not cl.strip():
				if buf:
					folded.append(" ".join(buf))
					buf = []
				folded.append("")
			else:
				buf.append(cl.strip())
		if buf:
			folded.append(" ".join(buf))
		return "\n".join(folded)

	# ---- flow style --------------------------------------------------------

	def _parse_flow_sequence(self, text: str) -> List[Any]:
		if not text.startswith('['):
			raise YAMLParseError(self._line_no(), 1, "expected '[' in flow sequence")
		if not text.endswith(']'):
			raise YAMLParseError(self._line_no(), len(text),
				"flow sequence must end on same line with ']'")
		inner = text[1:-1].strip()
		if not inner:
			return []
		parts = self._split_flow(inner)
		result = []
		for p in parts:
			p = p.strip()
			if p.startswith('[') or p.startswith('{'):
				raise YAMLParseError(self._line_no(), 1,
					"nested flow style is not supported")
			result.append(self._parse_plain_scalar(p))
		return result

	def _parse_flow_mapping(self, text: str) -> Dict[str, Any]:
		if not text.startswith('{'):
			raise YAMLParseError(self._line_no(), 1, "expected '{' in flow mapping")
		if not text.endswith('}'):
			raise YAMLParseError(self._line_no(), len(text),
				"flow mapping must end on same line with '}'")
		inner = text[1:-1].strip()
		if not inner:
			return {}
		parts = self._split_flow(inner)
		result: Dict[str, Any] = {}
		for p in parts:
			p = p.strip()
			if not p:
				continue
			# Find ':' outside quotes
			key_end = self._find_flow_colon(p)
			if key_end < 0:
				raise YAMLParseError(self._line_no(), 1,
					f"expected ':' in flow mapping entry: {p!r}")
			key_raw = p[:key_end].strip()
			val_raw = p[key_end + 1:].strip()
			if val_raw.startswith('[') or val_raw.startswith('{'):
				raise YAMLParseError(self._line_no(), 1,
					"nested flow style is not supported")
			key = self._unquote(key_raw, 1) if (key_raw.startswith('"') or
			                                    key_raw.startswith("'")) else key_raw
			if key in result:
				raise YAMLParseError(self._line_no(), 1,
					f"duplicate key in flow mapping: {key!r}")
			result[key] = self._parse_plain_scalar(val_raw)
		return result

	def _split_flow(self, inner: str) -> List[str]:
		"""Split a flow content string by top-level commas, respecting quotes."""
		parts: List[str] = []
		buf: List[str] = []
		in_single = False
		in_double = False
		i = 0
		while i < len(inner):
			c = inner[i]
			if c == '\\' and in_double and i + 1 < len(inner):
				buf.append(c)
				buf.append(inner[i + 1])
				i += 2
				continue
			if c == "'" and not in_double:
				in_single = not in_single
			elif c == '"' and not in_single:
				in_double = not in_double
			elif c == ',' and not in_single and not in_double:
				parts.append("".join(buf))
				buf = []
				i += 1
				continue
			buf.append(c)
			i += 1
		if in_single or in_double:
			raise YAMLParseError(self._line_no(), 1, "unterminated quote in flow style")
		parts.append("".join(buf))
		return parts

	def _find_flow_colon(self, s: str) -> int:
		in_single = False
		in_double = False
		i = 0
		while i < len(s):
			c = s[i]
			if c == '\\' and in_double and i + 1 < len(s):
				i += 2
				continue
			if c == "'" and not in_double:
				in_single = not in_single
			elif c == '"' and not in_single:
				in_double = not in_double
			elif c == ':' and not in_single and not in_double:
				return i
			i += 1
		return -1

	# ---- plain scalar ------------------------------------------------------

	def _parse_plain_scalar(self, text: str) -> Any:
		text = text.strip()
		if not text:
			return None
		if text == 'null' or text == '~':
			return None
		if text == 'true':
			return True
		if text == 'false':
			return False
		if text.startswith('"') or text.startswith("'"):
			return self._unquote(text, 1)
		# Integer?
		if re.fullmatch(r'-?\d+', text):
			try:
				return int(text)
			except ValueError:
				pass
		# Reject reserved YAML 1.1 booleans that we don't allow
		if text.lower() in ('yes', 'no', 'on', 'off', 'true', 'false') and text not in ('true', 'false'):
			raise YAMLParseError(self._line_no(), 1,
				f"only lowercase 'true'/'false' booleans are supported (got {text!r})")
		return text

	def _unquote(self, text: str, col: int) -> str:
		if text.startswith('"'):
			if not text.endswith('"') or len(text) < 2:
				raise YAMLParseError(self._line_no(), col, "unterminated double-quoted string")
			inner = text[1:-1]
			return self._decode_double_quoted(inner, col)
		if text.startswith("'"):
			if not text.endswith("'") or len(text) < 2:
				raise YAMLParseError(self._line_no(), col, "unterminated single-quoted string")
			inner = text[1:-1]
			return inner.replace("''", "'")
		return text

	def _decode_double_quoted(self, inner: str, col: int) -> str:
		out: List[str] = []
		i = 0
		while i < len(inner):
			c = inner[i]
			if c == '\\' and i + 1 < len(inner):
				nxt = inner[i + 1]
				mapping = {'n': '\n', 't': '\t', 'r': '\r', '\\': '\\', '"': '"', "'": "'", '0': '\0'}
				if nxt in mapping:
					out.append(mapping[nxt])
					i += 2
					continue
				raise YAMLParseError(self._line_no(), col,
					f"unknown escape sequence \\{nxt}")
			out.append(c)
			i += 1
		return "".join(out)


def parse_yaml(text: str) -> Dict[str, Any]:
	"""Parse the project-forge YAML subset; return top-level mapping."""
	result = YAMLParser(text).parse()
	if not isinstance(result, dict):
		raise YAMLParseError(1, 1, "top-level YAML must be a mapping")
	return result


# ===========================================================================
# Config Validator
# ===========================================================================

class ValidationIssue:
	def __init__(self, level: str, msg: str):
		self.level = level  # "error" | "warning"
		self.msg = msg

	def __str__(self) -> str:
		return f"[{self.level}] {self.msg}"


INTERP_RE = re.compile(r'\$\{([^}]+)\}')


def validate_config(cfg: Dict[str, Any]) -> List[ValidationIssue]:
	"""Validate a parsed project-forge configuration."""
	issues: List[ValidationIssue] = []

	# Top-level
	for key in cfg:
		if key not in TOP_LEVEL_KEYS:
			issues.append(ValidationIssue("warning",
				f"unknown top-level key '{key}' (allowed: {sorted(TOP_LEVEL_KEYS)})"))

	if "version" in cfg and cfg["version"] != 1:
		issues.append(ValidationIssue("warning",
			f"unsupported version {cfg['version']!r}; this server understands version 1"))

	configuration = cfg.get("configuration") or {}
	if not isinstance(configuration, dict):
		issues.append(ValidationIssue("error", "'configuration' must be a mapping"))
		configuration = {}

	settings = configuration.get("settings") or {}
	if not isinstance(settings, dict):
		issues.append(ValidationIssue("error", "'configuration.settings' must be a mapping"))
		settings = {}

	if "ncpu" in settings and not isinstance(settings["ncpu"], int):
		issues.append(ValidationIssue("error", "settings.ncpu must be an integer"))
	if "timeout" in settings and not isinstance(settings["timeout"], int):
		issues.append(ValidationIssue("error", "settings.timeout must be an integer"))

	global_env = configuration.get("env") or {}
	if not isinstance(global_env, dict):
		issues.append(ValidationIssue("error", "'configuration.env' must be a mapping"))
		global_env = {}
	for k, v in global_env.items():
		if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', k):
			issues.append(ValidationIssue("error",
				f"configuration.env key {k!r} is not a valid env name"))

	build_targets = set((cfg.get("build") or {}).keys())

	# Validate each section
	for kind in TARGET_KINDS:
		section = cfg.get(kind)
		if section is None:
			continue
		if not isinstance(section, dict):
			issues.append(ValidationIssue("error", f"'{kind}' must be a mapping"))
			continue
		for tname, tdef in section.items():
			_validate_target(kind, tname, tdef, build_targets, global_env, issues)

	# Duplicate target names across sections — warning only
	tgts_by_kind = {k: set((cfg.get(k) or {}).keys()) for k in TARGET_KINDS}
	for k1 in TARGET_KINDS:
		for k2 in TARGET_KINDS:
			if k1 >= k2:
				continue
			dupes = tgts_by_kind[k1] & tgts_by_kind[k2]
			for d in sorted(dupes):
				issues.append(ValidationIssue("warning",
					f"target '{d}' appears in both '{k1}' and '{k2}'"))

	return issues


def _validate_target(kind: str, name: str, tdef: Any,
                     build_targets: set, global_env: Dict[str, Any],
                     issues: List[ValidationIssue]) -> None:
	if not isinstance(tdef, dict):
		issues.append(ValidationIssue("error",
			f"{kind}.{name} must be a mapping"))
		return
	commands = tdef.get("commands")
	if not commands:
		issues.append(ValidationIssue("error",
			f"{kind}.{name} has no commands"))
	elif not isinstance(commands, list):
		issues.append(ValidationIssue("error",
			f"{kind}.{name}.commands must be a list"))
	else:
		for i, c in enumerate(commands):
			if not isinstance(c, str):
				issues.append(ValidationIssue("error",
					f"{kind}.{name}.commands[{i}] must be a string"))

	requires = tdef.get("requires")
	if requires is not None:
		if not isinstance(requires, list):
			issues.append(ValidationIssue("error",
				f"{kind}.{name}.requires must be a list"))
		else:
			for r in requires:
				if not isinstance(r, str):
					issues.append(ValidationIssue("error",
						f"{kind}.{name}.requires items must be strings"))
				elif r not in build_targets:
					issues.append(ValidationIssue("error",
						f"{kind}.{name}.requires references unknown build target '{r}'"))

	filt = tdef.get("filter")
	if filt is not None:
		if not isinstance(filt, dict):
			issues.append(ValidationIssue("error",
				f"{kind}.{name}.filter must be a mapping"))

	timeout = tdef.get("timeout")
	if timeout is not None and not isinstance(timeout, int):
		issues.append(ValidationIssue("error",
			f"{kind}.{name}.timeout must be an integer"))

	env_schema = tdef.get("env_schema")
	declared_keys = set()
	if env_schema is not None:
		if not isinstance(env_schema, dict):
			issues.append(ValidationIssue("error",
				f"{kind}.{name}.env_schema must be a mapping"))
		else:
			for k, v in env_schema.items():
				declared_keys.add(k)
				if not re.fullmatch(r'[A-Z_][A-Z0-9_]*', k):
					issues.append(ValidationIssue("error",
						f"{kind}.{name}.env_schema key '{k}' must match [A-Z_][A-Z0-9_]*"))
				if isinstance(v, str):
					continue  # shorthand
				if not isinstance(v, dict):
					issues.append(ValidationIssue("error",
						f"{kind}.{name}.env_schema.{k} must be a string or mapping"))
					continue
				allowed = {"description", "default", "required"}
				for sk in v:
					if sk not in allowed:
						issues.append(ValidationIssue("error",
							f"{kind}.{name}.env_schema.{k}.{sk} unknown (allowed: {sorted(allowed)})"))
				if v.get("required") is True and "default" in v:
					issues.append(ValidationIssue("warning",
						f"{kind}.{name}.env_schema.{k} has both 'required:true' and 'default'"))

	# Interpolation references
	allowed_vars = {"ncpu", "target", "cwd"}
	declared_env = set(global_env.keys()) | declared_keys
	for cmd in (tdef.get("commands") or []):
		if not isinstance(cmd, str):
			continue
		for match in INTERP_RE.finditer(cmd):
			var = match.group(1)
			if var in allowed_vars:
				continue
			if var.startswith("env."):
				ev = var[4:]
				if ev not in declared_env:
					issues.append(ValidationIssue("warning",
						f"{kind}.{name}: ${{{var}}} references undeclared env var"))
			else:
				issues.append(ValidationIssue("warning",
					f"{kind}.{name}: unknown variable ${{{var}}}"))


# ===========================================================================
# Variable interpolation
# ===========================================================================

def interpolate(text: str, ctx: Dict[str, str]) -> str:
	"""Replace ${name} and ${env.X} in text using ctx mappings.

	A name missing from ctx becomes an empty string HERE. For a target's
	commands that never happens to an ${env.X}: _execute_target refuses the
	target first (_undefined_env_refs), so an undefined env reference is an
	error and not a silent "". A declared-optional env_schema key is IN ctx
	(as ""), so it still expands to "". An unknown name outside the env.
	namespace (e.g. ${bogus}) and any reference inside an env_schema default or
	a configuration.env value still become "" -- the validator warns for the
	command case.
	"""
	def sub(match: re.Match) -> str:
		name = match.group(1)
		return ctx.get(name, "")
	return INTERP_RE.sub(sub, text)


def _undefined_env_refs(commands: List[str], ctx: Dict[str, str]) -> List[str]:
	"""The X of every ${env.X} in commands that ctx does not define, in order.

	ctx carries env.K for every key some layer set (env_schema default,
	configuration.env, params.env) and for every key the target's env_schema
	declares, so a name missing here is defined nowhere: running the command
	would expand it to "" and could report a green it never earned.
	"""
	missing: List[str] = []
	for cmd in commands:
		if not isinstance(cmd, str):
			continue
		for match in INTERP_RE.finditer(cmd):
			var = match.group(1)
			if var.startswith("env.") and var not in ctx and var[4:] not in missing:
				missing.append(var[4:])
	return missing


# ===========================================================================
# Output filtering (ported from the retired mcp-compile server)
# ===========================================================================

def _apply_grep(lines: List[str], pattern: str, context: int = 0,
                invert: bool = False) -> List[str]:
	try:
		regex = re.compile(pattern, re.IGNORECASE)
	except re.error as exc:
		return [f"[invalid grep pattern: {exc}]"]
	if not context:
		if invert:
			return [l for l in lines if not regex.search(l)]
		return [l for l in lines if regex.search(l)]
	total = len(lines)
	matched_indices = set()
	for i, line in enumerate(lines):
		hit = regex.search(line)
		if (hit and not invert) or (not hit and invert):
			for j in range(max(0, i - context), min(total, i + context + 1)):
				matched_indices.add(j)
	result: List[str] = []
	prev_idx = -2
	for idx in sorted(matched_indices):
		if idx > prev_idx + 1 and prev_idx >= 0:
			result.append("--")
		result.append(lines[idx])
		prev_idx = idx
	return result


def _apply_head_tail(lines: List[str], head: Optional[int],
                     tail: Optional[int]) -> List[str]:
	total = len(lines)
	if head and tail:
		if head + tail >= total:
			return lines
		top = lines[:head]
		bottom = lines[-tail:]
		skipped = total - head - tail
		return top + [f"... ({skipped} lines omitted) ..."] + bottom
	if head:
		if head >= total:
			return lines
		return lines[:head] + [f"... ({total - head} more lines) ..."]
	if tail:
		if tail >= total:
			return lines
		return [f"... ({total - tail} lines omitted) ..."] + lines[-tail:]
	return lines


def filter_output(raw_lines: List[str], filter_cfg: Optional[dict]) -> Tuple[List[str], int]:
	"""Apply filter chain (grep then head/tail). Returns (filtered, total_input_lines)."""
	total = len(raw_lines)
	if not filter_cfg:
		return raw_lines, total
	cfg = _resolve_aliases(filter_cfg, FILTER_ALIASES)
	lines = raw_lines
	grep_pattern = cfg.get("grep")
	if grep_pattern:
		lines = _apply_grep(lines, grep_pattern,
		                    cfg.get("grep_context", 0),
		                    _bool_param(cfg.get("invert_grep", False)))
	head = cfg.get("head")
	tail = cfg.get("tail")
	if head or tail:
		lines = _apply_head_tail(lines, head, tail)
	return lines, total


# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_json.py :: _bool_param
def _bool_param(value, default=False):
	"""Coerce a possibly-stringy value to bool.

	The wire frequently carries booleans as strings ("false"/"0"/"no"), where a
	naive bool("false") would wrongly yield True.
	"""
	if isinstance(value, bool):
		return value
	if value is None:
		return default
	if isinstance(value, str):
		return value.strip().lower() not in ("", "false", "0", "no", "off", "none")
	return bool(value)
# END GENERATED: b8c1033d8d6e


def _resolve_aliases(params: dict, aliases: dict) -> dict:
	resolved: Dict[str, Any] = {}
	claimed: Dict[str, str] = {}
	for key, value in params.items():
		canonical = aliases.get(key, key)
		if canonical in resolved:
			first, second = sorted((claimed[canonical], key))
			raise ValueError(
				f"Ambiguous parameters: '{first}' and '{second}' both set "
				f"'{canonical}'. Pass exactly one."
			)
		resolved[canonical] = value
		claimed[canonical] = key
	return resolved


def _merge_filter(yaml_filter: Optional[dict], call_filter: Optional[dict]) -> Optional[dict]:
	if not yaml_filter and not call_filter:
		return None
	merged: Dict[str, Any] = {}
	if yaml_filter:
		merged.update(_resolve_aliases(yaml_filter, FILTER_ALIASES))
	if call_filter:
		merged.update(_resolve_aliases(call_filter, FILTER_ALIASES))
	return merged


# ===========================================================================
# Command safety check
# ===========================================================================

def _check_command_safety(command: str) -> None:
	match = _DANGEROUS_RE.search(command)
	if match:
		raise ValueError(
			f"BLOCKED: command contains dangerous pattern '{match.group()}'. "
			"This tool is for build/test/clean commands only."
		)


# ===========================================================================
# Execution primitives
# ===========================================================================

# R-0006 phase 2: what a cancel reclaims here is the CHILD. The seconds a
# SIGTERM'd process group gets before the SIGKILL, the same grace the timeout
# ladder in run_command gives it.
CANCEL_KILL_GRACE = 5.0


class _Reclaim:
	"""One request's spawned children, so cancelling the request kills them.

	McpServer._serve makes one per request and publishes it through
	_REQUEST_RECLAIM into the context the worker thread runs in. run_command
	ADOPTS every Popen it starts; _serve's CancelledError arm calls cancel() on
	the LOOP thread while the worker is still blocked in communicate() -- the
	signal is what unblocks it, and the thread's result is then discarded.

	The lock orders adopt() against cancel(): a child adopted after the cancel
	(the worker was between the pre-spawn check and the Popen) is killed on the
	spot, so there is no window in which a cancelled request's child escapes.
	"""

	def __init__(self) -> None:
		self._lock = threading.Lock()
		self._procs: List[subprocess.Popen] = []
		self.cancelled = False

	def adopt(self, proc: subprocess.Popen) -> None:
		with self._lock:
			if not self.cancelled:
				self._procs.append(proc)
				return
		# Already cancelled: nobody wants this child's output.
		_signal_group(proc, signal.SIGKILL)

	def cancel(self, loop: asyncio.AbstractEventLoop) -> None:
		"""SIGTERM every adopted group now, SIGKILL survivors after the grace.

		Never blocks: it runs on the event-loop thread. The escalation is a
		call_later rather than a wait for the same reason.
		"""
		with self._lock:
			self.cancelled = True
			procs = list(self._procs)
		for proc in procs:
			_signal_group(proc, signal.SIGTERM)
		if procs:
			loop.call_later(CANCEL_KILL_GRACE, self._escalate, procs)

	@staticmethod
	def _escalate(procs: List[subprocess.Popen]) -> None:
		for proc in procs:
			_signal_group(proc, signal.SIGKILL)


def _signal_group(proc: subprocess.Popen, sig: int) -> None:
	"""Signal *proc*'s process group, if the child has not been reaped yet.

	The group id is the child's pid (start_new_session makes it the leader), so
	no os.getpgid() round trip is needed -- and none is wanted: once the child
	is reaped (returncode set) that pid may name somebody else's process. While
	returncode is None, the worker thread's communicate() has not reaped it, so
	the pid, and with it the group, is still ours.
	"""
	if proc.returncode is not None:
		return
	try:
		os.killpg(proc.pid, sig)
	except OSError:
		pass


# The current request's _Reclaim, or None outside a request (a direct caller).
_REQUEST_RECLAIM: "contextvars.ContextVar[Optional[_Reclaim]]" = contextvars.ContextVar(
	"forge_request_reclaim", default=None
)


class RequestCancelled(Exception):
	"""The request was cancelled before this command could start."""


def run_command(command: str, cwd: str, env: Dict[str, str],
                timeout: int, merge_stderr: bool = True
                ) -> Tuple[int, bytes, float, bool]:
	"""Run a shell command. Returns (exit_code, output_bytes, duration_s, timed_out)."""
	stderr_target = subprocess.STDOUT if merge_stderr else subprocess.PIPE
	start = time.monotonic()
	timed_out = False
	exit_code = -1
	reclaim = _REQUEST_RECLAIM.get()
	if reclaim is not None and reclaim.cancelled:
		# A multi-target or auto-build call: do not start the NEXT command of
		# a request that has been cancelled. Nobody reads what this raises.
		raise RequestCancelled(command)
	# stdin=DEVNULL is not optional. Popen inherits the parent's stdin, and this
	# server's stdin IS the JSON-RPC stream, so any build command that reads
	# stdin (an interactive prompt, a stray `cat`, a test runner in watch mode)
	# eats protocol messages out from under the client and the session desyncs.
	# It looks like a hang, not like a bug. Build commands never need stdin.
	#
	# start_new_session is os.setsid, done in C between fork and exec instead of
	# as a preexec_fn. Identical result — the child leads its own process group,
	# which is what the os.killpg escalation below needs — but preexec_fn runs
	# PYTHON in the forked child, and this function is now called from several
	# handler threads at once (see McpServer.run). A fork taken while another
	# thread holds the allocator or import lock leaves that lock held forever in
	# the child, so interpreting bytecode there can deadlock before exec, and a
	# child deadlocked before exec burns the whole `timeout` budget.
	proc = subprocess.Popen(
		command,
		shell=True,
		cwd=cwd,
		env=env,
		stdin=subprocess.DEVNULL,
		stdout=subprocess.PIPE,
		stderr=stderr_target,
		start_new_session=True,
	)
	if reclaim is not None:
		reclaim.adopt(proc)
	try:
		stdout_bytes, stderr_bytes = proc.communicate(timeout=timeout)
	except subprocess.TimeoutExpired:
		timed_out = True
		try:
			os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
		except OSError:
			pass
		try:
			proc.wait(timeout=5)
		except subprocess.TimeoutExpired:
			try:
				os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
			except OSError:
				pass
			proc.wait(timeout=5)
		stdout_bytes = proc.stdout.read() if proc.stdout else b""
		stderr_bytes = proc.stderr.read() if proc.stderr else b""
	exit_code = proc.returncode
	duration = time.monotonic() - start
	raw = stdout_bytes or b""
	if stderr_bytes and not merge_stderr:
		raw = raw + b"\n--- stderr ---\n" + stderr_bytes
	if len(raw) > MAX_OUTPUT_BYTES:
		raw = raw[:MAX_OUTPUT_BYTES] + b"\n... (output truncated) ...\n"
	return exit_code, raw, duration, timed_out


def _resolve_env(env_schema: Optional[Dict[str, Any]],
                 global_env: Dict[str, Any],
                 call_env: Dict[str, Any],
                 base_ctx: Dict[str, str]
                 ) -> Tuple[Dict[str, str], Dict[str, str], List[str]]:
	"""Resolve env vars per the precedence rules.

	Returns (env_dict, sources_dict, warnings).
	sources_dict maps key -> one of: "override", "yaml", "default", "required-missing".
	Applies to every target kind (build, test, clean) alike. A key left
	"required-missing" is an ERROR for the caller (_execute_target refuses the
	target), so it is not repeated here as a warning.
	"""
	env: Dict[str, str] = {}
	sources: Dict[str, str] = {}
	warnings: List[str] = []

	# Layer 1: env_schema defaults
	if env_schema:
		for k, v in env_schema.items():
			if isinstance(v, str):
				default = ""
				required = False
			elif isinstance(v, dict):
				default = str(v.get("default", ""))
				required = bool(v.get("required", False))
			else:
				continue
			env[k] = interpolate(default, base_ctx)
			sources[k] = "default" if default else ("required-missing" if required else "default")

	# Layer 2: yaml configuration.env
	for k, v in global_env.items():
		val = interpolate(str(v), base_ctx)
		env[k] = val
		sources[k] = "yaml"

	# Layer 3: call-level override
	declared = set((env_schema or {}).keys())
	for k, v in call_env.items():
		val = str(v)
		env[k] = val
		sources[k] = "override"
		if env_schema is not None and k not in declared:
			warnings.append(f"env var '{k}' passed but not declared in env_schema")

	# Required-missing check
	if env_schema:
		for k, v in env_schema.items():
			if isinstance(v, dict) and v.get("required") and not env.get(k):
				sources[k] = "required-missing"

	return env, sources, warnings


# ===========================================================================
# Handlers
# ===========================================================================

def _markdown_run_section(target: str, kind: str, command: str,
                          exit_code: int, duration: float, timed_out: bool,
                          raw_output: bytes, filter_cfg: Optional[dict],
                          env_sources: Optional[Dict[str, str]] = None,
                          env: Optional[Dict[str, str]] = None) -> Tuple[str, bool]:
	"""Format a single command run as Markdown. Returns (markdown, ok)."""
	text = raw_output.decode("utf-8", errors="replace")
	all_lines = text.splitlines()
	filtered, total = filter_output(all_lines, filter_cfg)
	shown = len(filtered)

	if timed_out:
		status = f"TIMEOUT (killed after {int(duration)}s)"
		ok = False
	elif exit_code == 0:
		status = f"SUCCESS ({duration:.1f}s)"
		ok = True
	else:
		status = f"FAILED (exit {exit_code}, {duration:.1f}s)"
		ok = False

	lines = [f"**Status**: {status}", f"**Cmd**: `{command}`"]
	if filter_cfg and filter_cfg.get("grep"):
		lines.append(f"**Filter**: grep=\"{filter_cfg['grep']}\" -> {shown} matches / {total} lines")
	if env_sources and env:
		relevant = [k for k, src in env_sources.items() if src in ("override", "required-missing")]
		if relevant:
			env_str = ", ".join(f"{k}={env.get(k, '')!r} ({env_sources[k]})" for k in relevant)
			lines.append(f"**Env**: {env_str}")
	if filtered:
		lines.append("")
		lines.append("```")
		lines.append("\n".join(filtered))
		lines.append("```")
	elif filter_cfg and filter_cfg.get("grep"):
		lines.append("")
		lines.append("_(no lines matched filter)_")
	return "\n".join(lines), ok


def _md_code(text: str) -> str:
	"""`text` as one markdown code span that nothing inside it can break.

	A string with a newline or any other non-printable character is shown as
	its repr(), so it stays on one line. The fence is one backtick longer than
	the longest backtick run inside (CommonMark), padded with a space when the
	text starts or ends with a backtick. An ordinary path renders exactly as
	`path`.
	"""
	shown = text if text.isprintable() else repr(text)
	longest = max((len(run) for run in re.findall(r"`+", shown)), default=0)
	fence = "`" * (longest + 1)
	pad = " " if shown.startswith("`") or shown.endswith("`") else ""
	return f"{fence}{pad}{shown}{pad}{fence}"


def handle_status(cfg: Dict[str, Any], cfg_path: str, project_root: str,
                  parse_error: Optional[str], validation: List[ValidationIssue],
                  served_root: Optional[str] = None) -> dict:
	lines = ["## mcp-forge status"]
	if served_root:
		lines.append(f"**Project root**: {_md_code(project_root)} (worktree "
		             f"override via params.project_root; served root "
		             f"{_md_code(served_root)})")
	else:
		lines.append(f"**Project root**: {_md_code(project_root)}")
	lines.append(f"**Config**: {_md_code(cfg_path)}")
	if parse_error:
		lines.append(f"**Parse**: ERROR — {parse_error}")
		return {"__raw_text__": "\n".join(lines)}
	lines.append("**Parse**: OK")
	builds = list((cfg.get("build") or {}).keys())
	tests = list((cfg.get("test") or {}).keys())
	cleans = list((cfg.get("clean") or {}).keys())
	lines.append(f"**Build targets** ({len(builds)}): {', '.join(builds) or '(none)'}")
	lines.append(f"**Test targets** ({len(tests)}): {', '.join(tests) or '(none)'}")
	lines.append(f"**Clean targets** ({len(cleans)}): {', '.join(cleans) or '(none)'}")
	err_count = sum(1 for i in validation if i.level == "error")
	warn_count = sum(1 for i in validation if i.level == "warning")
	lines.append(f"**Validation**: {err_count} error(s), {warn_count} warning(s)")
	if validation:
		lines.append("")
		lines.append("```")
		for i in validation:
			lines.append(str(i))
		lines.append("```")
	return {"__raw_text__": "\n".join(lines)}


def handle_list(cfg: Dict[str, Any], params: dict) -> dict:
	kind = params.get("kind", "all")
	if kind not in ("all", "build", "test", "clean"):
		return {"error": f"invalid kind '{kind}', allowed: all|build|test|clean"}
	lines = ["## forge targets"]
	kinds = TARGET_KINDS if kind == "all" else (kind,)
	for k in kinds:
		section = cfg.get(k) or {}
		lines.append("")
		lines.append(f"### {k} ({len(section)})")
		if not section:
			lines.append("_(none)_")
			continue
		for name, tdef in section.items():
			desc = (tdef.get("description") if isinstance(tdef, dict) else "") or ""
			if desc:
				lines.append(f"- **{name}** — {desc}")
			else:
				lines.append(f"- **{name}**")
	return {"__raw_text__": "\n".join(lines)}


def handle_describe(cfg: Dict[str, Any], params: dict) -> dict:
	target = params.get("target")
	if not target:
		# No target: fall back to a targets overview (name + short description),
		# same rendering as `list`. Lets `describe` double as a discovery entry point.
		return handle_list(cfg, params)
	found: List[Tuple[str, dict]] = []
	for k in TARGET_KINDS:
		section = cfg.get(k) or {}
		if target in section:
			found.append((k, section[target]))
	if not found:
		all_targets = []
		for k in TARGET_KINDS:
			all_targets.extend((cfg.get(k) or {}).keys())
		suggestion = _suggest(target, all_targets)
		msg = f"target '{target}' not found"
		if suggestion:
			msg += f" (did you mean '{suggestion}'?)"
		return {"error": msg}
	lines = [f"## describe `{target}`"]
	for kind, tdef in found:
		lines.append("")
		lines.append(f"### {kind}.{target}")
		if tdef.get("description"):
			lines.append(f"**Description**: {tdef['description']}")
		if tdef.get("requires"):
			lines.append(f"**Requires**: {', '.join(tdef['requires'])}")
		if tdef.get("timeout"):
			lines.append(f"**Timeout**: {tdef['timeout']}s")
		if tdef.get("filter"):
			lines.append(f"**Filter**: `{json.dumps(tdef['filter'])}`")
		commands = tdef.get("commands") or []
		lines.append(f"**Commands** ({len(commands)}):")
		lines.append("```")
		for c in commands:
			lines.append(c)
		lines.append("```")
		env_schema = tdef.get("env_schema")
		if env_schema:
			lines.append("**Env schema**:")
			for k, v in env_schema.items():
				if isinstance(v, str):
					lines.append(f"- `{k}`: {v}")
				else:
					parts = []
					if v.get("description"):
						parts.append(v["description"])
					if "default" in v:
						parts.append(f"default={v['default']!r}")
					if v.get("required"):
						parts.append("required")
					lines.append(f"- `{k}`: " + " | ".join(parts))
	return {"__raw_text__": "\n".join(lines)}


def handle_validate(cfg_path: str, project_root: str) -> dict:
	abs_path = cfg_path if os.path.isabs(cfg_path) else os.path.join(project_root, cfg_path)
	if not os.path.isfile(abs_path):
		return {"error": f"config file not found: {abs_path}"}
	try:
		with open(abs_path, "r", encoding="utf-8") as f:
			text = f.read()
		cfg = parse_yaml(text)
	except YAMLParseError as exc:
		return {"__raw_text__": f"## validate\n**Parse**: FAIL\n```\n{exc}\n```"}
	except (OSError, UnicodeDecodeError) as exc:
		return {"error": f"failed to read config: {exc}"}
	issues = validate_config(cfg)
	err = sum(1 for i in issues if i.level == "error")
	warn = sum(1 for i in issues if i.level == "warning")
	lines = ["## validate", f"**Path**: `{abs_path}`", f"**Parse**: OK",
	         f"**Errors**: {err}", f"**Warnings**: {warn}"]
	if issues:
		lines.append("")
		lines.append("```")
		for i in issues:
			lines.append(str(i))
		lines.append("```")
	else:
		lines.append("")
		lines.append("_(no issues)_")
	return {"__raw_text__": "\n".join(lines)}


def _resolve_target_list(params: dict) -> List[str]:
	"""Read 'targets' (preferred) or 'target' (single-string convenience) from params."""
	value = params.get("targets")
	if value is None:
		value = params.get("target")
	if value is None:
		return []
	if isinstance(value, str):
		return [value]
	if isinstance(value, list):
		return [str(v) for v in value]
	raise ValueError(f"targets must be a string or list, got {type(value).__name__}")


def _suggest(name: str, candidates: List[str]) -> Optional[str]:
	matches = difflib.get_close_matches(name, candidates, n=1, cutoff=0.6)
	return matches[0] if matches else None


def _settings(cfg: Dict[str, Any]) -> Dict[str, Any]:
	return (cfg.get("configuration") or {}).get("settings") or {}


def _global_env(cfg: Dict[str, Any]) -> Dict[str, Any]:
	return (cfg.get("configuration") or {}).get("env") or {}


def _foreign_forge_config(cwd: str, project_root: str, cfg_path: str) -> Optional[str]:
	"""The path of another forge project's descriptor that owns cwd, or None.

	This server reads ONE descriptor, <project-root>/<config>, and cwd only moves
	the subprocess. A cwd inside a git worktree (or any directory) carrying its
	own descriptor would run THIS root's commands against THAT tree and report
	its result as theirs, so such a cwd is refused.

	Inside the root: walk up from cwd to the root, EXCLUDING the root; any
	directory on the way holding a descriptor is foreign. Outside the root:
	walk up from cwd to the filesystem root; any descriptor found there other
	than the one this server serves is foreign. A cwd outside the root with no
	descriptor in it or above it stays allowed.

	"A descriptor" in a directory D is D/<config> for a relative --config --
	the FULL relative path, so a ci/forge.yaml config finds a worktree's
	ci/forge.yaml, which a probe of D/forge.yaml never would -- and
	D/<basename> for an absolute one, which has no layout to copy.
	"""
	name = os.path.basename(cfg_path) if os.path.isabs(cfg_path) else cfg_path
	root = os.path.realpath(project_root)
	abs_cfg = cfg_path if os.path.isabs(cfg_path) else os.path.join(project_root, cfg_path)
	own = os.path.realpath(abs_cfg)
	try:
		inside = os.path.commonpath([root, cwd]) == root
	except ValueError:
		inside = False
	d = cwd
	while True:
		if inside and d == root:
			return None
		candidate = os.path.join(d, name)
		if os.path.isfile(candidate) and os.path.realpath(candidate) != own:
			return candidate
		parent = os.path.dirname(d)
		if parent == d:
			return None
		d = parent


def _resolve_cwd(cfg: Dict[str, Any], params: dict, project_root: str,
                 cfg_path: str) -> Tuple[str, Optional[str]]:
	"""Resolve the run's cwd (params.cwd > settings.cwd > root) and check it.

	Returns (cwd, error); error is set when cwd lies in another forge project
	(_foreign_forge_config), and then nothing of the call may run.
	"""
	settings = _settings(cfg)
	cwd_raw = params.get("cwd") or settings.get("cwd") or "."
	if not os.path.isabs(cwd_raw):
		cwd = os.path.realpath(os.path.join(project_root, cwd_raw))
	else:
		cwd = os.path.realpath(cwd_raw)
	foreign = _foreign_forge_config(cwd, project_root, cfg_path)
	if foreign:
		root = os.path.realpath(project_root)
		# The tree that owns the foreign descriptor: strip as many components
		# as the probed name has (one for an absolute --config's basename).
		probed = os.path.basename(cfg_path) if os.path.isabs(cfg_path) else cfg_path
		tree = foreign
		for _ in os.path.normpath(probed).split(os.sep):
			tree = os.path.dirname(tree)
		return cwd, (
			f"cwd {cwd} has its own {probed} ({foreign}); "
			f"this forge serves {root} and would run that root's commands "
			f"there. Nothing was run. If that tree is a git worktree under the "
			f"served root's .claude/worktrees/, pass params.project_root="
			f"{tree} instead of cwd; otherwise launch a "
			f"forge with --project-root {tree}.")
	return cwd, None


WORKTREES_SUBDIR = os.path.join(".claude", "worktrees")


def _select_project_root(params: dict, project_root: str,
                         cfg_path: str) -> Tuple[str, Optional[str], Optional[str]]:
	"""The call's effective root from params.project_root.

	Returns (root, error, served): `served` is the served root when the call
	was moved to a worktree, None when it stays on the served root; `error` is
	a one-line refusal, and then nothing of the call may run.

	A Claude Code worktree is <served>/.claude/worktrees/<name>. A value is
	accepted only when it names exactly that: it carries no NUL byte and no
	`..` component; the given path (a relative one joined to the served root)
	does not end in a symlink; its realpath sits ONE level below
	realpath(served)/.claude/worktrees/; it is a directory; its .git is a
	regular FILE (a worktree's pointer) -- not a directory (a clone) and not a
	symlink; and its descriptor, <worktree>/<config>, is not a symlink and
	resolves inside the worktree. Omitted, empty, or the served root itself
	means the served root. The served root stays the anchor: nothing here
	moves it, the effective root lives in the caller's local only.

	Every path echoed in a refusal is repr()'d, so a newline or a control
	character in a directory name cannot split the one-line answer.
	"""
	value = params.get("project_root")
	if value is None or value == "":
		return project_root, None, None
	served = os.path.realpath(project_root)
	wt_dir = os.path.join(served, WORKTREES_SUBDIR)
	rule = (f"project_root must name a git worktree directly under "
	        f"{wt_dir + os.sep!r} (one level, no '..', not a symlink, a directory "
	        f"whose .git is a regular file); nothing was run")

	def refuse(why: str) -> Tuple[str, Optional[str], Optional[str]]:
		return project_root, f"project_root {value!r} is refused: {why}; {rule}", None

	if not isinstance(value, str):
		return project_root, (f"project_root must be a string, got "
		                      f"{type(value).__name__}: {rule}"), None
	# Before any filesystem call: on Python 3.13+ realpath raises ValueError on
	# a NUL, which would surface as an internal error with a traceback.
	if "\x00" in value:
		return refuse("it contains a NUL byte")
	# Refused outright rather than resolved: with no `..` the lexical
	# normalisation below (dropping `.`, `//` and a trailing slash) names the
	# very entry the kernel would, so the symlink test is faithful.
	if ".." in value.replace("\\", "/").split("/"):
		return refuse("it has a '..' component")
	joined = value if os.path.isabs(value) else os.path.join(served, value)
	try:
		if os.path.islink(os.path.normpath(joined)):
			return refuse("its final component is a symlink")
		cand = os.path.realpath(joined)
		if cand == served:
			return project_root, None, None
		if os.path.dirname(cand) != wt_dir:
			return refuse(f"{cand!r} is not one level below {wt_dir!r}")
		if not os.path.isdir(cand):
			return refuse(f"{cand!r} is not a directory")
		git = os.path.join(cand, ".git")
		if os.path.islink(git) or not os.path.isfile(git):
			return refuse(f"{git!r} is not a regular file (a .git directory is "
			              f"a clone, not a worktree)")
		if os.path.isabs(cfg_path):
			return refuse(f"--config is absolute ({cfg_path!r}), so the worktree "
			              f"would silently keep the served root's descriptor; "
			              f"launch forge with a relative --config to use "
			              f"project_root")
		# The descriptor this call will read must be the worktree's own file:
		# not a symlink, and not reached through a symlinked directory that
		# leads out of the worktree (CWE-59).
		abs_cfg = os.path.join(cand, cfg_path)
		real_cfg = os.path.realpath(abs_cfg)
		if os.path.islink(abs_cfg) or os.path.commonpath([cand, real_cfg]) != cand:
			return refuse(f"its descriptor {abs_cfg!r} is a symlink or resolves "
			              f"outside the worktree ({real_cfg!r})")
	except (ValueError, OSError) as exc:
		return refuse(f"the path could not be examined ({type(exc).__name__})")
	return cand, None, served


def _execute_target(cfg: Dict[str, Any], kind: str, target: str,
                    project_root: str, params: dict, cwd: str) -> Tuple[str, bool]:
	"""Run all commands of one target. Returns (markdown_section, ok).

	cwd comes from _resolve_cwd, already checked by the calling handler.
	"""
	section = cfg.get(kind) or {}
	if target not in section:
		available = list(section.keys())
		suggestion = _suggest(target, available)
		msg = f"target '{target}' not found in '{kind}'"
		if suggestion:
			msg += f" (did you mean '{suggestion}'?)"
		msg += f"\nAvailable: {', '.join(available) or '(none)'}"
		return f"### {kind}.{target}\n**Status**: ERROR\n{msg}", False
	tdef = section[target]
	commands: List[str] = tdef.get("commands") or []
	if not commands:
		return f"### {kind}.{target}\n**Status**: ERROR\nNo commands defined.", False

	settings = _settings(cfg)
	ncpu = params.get("ncpu", settings.get("ncpu", os.cpu_count() or 1))
	timeout = (params.get("timeout")
	           or tdef.get("timeout")
	           or settings.get("timeout")
	           or 600)
	base_ctx: Dict[str, str] = {
		"ncpu": str(ncpu),
		"target": target,
		"cwd": cwd,
	}

	# Every kind: a build or clean target's env_schema is honoured exactly as
	# a test target's (defaults, required, the undeclared-call-env warning).
	env_schema = tdef.get("env_schema")
	global_env = _global_env(cfg)
	call_env = params.get("env") or {}
	env_vars, env_sources, env_warnings = _resolve_env(
		env_schema, global_env, call_env, base_ctx)

	# Build full ${env.X} context
	for k, v in env_vars.items():
		base_ctx[f"env.{k}"] = v

	# Final environment for subprocess: inherit current, then overlay
	full_env = os.environ.copy()
	full_env.update(env_vars)

	if "filter" in params and not params["filter"]:
		merged_filter = None
	else:
		merged_filter = _merge_filter(tdef.get("filter"),
		                               params.get("filter"))

	sections: List[str] = [f"### {kind}.{target}"]
	for warn in env_warnings:
		sections.append(f"_warning: {warn}_")

	# Refused before ANY command of the target runs: a required key no layer
	# set, or an ${env.X} no layer defines and the env_schema does not declare.
	# Either would run the command with "" and could report a green.
	missing_required = [k for k, src in env_sources.items() if src == "required-missing"]
	if missing_required:
		names = ", ".join(missing_required)
		sections.append(
			f"**Status**: ERROR\nrequired env var(s) {names} of {kind}.{target} "
			f"not set (env_schema required: true; set it via params.env or "
			f"configuration.env). Nothing was run.")
		return "\n\n".join(sections), False
	undefined = _undefined_env_refs(commands, base_ctx)
	if undefined:
		refs = ", ".join(f"${{env.{v}}}" for v in undefined)
		sections.append(
			f"**Status**: ERROR\n{refs} in {kind}.{target} is defined by no "
			f"layer (env_schema default, configuration.env, params.env) and not "
			f"declared in the target's env_schema. Nothing was run.")
		return "\n\n".join(sections), False

	ok_all = True
	for i, cmd_template in enumerate(commands):
		cmd = interpolate(cmd_template, base_ctx)
		try:
			_check_command_safety(cmd)
		except ValueError as exc:
			sections.append(f"**Step {i + 1}**: BLOCKED — {exc}")
			ok_all = False
			break
		exit_code, raw_output, duration, timed_out = run_command(
			cmd, cwd, full_env, int(timeout))
		md, ok = _markdown_run_section(
			target, kind, cmd, exit_code, duration, timed_out,
			raw_output, merged_filter,
			env_sources=env_sources if i == 0 else None,
			env=env_vars if i == 0 else None)
		sections.append(md)
		if not ok:
			ok_all = False
			if i < len(commands) - 1:
				sections.append(f"_skipped {len(commands) - 1 - i} remaining step(s) (fail-fast)_")
			break
	return "\n\n".join(sections), ok_all


def handle_build(cfg: Dict[str, Any], params: dict, project_root: str,
                 cfg_path: str = "project-forge.yaml") -> dict:
	try:
		targets = _resolve_target_list(params)
	except ValueError as exc:
		return {"error": str(exc)}
	if not targets:
		return {"error": "missing 'targets' parameter"}
	cwd, cwd_error = _resolve_cwd(cfg, params, project_root, cfg_path)
	if cwd_error:
		return {"error": cwd_error}
	sections = [f"# forge build ({len(targets)} target(s))" if len(targets) > 1
	            else f"# forge build {targets[0]}"]
	any_fail = False
	for i, tgt in enumerate(targets):
		if any_fail:
			sections.append(f"### build.{tgt}\n**Status**: SKIPPED (fail-fast)")
			continue
		md, ok = _execute_target(cfg, "build", tgt, project_root, params, cwd)
		sections.append(md)
		if not ok:
			any_fail = True
	return {"__raw_text__": "\n\n".join(sections)}


def handle_test(cfg: Dict[str, Any], params: dict, project_root: str,
                cfg_path: str = "project-forge.yaml") -> dict:
	try:
		targets = _resolve_target_list(params)
	except ValueError as exc:
		return {"error": str(exc)}
	if not targets:
		return {"error": "missing 'targets' parameter"}
	# Checked before the requires: prerequisites too: they run in the same cwd.
	cwd, cwd_error = _resolve_cwd(cfg, params, project_root, cfg_path)
	if cwd_error:
		return {"error": cwd_error}
	auto_build = _bool_param(params.get("auto_build", True))
	header = (f"# forge test ({len(targets)} target(s))" if len(targets) > 1
	          else f"# forge test {targets[0]}")
	sections = [header]
	any_fail = False
	for tgt in targets:
		if any_fail:
			sections.append(f"### test.{tgt}\n**Status**: SKIPPED (fail-fast)")
			continue
		test_def = (cfg.get("test") or {}).get(tgt)
		if test_def is None:
			available = list((cfg.get("test") or {}).keys())
			suggestion = _suggest(tgt, available)
			msg = f"test target '{tgt}' not found"
			if suggestion:
				msg += f" (did you mean '{suggestion}'?)"
			sections.append(f"### test.{tgt}\n**Status**: ERROR\n{msg}")
			any_fail = True
			continue
		requires = test_def.get("requires") or []
		if auto_build and requires:
			build_ok = True
			for br in requires:
				md, ok = _execute_target(cfg, "build", br, project_root, params, cwd)
				sections.append(md)
				if not ok:
					build_ok = False
					break
			if not build_ok:
				sections.append(
					f"### test.{tgt}\n**Status**: SKIPPED — "
					f"auto_build prerequisite failed.")
				any_fail = True
				continue
		md, ok = _execute_target(cfg, "test", tgt, project_root, params, cwd)
		sections.append(md)
		if not ok:
			any_fail = True
	return {"__raw_text__": "\n\n".join(sections)}


def handle_clean(cfg: Dict[str, Any], params: dict, project_root: str,
                 cfg_path: str = "project-forge.yaml") -> dict:
	try:
		targets = _resolve_target_list(params)
	except ValueError as exc:
		return {"error": str(exc)}
	if not targets:
		return {"error": "missing 'targets' parameter"}
	cwd, cwd_error = _resolve_cwd(cfg, params, project_root, cfg_path)
	if cwd_error:
		return {"error": cwd_error}
	header = (f"# forge clean ({len(targets)} target(s))" if len(targets) > 1
	          else f"# forge clean {targets[0]}")
	sections = [header]
	any_fail = False
	for tgt in targets:
		if any_fail:
			sections.append(f"### clean.{tgt}\n**Status**: SKIPPED (fail-fast)")
			continue
		md, ok = _execute_target(cfg, "clean", tgt, project_root, params, cwd)
		sections.append(md)
		if not ok:
			any_fail = True
	return {"__raw_text__": "\n\n".join(sections)}


# ===========================================================================
# Dispatcher
# ===========================================================================

# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_json.py :: JSON_INT_LITERAL_LIMIT, _json_no_constant, _json_finite_float, _json_bounded_int, _strict_loads, _strict_dumps, _json_error_window, _ensure_dict
JSON_INT_LITERAL_LIMIT = 4300


def _json_no_constant(name: str) -> float:
	"""json parse_constant: NaN, Infinity and -Infinity are not JSON (R-0067)."""
	raise ValueError(f"non-finite number {name} is not JSON", name)


def _json_finite_float(text: str) -> float:
	"""json parse_float: a literal that overflows to an infinity (1e999) is refused like NaN."""
	value = float(text)
	if value in (float("inf"), float("-inf")):
		raise ValueError(f"number {text[:32]} overflows to an infinity", text)
	return value


def _json_bounded_int(text: str) -> int:
	"""json parse_int: a literal over JSON_INT_LITERAL_LIMIT characters is refused before int() sees it (R-0068)."""
	if len(text) > JSON_INT_LITERAL_LIMIT:
		raise ValueError(f"integer literal of {len(text)} characters exceeds {JSON_INT_LITERAL_LIMIT}", text)
	return int(text)


def _strict_loads(text):
	"""json.loads for a peer's frame: every refusal is a json.JSONDecodeError.

	*text* is str or bytes, as json.loads takes it. A NaN or infinity token, a
	float that overflows to one and an integer literal over
	JSON_INT_LITERAL_LIMIT characters are refused at the literal's position;
	any other ValueError (an undecodable byte string) is re-raised as a
	JSONDecodeError at position 0. RecursionError is not converted: a host
	that answers deep nesting catches it itself.
	"""
	try:
		return json.loads(text, parse_constant=_json_no_constant, parse_float=_json_finite_float, parse_int=_json_bounded_int)
	except json.JSONDecodeError:
		raise
	except ValueError as exc:
		doc = text if isinstance(text, str) else bytes(text).decode("utf-8", "replace")
		if len(exc.args) == 2 and isinstance(exc.args[1], str):
			raise json.JSONDecodeError(exc.args[0], doc, max(0, doc.find(exc.args[1]))) from None
		raise json.JSONDecodeError(str(exc), doc, 0) from None


def _strict_dumps(obj) -> str:
	"""json.dumps for a frame to a peer: NaN and the infinities raise ValueError (R-0067).

	allow_nan=False is the only difference: separators and ensure_ascii stay
	json.dumps' defaults, so every frame that serialised before is
	byte-identical. A caller that can be handed a non-finite float keeps the
	ValueError arm it already has for a value json cannot serialise.
	"""
	return json.dumps(obj, allow_nan=False)


def _json_error_window(text: str, pos: int, radius: int = 48) -> str:
	"""Return a repr'd slice of *text* centred on *pos*.

	A JSONDecodeError reports a character offset ("char 1530"), which the
	caller that produced the string cannot count to; the one broken escape is
	only actionable if it is shown. ``repr`` is what makes it visible -- the
	typical defect is a quote escaped one level too shallow, and a raw slice
	renders that identically to a correct one.
	"""
	start = max(0, pos - radius)
	end = min(len(text), pos + radius)
	lead = "..." if start > 0 else ""
	tail = "..." if end < len(text) else ""
	return f"{lead}{text[start:end]!r}{tail}"


def _ensure_dict(value: Any, name: str = "params") -> dict:
	"""Coerce *value* to a dict.

	Accepts None (→ {}), dict (passthrough), or JSON-encoded object string.
	Raises ValueError on a non-JSON string, JSON that is not an object,
	or any other type.
	"""
	if value is None:
		return {}
	if isinstance(value, str):
		try:
			value = _strict_loads(value)
		except json.JSONDecodeError as exc:
			msg = f"'{name}' was a string but not valid JSON: {exc}. "
			msg += f"Near the failure: {_json_error_window(value, exc.pos)}. "
			msg += f"Pass '{name}' as an object, not a JSON-encoded string."
			raise ValueError(msg)
	if not isinstance(value, dict):
		msg = f"'{name}' must be an object (dict) or a JSON-encoded object string; "
		msg += f"got {type(value).__name__}."
		raise ValueError(msg)
	return value
# END GENERATED: cdef6b782fb3


def _ensure_filter(value: Any) -> Any:
	"""Coerce a call-level 'filter' to the mapping form _merge_filter expects.

	A bare string is the shape callers reach for first, so it means grep:
	filter="cases:" behaves as filter={"grep": "cases:"}. A JSON-encoded object
	string is decoded by _ensure_dict rather than a second decoder. Falsy values
	pass through untouched — _execute_target reads those as "drop the filter".
	Anything else is a caller mistake and gets the accepted shapes named, not the
	AttributeError _resolve_aliases raises on a non-mapping.
	"""
	if not value or isinstance(value, dict):
		return value
	if isinstance(value, str):
		try:
			return _ensure_dict(value, "filter")
		except ValueError:
			return {"grep": value}
	raise ValueError(
		f"'filter' must be a mapping, a bare string (shorthand for "
		f"{{\"grep\": ...}}), or a JSON-encoded object string; "
		f"got {type(value).__name__}. "
		f"Accepted keys: grep, grep_context, invert_grep, head, tail."
	)


# ===========================================================================
# Reply ceiling (DEFAULT_MAX_CHARS, cap convention v1)
# ===========================================================================

# The cut below wraps output this server fenced itself (`_markdown_run_section`
# puts every log in a ``` block), so a cut landing inside one would hand the
# reader a block left open. This constant is what finds the fences.
# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_paging.py :: _FENCE_LINE_RE
_FENCE_LINE_RE = re.compile(r"^(`{3,})", re.M)
# END GENERATED: f6d18108dd1c


def _answer_ceiling(arguments: dict) -> Tuple[int, str]:
	"""(ceiling, bias) for one forge_call. A ceiling <= 0 disables the cut.

	Read from the RAW arguments rather than inside `handle_forge_call`, because
	the cut belongs where the whole reply exists -- `_handle_tool_call`, after
	every one of the dispatcher's many return paths has produced its text. A
	`params` that fails to parse here falls back to the default; the dispatcher
	refuses it on its own terms a moment later.

	`test` keeps the TAIL, per the fleet's v1 convention: a test run's verdict --
	the aggregate, the failing-suite list -- is printed last, so a head cut
	would keep the noise and drop the answer. Everything else keeps the head.
	"""
	raw = arguments.get("params") or arguments.get("p") or {}
	try:
		params = _ensure_dict(raw, "params")
	except ValueError:
		params = {}
	function = arguments.get("function") or arguments.get("f") or ""
	bias = "tail" if str(function).strip() == "test" else "head"
	try:
		return int(params.get("max_answer_chars", DEFAULT_MAX_CHARS)), bias
	except (TypeError, ValueError, OverflowError):
		return DEFAULT_MAX_CHARS, bias


def _balance_fences(body: str, keep_tail: bool) -> str:
	"""Close (or re-open) a fenced block the cut landed inside.

	An odd number of fence lines means exactly one is missing: at the bottom
	when the head was kept, at the top when the tail was. Hand copy of
	mcp-jenkins' -- a merge still queued in `Scripts/_mcp_paging.py`.
	"""
	fences = _FENCE_LINE_RE.findall(body)
	if len(fences) % 2 == 0:
		return body
	if keep_tail:
		return "%s\n%s" % (fences[0], body)
	return "%s\n%s" % (body.rstrip("\n"), fences[-1])


def _cap_text(text: str, max_chars: int, bias: str = "head") -> str:
	"""Cut `text` to `max_chars` on a LINE BOUNDARY, with ONE closing line.

	Hand copy of mcp-jenkins' `_cap_text`, re-indented for this tab host. The
	closing line names the end it kept and is charged against the ceiling, as is
	the one repair fence `_balance_fences` may add, so the reply never exceeds
	the number the caller asked for.
	"""
	if max_chars <= 0 or len(text) <= max_chars:
		return text
	total = len(text)
	keep_tail = bias == "tail"

	def marker(kept: int) -> str:
		if keep_tail:
			return (f"\n[truncated: kept {kept} of {total} chars from the tail; "
			        f"raise max_answer_chars or narrow the query]")
		return (f"\n[truncated: kept {kept} of {total} chars from the head; "
		        f"raise max_answer_chars or narrow the query]")

	fences = _FENCE_LINE_RE.findall(text)
	keep = max_chars - len(marker(total))
	if fences:
		keep -= max(len(f) for f in fences) + 1
	if keep <= 0:
		# The ceiling is smaller than the accounting line itself. The line still
		# wins: a payload with no accounting is worse than no payload.
		return marker(0).lstrip("\n")
	if keep_tail:
		cut = text.find("\n", total - keep)
		body = text[cut + 1:] if 0 <= cut < total - 1 else text[total - keep:]
	else:
		cut = text.rfind("\n", 0, keep + 1)
		body = text[:cut] if cut > 0 else text[:keep]
	kept = len(body)
	return _balance_fences(body, keep_tail) + marker(kept)


# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_dispatch.py :: _did_you_mean, _unknown_params_refusal, _missing_function_refusal
def _did_you_mean(words, candidates, aliases=None):
	"""Return " Did you mean 'X'?" for the closest real name, or "".

	`words` is the one name a caller sent (a function) or a list of them (the
	unknown parameter keys of one call). `candidates` are the names actually on
	offer -- the callable functions, or the parameters this function accepts.
	`aliases` maps an alias to its canonical name: an alias of an offered name
	may be MATCHED, and the canonical name is what is suggested, so a near miss
	of an alias still points at the spelling the documentation uses. An alias
	whose canonical is not on offer is not a candidate.

	Only the server's own names are ever rendered for a single word; with
	several words each suggestion says which key it answers. A word that is
	not a string, is empty, is already a candidate, or resembles nothing gets
	no suggestion -- silence is half the contract, since a guess appended to
	every refusal would teach a caller to ignore it. The pool is sorted, so the
	answer depends on the sets, never on the order a table was written in.
	"""
	if isinstance(words, str):
		words = [words]
	if not isinstance(words, (list, tuple)):
		return ""
	names = sorted(set(name for name in candidates if isinstance(name, str)))
	table = aliases if isinstance(aliases, dict) else {}
	extra = set(key for key, value in table.items() if isinstance(key, str) and value in names)
	pool = sorted(set(names) | extra)
	pairs = []
	for word in words:
		if not isinstance(word, str) or not word or word in pool:
			continue
		found = difflib.get_close_matches(word, pool, n=1, cutoff=0.6)
		if not found:
			continue
		name = found[0] if found[0] in names else table[found[0]]
		if (word, name) not in pairs:
			pairs.append((word, name))
	if not pairs:
		return ""
	if len(words) == 1:
		return " Did you mean '%s'?" % pairs[0][1]
	return " Did you mean " + ", ".join("'%s' for '%s'" % (name, word) for word, name in pairs) + "?"


def _unknown_params_refusal(function, params, accepted, aliases=None):
	"""Return the refusal for the keys of `params` not in `accepted`, or "".

	The sentence is the one the six hosts that refused an unknown parameter
	first already wrote by hand -- "Unknown params for '<fn>': <keys>.
	Accepted: <names>." -- followed by `_did_you_mean`'s pointer, so a caller
	reads the fleet one way. `function` is the canonical name the caller's
	spelling resolved to, `params` the call's params AFTER alias resolution,
	`accepted` the canonical names that function reads, and `aliases` the
	alias table the host's resolver read, so a near miss of an alias is
	answered with the canonical spelling. Both lists are sorted, so the
	answer depends on the sets, never on wire order.

	An empty string means every key is known, so a host calls this
	unconditionally and refuses only on a non-empty answer. It never
	resolves: a near miss is pointed at, and the call is still refused.
	"""
	unknown = sorted(str(key) for key in params if key not in accepted)
	if not unknown:
		return ""
	offered = ", ".join(sorted(accepted)) or "(none)"
	head = "Unknown params for '%s': %s. Accepted: %s." % (function, ", ".join(unknown), offered)
	return head + _did_you_mean(unknown, accepted, aliases)


def _missing_function_refusal(arguments, params, names, envelope_keys=("function", "params"), status_params=()):
	"""Return the refusal for a call with NO function that carries more, or "".

	A call whose top-level `function` is missing, empty or null is the status
	request -- but only when it is TRULY empty. A model that sends
	{"params": {"function": "load", ...}} or {"params": {...}} has not asked for
	the status, and answering the banner (isError false) lets it loop on a reply
	that looks like success, so the host refuses instead, in its own error
	shape. This returns the sentence and nothing else, like
	`_unknown_params_refusal`; it reads only its arguments.

	`arguments` is the raw tools/call arguments, `params` the call's params
	AFTER the host's own alias and JSON-string handling (a `p` short form or a
	stringified object has already become the dict), and `names` the callable
	functions, as a list or an already joined string, in the order the host
	wants them printed. `envelope_keys` are the argument keys that are the
	envelope, never stray: a host with the f / p short forms passes them too.
	`status_params` are the params keys a STATUS call may legitimately carry --
	max_answer_chars on every host, jenkins's documented test / probe -- and a
	call whose params hold only those is still the status request.

	An empty string means the call is the status request (nothing, or only
	envelope keys with an empty or status-only params), so a host calls this
	when its function is empty and refuses only on a non-empty answer. The two
	sentences are the ones mcp-skill and mcp-sandbox first wrote: one for a
	function sitting inside params, one for params or another key beside none.
	"""
	if not isinstance(arguments, dict):
		arguments = {}
	stray = sorted(str(key) for key in arguments if key not in envelope_keys)
	nested = isinstance(params, dict) and isinstance(params.get("function"), str)
	carried = any(key not in status_params for key in params) if isinstance(params, dict) else bool(params)
	if not (carried or stray):
		return ""
	listing = names if isinstance(names, str) else ", ".join(str(name) for name in names)
	if nested:
		return 'function is required at the top level, beside params; you passed it inside params. Call with {"function": "<name>", "params": {...}}. Functions: ' + listing + "."
	return "function is required at the top level (" + listing + "); got params/arguments without it."
# END GENERATED: 73732be985b9


# Every name the dispatcher below routes, in the order its error lists them.
# `status` is folded to "" before anything reads it, so it is not routed and is
# listed (and suggested) as the spelling of the empty call.
FORGE_FUNCTIONS = ("list", "describe", "validate", "build", "test", "clean")

# The params each function reads, canonical names (post PARAM_ALIASES). An
# unknown key is REFUSED rather than dropped: `targetz` used to build nothing
# and say so in a voice that sounded like success. `max_answer_chars` is in
# every row because the ceiling is applied to every reply (_answer_ceiling).
# `project_root` is in every row too: handle_forge_call reads it for every
# function (_select_project_root) before the config path is computed.
# The empty call (status) is not checked; it may carry max_answer_chars and
# project_root. Held to the
# handlers' actual reads and to the skill by tests/test_param_contract.py.
_RUN_PARAMS = frozenset({
	"targets", "target", "env", "filter", "ncpu", "timeout", "cwd",
	"max_answer_chars", "project_root",
})
ACCEPTED_PARAMS = {
	"list":     frozenset({"kind", "max_answer_chars", "project_root"}),
	# Without a target, describe falls back to `list`, which reads `kind`.
	"describe": frozenset({"target", "kind", "max_answer_chars", "project_root"}),
	"validate": frozenset({"path", "max_answer_chars", "project_root"}),
	"build":    _RUN_PARAMS,
	"test":     _RUN_PARAMS | {"auto_build"},
	"clean":    _RUN_PARAMS,
}


def _unknown_function_error(function: str) -> dict:
	return {"error": (
		f"unknown function: {function}. "
		"Available: list, describe, validate, build, test, clean, "
		"status (or empty for status)"
		+ _did_you_mean(function, FORGE_FUNCTIONS + ("status",))
	)}


def handle_forge_call(arguments: dict,
                      project_root: str,
                      cfg_path: str) -> dict:
	"""Route a forge_call invocation to the appropriate handler."""
	function = arguments.get("function")
	if function in (None, ""):
		function = arguments.get("f")
	if function is not None and not isinstance(function, str):
		return {"error": "function must be a string"}
	function = (function or "").strip()
	# `status` is the spelling a caller reaches for when the answer it wants is
	# the empty call's -- server status plus the loaded YAML summary. Folded to ""
	# HERE, before anything reads `function`, so it takes every one of the empty
	# call's paths below (missing config, parse error, validation errors, the
	# status reply) rather than only the last one.
	status_named = function == "status"
	if status_named:
		function = ""
	raw_params = arguments.get("params") or arguments.get("p") or {}
	try:
		params = _resolve_aliases(_ensure_dict(raw_params, "params"), PARAM_ALIASES)
		if "filter" in params:
			params["filter"] = _ensure_filter(params["filter"])
	except ValueError as exc:
		return {"error": str(exc)}

	# A call with NO function that carries params or another argument is not the
	# status request. An explicit `status` (folded above) is: it keeps whatever
	# params it carries, so the check runs only on a function that was empty.
	if not function and not status_named:
		missing = _missing_function_refusal(arguments, params, FORGE_FUNCTIONS, ("function", "params", "f", "p"), ("max_answer_chars", "project_root"))
		if missing:
			return {"error": missing}

	# A name nothing routes is answered HERE, before the config is read: the
	# answer depends on this table alone, and a caller who misspelled `build`
	# should hear that -- with the near miss -- rather than about a missing or
	# broken project-forge.yaml it never got as far as using.
	if function and function not in FORGE_FUNCTIONS:
		return _unknown_function_error(function)
	# An unknown param is answered here too, for the same reason: the answer
	# depends on the table alone, never on the config.
	refusal = _unknown_params_refusal(function, params, ACCEPTED_PARAMS[function], PARAM_ALIASES) if function else ""
	if refusal:
		return {"error": refusal}

	# params.project_root moves THIS call to a worktree of the served root. The
	# local is rebound here, before anything derives a path from it, so the
	# config, validate's path, cwd and settings.cwd all resolve against the
	# worktree; the served root (the caller's argument) stays the anchor.
	project_root, root_error, served_root = _select_project_root(
		params, project_root, cfg_path)
	if root_error:
		return {"error": root_error}

	# Load config (except for validate which loads its own)
	cfg: Dict[str, Any] = {}
	parse_error: Optional[str] = None
	validation_issues: List[ValidationIssue] = []
	abs_cfg = cfg_path if os.path.isabs(cfg_path) else os.path.join(project_root, cfg_path)
	if function != "validate":
		if not os.path.isfile(abs_cfg):
			if not function:
				return handle_status({}, abs_cfg, project_root,
				                     f"file not found: {abs_cfg}", [], served_root)
			return {"error": f"config file not found: {abs_cfg}"}
		try:
			with open(abs_cfg, "r", encoding="utf-8") as f:
				text = f.read()
			cfg = parse_yaml(text)
			validation_issues = validate_config(cfg)
		except YAMLParseError as exc:
			parse_error = str(exc)
			if not function:
				return handle_status({}, abs_cfg, project_root, parse_error, [],
				                     served_root)
			return {"error": f"YAML parse error in {abs_cfg}: {exc}"}
		except (OSError, UnicodeDecodeError) as exc:
			return {"error": f"failed to read config: {exc}"}
		err_count = sum(1 for i in validation_issues if i.level == "error")
		if err_count and function not in ("", "list", "describe"):
			detail = "\n".join(str(i) for i in validation_issues if i.level == "error")
			return {"error": f"config has {err_count} validation error(s):\n{detail}"}

	if not function:
		return handle_status(cfg, abs_cfg, project_root, None, validation_issues,
		                     served_root)

	try:
		if function == "list":
			return handle_list(cfg, params)
		if function == "describe":
			return handle_describe(cfg, params)
		if function == "validate":
			path = params.get("path", cfg_path)
			return handle_validate(path, project_root)
		if function == "build":
			return handle_build(cfg, params, project_root, cfg_path)
		if function == "test":
			return handle_test(cfg, params, project_root, cfg_path)
		if function == "clean":
			return handle_clean(cfg, params, project_root, cfg_path)
	except (ValueError, OSError) as exc:
		return {"error": str(exc)}
	except Exception as exc:
		log.exception("Unhandled exception in handler %s", _log_value(function))
		return {"error": f"Internal error in '{function}': {type(exc).__name__}: {exc}"}

	return _unknown_function_error(function)


# ===========================================================================
# MCP server
# ===========================================================================

FORGE_CALL_TOOL = {
	"name": "forge_call",
	"description": (
		"Build, test, and clean orchestration via project-forge.yaml.\n\n"
		"ABSOLUTE MANDATE -- READ THIS BEFORE YOU TYPE A SINGLE Bash COMMAND\n"
		"If `project-forge.yaml` exists in the project root, you MUST use\n"
		"`forge_call` for ALL build, test, and clean operations. NO EXCEPTIONS.\n"
		"Falling back to Bash for these operations is a VIOLATION of project\n"
		"rules, wastes the user's time, and produces inconsistent results that\n"
		"bypass the project's standardized output filtering, env overrides, and\n"
		"auto-build-of-prerequisites logic. The user has been EXPLICIT: if you\n"
		"refuse to honor this, you will be DISCONNECTED. This is not a\n"
		"suggestion. This is not a preference. This is a HARD REQUIREMENT.\n\n"
		"BANNED Bash INVOCATIONS when project-forge.yaml exists -- NO EXCEPTIONS\n"
		"You MUST NEVER invoke ANY of the following through Bash:\n"
		"  Bash(\"make ...\")                  -> forge_call function=\"build\"\n"
		"  Bash(\"make test\")                 -> forge_call function=\"test\"\n"
		"  Bash(\"make clean\")                -> forge_call function=\"clean\"\n"
		"  Bash(\"cmake --build ...\")         -> forge_call function=\"build\"\n"
		"  Bash(\"cmake -B ... && cmake --build\") -> forge_call function=\"build\"\n"
		"  Bash(\"ninja ...\")                 -> forge_call function=\"build\"\n"
		"  Bash(\"ctest ...\")                 -> forge_call function=\"test\"\n"
		"  Bash(\"npm run build\")             -> forge_call function=\"build\"\n"
		"  Bash(\"npm test\" / \"npm run test\") -> forge_call function=\"test\"\n"
		"  Bash(\"yarn build\" / \"yarn test\")  -> forge_call function=\"build\"/\"test\"\n"
		"  Bash(\"pnpm build\" / \"pnpm test\")  -> forge_call function=\"build\"/\"test\"\n"
		"  Bash(\"cargo build\")               -> forge_call function=\"build\"\n"
		"  Bash(\"cargo test\")                -> forge_call function=\"test\"\n"
		"  Bash(\"go build ...\")              -> forge_call function=\"build\"\n"
		"  Bash(\"go test ...\")               -> forge_call function=\"test\"\n"
		"  Bash(\"pytest ...\")                -> forge_call function=\"test\"\n"
		"  Bash(\"tox ...\")                   -> forge_call function=\"test\"\n"
		"  Bash(\"jest ...\")                  -> forge_call function=\"test\"\n"
		"  Bash(\"gradle build/test\")         -> forge_call function=\"build\"/\"test\"\n"
		"  Bash(\"mvn package/test\")          -> forge_call function=\"build\"/\"test\"\n"
		"  Bash(\"rm -rf build\")              -> forge_call function=\"clean\"\n"
		"  Bash(\"rm -rf dist/out/target\")    -> forge_call function=\"clean\"\n"
		"  Any wrapper script (./build.sh, ./run-tests.sh, scripts/build*, etc.)\n"
		"    that ultimately drives the build system -> forge_call.\n"
		"There is NO legitimate reason to fall back to Bash for these. If a\n"
		"target you need is missing from `project-forge.yaml`, the correct\n"
		"action is to ADD it to the YAML descriptor (or ask the user to add\n"
		"it) -- NOT to bypass forge with Bash.\n\n"
		"Wrapping the banned command in a `for` loop, a `sh -c`, an `xargs`\n"
		"pipeline, or a `$( ... )` substitution does NOT make it acceptable.\n"
		"ANY appearance of the underlying build/test driver name in a Bash\n"
		"invocation, while project-forge.yaml exists, is a VIOLATION.\n\n"
		"When this tool is NOT applicable (the ONLY exceptions)\n"
		"  - Project has NO `project-forge.yaml` at the root -> there is no MCP\n"
		"    build surface; use the project's own build command via Bash.\n"
		"  - Operation is NOT build/test/clean (e.g. starting the app for\n"
		"    manual smoke testing, one-off shell utilities) -> use Bash.\n"
		"  - File search/edit -> mcp-purity. Git -> mcp-git.\n"
		"    Code intel (C/C++/CUDA/Lua symbols) -> mcp-purity. Debug -> mcp-lldb.\n\n"
		"Why this tool exists (so you understand WHY the mandate is absolute)\n"
		"The YAML descriptor defines build/test/clean targets ONCE; forge then\n"
		"runs them with:\n"
		"  - centrally-configured output filtering (no log spam in your context)\n"
		"  - env_schema validation and per-invocation env overrides\n"
		"  - auto-building of test prerequisites (`requires:`) so tests never\n"
		"    silently run against stale artifacts\n"
		"  - consistent ncpu / timeout / cwd handling across the team\n"
		"Bash invocations bypass ALL of this and produce inconsistent results\n"
		"that the user then has to clean up. That is exactly what the user is\n"
		"trying to avoid by giving you this tool.\n\n"
		"CALLING CONVENTION -- two-level dispatch\n"
		"  Top-level keys: function, params (or aliases f, p). Nothing else.\n"
		"  All args (targets, env, filter, ncpu, timeout, cwd, auto_build) go INSIDE params.\n"
		"  WRONG: forge_call(targets=[...])    <- targets is NOT a top-level key\n"
		"  RIGHT: forge_call(function=\"build\", params={\"targets\":[\"app\"]})\n\n"
		"Functions:\n"
		"  (empty) / status -> server status + loaded YAML summary\n"
		"  list      -> list all build/test/clean targets ({kind?})\n"
		"  describe  -> show one target's commands, env_schema, requires ({target}); "
		"without a target, lists all targets with their short descriptions\n"
		"  validate  -> validate project-forge.yaml ({path?})\n"
		"  build     -> run build target(s) ({targets, env?, filter?, ncpu?, timeout?, cwd?})\n"
		"  test      -> run test target(s); auto_build=true by default builds requires first\n"
		"  clean     -> run clean target(s) ({targets, filter?})\n\n"
		"Filter: {grep, grep_context, invert_grep, head, tail} -- applied as grep then head/tail.\n"
		"  grep is a case-insensitive regex; grep_context = lines of context, head/tail = int.\n"
		"  A bare string means grep: filter=\"cases:|FAIL\" == filter={\"grep\":\"cases:|FAIL\"}.\n"
		"  filter key aliases: pattern/regex->grep, context->grep_context, invert->invert_grep.\n"
		"  filter=\"\" (any empty value) drops the target's YAML filter and shows all output.\n"
		"Aliases: target/t->targets, e->env, f->filter, j->ncpu, ab->auto_build, k/type->kind.\n\n"
		"Worktrees: every function (status too) takes project_root -- a git worktree\n"
		"  of the served root, <root>/.claude/worktrees/<name> (absolute or relative\n"
		"  to the root), with a .git FILE, not a symlink. The call then reads THAT\n"
		"  tree's project-forge.yaml and cwd resolves inside it. Anything else is\n"
		"  refused and nothing runs. A worktree cwd without it is refused.\n\n"
		"Example: function=\"test\", "
		"params={\"targets\":[\"unit\"],\"env\":{\"JEST_FILTER\":\"rtmp\"}}\n"
		"Call without 'function' (or with function=\"status\") for status.\n\n"
		"FINAL REMINDER\n"
		"If `project-forge.yaml` exists and you are about to type a build,\n"
		"test, or clean command into Bash: STOP. Call `forge_call` instead.\n"
		"Every single time. No shortcuts. No \"just this once.\" The user has\n"
		"made it crystal clear: bypass this tool and you lose your access."
	),
	"inputSchema": {
		"type": "object",
		"properties": {
			"function": {
				"type": "string",
				"description": (
					"Function name: list, describe, validate, build, test, clean, "
					"status, or empty for status. Alias: 'f'. REQUIRED at the top "
					"level, beside params, whenever anything else is sent (omit "
					"both function and params only for the status reply)."
				),
			},
			"params": {
				"type": "object",
				"description": (
					"Function parameters -- all args go here, NOT at top level. "
					"build/test/clean: {targets, env?, filter?, ncpu?, timeout?, cwd?, auto_build?}. "
					"filter is {grep, grep_context, invert_grep, head, tail}, or a bare string "
					"meaning grep. "
					"list: {kind?}. describe: {target?} (omit target to list all). validate: {path?}. "
					"Every function also takes max_answer_chars (default "
					f"{DEFAULT_MAX_CHARS}; <= 0 = no cut; test keeps the tail) "
					"and project_root (a worktree under <root>/.claude/worktrees/). "
					"Alias: 'p'."
				),
			},
		},
		"required": [],
		"additionalProperties": False,
	},
}


# How many tool calls may be in flight at once. This is a QUEUEING cap, not a
# safety one — what makes concurrency safe is the state audit written up in
# run() — so a low number only buys fewer builds thrashing the same cores, and a
# high number only costs that. What the number does NOT affect is whether the
# server keeps reading: the stdin reader owns a thread OUTSIDE this pool, so
# saturating it delays queued CALLS and can never make the server deaf. That
# split is the entire point of the two executors below.
# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
# BEGIN GENERATED: _mcp_concurrency.py :: MAX_INFLIGHT_REQUESTS
MAX_INFLIGHT_REQUESTS = 8
# END GENERATED: 0ffae9f02744


class McpServer:
	"""Minimal MCP server over stdio (JSON-RPC 2.0, one JSON object per line)."""

	PROTOCOL_VERSION = "2024-11-05"

	def __init__(self, project_root: str, cfg_path: str):
		self.project_root = os.path.realpath(project_root)
		self.cfg_path = cfg_path

	async def run(self) -> None:
		loop = asyncio.get_running_loop()
		log.info("MCP server starting, project_root=%s, cfg=%s",
		         self.project_root, self.cfg_path)
		# TWO executors, and one task per request, on purpose. This loop used to
		# call the handler INLINE on the very thread it awaited readline on, so a
		# single command froze the whole server for its duration — and here that
		# duration is `timeout`, which defaults to 600s PER COMMAND and then
		# multiplies over a target's command list, a call's target list, and any
		# auto_build prerequisites pulled in ahead of a test. A `forge_call test`
		# on a real project is exactly that multi-minute call: the ORDINARY case,
		# not the error path. Meanwhile every other request sat unread in the
		# pipe, timed out client-side (~60s, an order of magnitude sooner), and
		# was finally answered in a burst against ids the client had already
		# abandoned. From the caller's chair that is a dead server, and a restart
		# was the only lever they had.
		#
		# One shared pool would not do. If the reader borrowed a worker thread,
		# MAX_INFLIGHT_REQUESTS concurrent builds would leave nothing to read
		# with and the deafness would be back, just behind a higher threshold.
		#
		# Concurrent handlers are safe here — audited, not assumed:
		#   * no `global` anywhere, and no cache or memo of any kind;
		#   * every module-level name is either read-only (PARAM_ALIASES,
		#     FILTER_ALIASES, DANGEROUS_PATTERNS, TOP_LEVEL_KEYS, TARGET_KINDS —
		#     only ever read via `in`, `.get` and iteration; _resolve_aliases
		#     copies into a fresh dict rather than editing the table) or a
		#     compiled regex (_DANGEROUS_RE, INTERP_RE), which are re-entrant;
		#   * project-forge.yaml is NOT parsed once and shared: handle_forge_call
		#     re-reads and re-parses it per call and YAMLParser is instantiated
		#     per parse, so each handler owns its own cfg dict and its own parser;
		#   * this instance holds two strings, both written in __init__ before the
		#     loop starts and never reassigned. The root is per CALL now
		#     (params.project_root may name a worktree), but that choice lives in
		#     handle_forge_call's local `project_root` only: self.project_root is
		#     the anchor the worktree is checked against and is never rebound, so
		#     one call's worktree cannot leak into another's;
		#   * run_command holds its Popen in a local — no shared handle; the one
		#     other reference is its OWN request's _Reclaim (R-0006), made per
		#     request in _serve and lock-guarded — and the
		#     working directory travels as a Popen argument, because nothing in
		#     this file calls os.chdir. os.environ is only ever .copy()'d, never
		#     written, so no handler can perturb another's environment either.
		# Two concurrent calls aimed at the same build tree can of course still
		# fight over that tree, but that is the caller's YAML and the caller's
		# choice, not state this process shares behind their back.
		reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="forge-stdin")
		workers = ThreadPoolExecutor(max_workers=MAX_INFLIGHT_REQUESTS,
		                             thread_name_prefix="forge-call")
		inflight: set = set()
		by_id: dict = {}  # R-0006: request id -> its in-flight task
		try:
			while True:
				try:
					line = await loop.run_in_executor(reader, sys.stdin.readline)
				except (OSError, ValueError) as exc:
					# ValueError is what a stdin closed from under us raises.
					# Unguarded, either one unwound straight out of run() and
					# past main(), skipping the shutdown below.
					log.warning("stdin read failed, shutting down: %s", exc)
					break
				if not line:
					break
				line = line.strip()
				if not line:
					continue
				try:
					msg = _strict_loads(line)
				except json.JSONDecodeError as exc:
					# Answering is not optional: the bare `continue` that used to
					# stand here left the caller's request id unanswered until it
					# timed out, for a fault the caller could have seen at once.
					log.warning("Invalid JSON: %s", exc)
					self._write(self._error(None, -32700, f"Parse error: {exc}"))
					continue
				if not isinstance(msg, dict):
					# `5` on a line is valid JSON. It used to reach msg.get() and
					# take the process down with an AttributeError that escaped
					# run() — and an MCP client does not respawn a dead stdio
					# server, so one malformed line cost the whole session.
					log.warning("Request was %s, not an object", type(msg).__name__)
					self._write(self._error(
						None, -32600,
						"Invalid Request: expected a JSON object, got "
						f"{type(msg).__name__}"))
					continue
				# F12/CWE-532: log protocol structure only, never payload
				# values (params.content / result text can carry file contents).
				# Defensive: params/arguments may be a non-dict on a malformed
				# message; this is a debug log and must never crash the loop.
				_p = msg.get("params")
				_p = _p if isinstance(_p, dict) else {}
				_args = _p.get("arguments")
				_args = _args if isinstance(_args, dict) else {}
				log.debug(
					"<- method=%s id=%s fn=%s keys=%s",
					_log_value(msg.get("method")), _log_value(msg.get("id")),
					_log_value(_p.get("name")), _log_value(list(_args.keys())),
				)
				# R-0006: a cancel is handled HERE, on the loop thread and
				# before anything is dispatched -- never as a task of its own,
				# which a saturated pool would queue behind the very request it
				# names. It is a notification, so nothing is written back.
				if (msg.get("method") == "notifications/cancelled"
						and msg.get("id") is None):
					self._cancel_request(msg.get("params"), by_id)
					continue
				task = loop.create_task(self._serve(loop, workers, msg))
				# Held so the loop keeps a strong reference — an unreferenced
				# task can be garbage-collected mid-flight — and so shutdown has
				# something to cancel.
				inflight.add(task)
				task.add_done_callback(inflight.discard)
				self._track_request(msg, task, by_id)
		finally:
			for task in inflight:
				task.cancel()
			reader.shutdown(wait=False)
			workers.shutdown(wait=False)
			log.info("MCP server shutting down")

	# R-0006: notifications/cancelled. Hand-written in every server on purpose
	# -- ADR 0012 keeps the transport tier per server -- and held to one shape
	# by tests/test_cancel.py and the smoke harness's cancel checks.
	@staticmethod
	def _request_key(value):
		"""`value` as an in-flight registry key, or None if it cannot be one.

		A JSON-RPC id is a string or an integer. A bool is refused although
		Python calls it an int: True == 1 and they hash alike, so accepting it
		would let `requestId: true` cancel request 1. A float is refused for
		the same reason (1.0 == 1), and anything else is not an id.
		"""
		if isinstance(value, bool):
			return None
		if isinstance(value, (str, int)):
			return value
		return None

	def _track_request(self, msg: dict, task, by_id: dict) -> None:
		"""Register `task` under its request id; forget it once it is done.

		`initialize` is never registered, so the handshake cannot be cancelled.
		"""
		if msg.get("method") == "initialize":
			return
		key = self._request_key(msg.get("id"))
		if key is None:
			return
		by_id[key] = task

		def _forget(done) -> None:
			# Only while the slot is still THIS task: a client that reused the
			# id for a newer request owns it now.
			if by_id.get(key) is done:
				del by_id[key]

		task.add_done_callback(_forget)

	def _cancel_request(self, params, by_id: dict) -> None:
		"""notifications/cancelled, on the loop thread. Never replies.

		An unknown, finished or malformed requestId is ignored silently: the
		request may simply have finished before the notice arrived. The reply
		is what this suppresses, and the cancel lands in _serve, whose
		CancelledError arm kills the build or test child the worker thread is
		waiting on (R-0006 phase 2, the `kill` reclaim class).
		"""
		if not isinstance(params, dict):
			return
		key = self._request_key(params.get("requestId"))
		if key is None:
			return
		task = by_id.get(key)
		if task is not None:
			log.debug("cancelling id=%s", _log_value(key))
			task.cancel()

	async def _serve(self, loop, workers: ThreadPoolExecutor, msg: dict) -> None:
		"""One request, from dispatch to written reply. Runs as its own task."""
		# R-0006 phase 2: this request's children, published into the context
		# the worker thread runs in. The task already owns a private copy of the
		# context, so the set() is invisible to every other request, and
		# copy_context().run carries it across -- a thread starts with a fresh
		# context, so without it run_command would see None.
		reclaim = _Reclaim()
		_REQUEST_RECLAIM.set(reclaim)
		ctx = contextvars.copy_context()
		try:
			response = await loop.run_in_executor(
				workers, ctx.run, self._handle_message, msg)
		except asyncio.CancelledError:
			# notifications/cancelled (or shutdown). The worker thread is still
			# blocked in communicate(); killing the child's group is what lets it
			# return, and whatever it returns is discarded. Re-raised, so no
			# reply is written.
			reclaim.cancel(loop)
			raise
		except Exception as exc:  # noqa: BLE001 — CancelledError is a BaseException
			# Deliberately Exception, not BaseException: cancellation on shutdown
			# must propagate rather than be reported back as an internal error.
			log.exception("Unhandled exception while handling message")
			response = self._error(
				msg.get("id"), -32603,
				f"Internal error: {type(exc).__name__}: {exc}"
			)
		if response is not None:
			self._write(response)

	def _write(self, response: dict) -> None:
		"""Serialize and emit one JSON-RPC message.

		Called only from the event-loop thread: handlers run in the worker pool,
		but `_serve` resumes on the loop after its await, so two replies can
		never interleave mid-line and this needs no lock.
		"""
		try:
			out = _strict_dumps(response)
		except (TypeError, ValueError) as exc:
			# A reply that cannot be serialised is still a reply the caller is
			# waiting for; sending -32603 beats leaving the id dangling.
			log.exception("Response was not JSON-serialisable")
			out = _strict_dumps(self._error(response.get("id"), -32603,
			                                f"Response not serialisable: {exc}"))
		# F12/CWE-532: structure only (id + outcome), no body.
		log.debug(
			"-> id=%s %s", _log_value(response.get("id")),
			"error" if "error" in response else "ok",
		)
		try:
			sys.stdout.write(out + "\n")
			sys.stdout.flush()
		except (BrokenPipeError, OSError) as exc:
			# A client that hung up mid-reply must not kill the process: other
			# handlers may still be mid-command, and unguarded this escaped
			# run() as an exception rather than the clean shutdown that follows
			# from the reader seeing EOF.
			log.warning("stdout write failed: %s", exc)

	def _handle_message(self, msg: dict) -> Optional[dict]:
		msg_id = msg.get("id")
		method = msg.get("method", "")
		params = msg.get("params") or {}
		if msg_id is None:
			log.debug("Notification: %s", _log_value(method))
			return None
		if method == "initialize":
			return self._result(msg_id, {
				"protocolVersion": self.PROTOCOL_VERSION,
				"serverInfo": {"name": "mcp-forge", "version": "1.0.0"},
				"capabilities": {"tools": {}},
			})
		if method == "ping":
			return self._result(msg_id, {})
		if method == "tools/list":
			return self._result(msg_id, {"tools": [FORGE_CALL_TOOL]})
		if method == "tools/call":
			return self._handle_tool_call(msg_id, params)
		return self._error(msg_id, -32601, f"Method not found: {method}")

	def _handle_tool_call(self, msg_id: Any, params: dict) -> dict:
		tool_name = params.get("name", "")
		arguments = params.get("arguments") or {}
		if tool_name != "forge_call":
			return self._error(msg_id, -32602, f"Unknown tool: {tool_name}")
		if isinstance(arguments, str):
			try:
				arguments = _strict_loads(arguments)
			except json.JSONDecodeError:
				pass
		if not isinstance(arguments, dict):
			return self._result(msg_id, {
				"content": [{"type": "text", "text":
					f"'arguments' must be an object; got {type(arguments).__name__}."}],
				"isError": True,
			})
		try:
			result = handle_forge_call(arguments, self.project_root, self.cfg_path)
		except Exception as exc:
			log.exception("Unhandled exception in handle_forge_call")
			result = {"error": f"Internal server error: {type(exc).__name__}: {exc}"}
		is_error = "error" in result
		text = result.get("__raw_text__") or result.get("error", "")
		# The WHOLE reply, error text included: it is the one string the caller
		# receives, so it is the one string the ceiling can honestly bound.
		max_chars, bias = _answer_ceiling(arguments)
		text = _cap_text(text, max_chars, bias)
		return self._result(msg_id, {
			"content": [{"type": "text", "text": text}],
			"isError": is_error,
		})

	# Refresh: python3 Scripts/amalgamate.py -- do not edit inside the region (§8).
	# BEGIN GENERATED: _mcp_json.py :: _result, _error
	@staticmethod
	def _result(msg_id: Any, result: Any) -> dict:
		return {"jsonrpc": "2.0", "id": msg_id, "result": result}

	@staticmethod
	def _error(msg_id: Any, code: int, message: str) -> dict:
		return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}
	# END GENERATED: be0c80f0db9f


# ===========================================================================
# CLI
# ===========================================================================

def main() -> None:
	parser = argparse.ArgumentParser(
		description="MCP-Forge: build and test orchestration MCP server"
	)
	parser.add_argument("--project-root", required=True,
	                    help="Project root directory")
	parser.add_argument("--config", default="project-forge.yaml",
	                    help="YAML config path (relative to project root or absolute, "
	                         "default: project-forge.yaml)")
	parser.add_argument("--debug", action="store_true",
	                    help="Enable debug logging to stderr")
	parser.add_argument("--log-file", help="Log to file (implies --debug)")
	args = parser.parse_args()

	_configure_logging(args.debug, args.log_file)

	if not os.path.isdir(args.project_root):
		print(f"Error: project root is not a directory: {args.project_root}",
		      file=sys.stderr)
		sys.exit(1)

	server = McpServer(args.project_root, args.config)
	asyncio.run(server.run())
	# stdin is closed, so the client is gone. Handler threads live in the
	# server's own executors rather than the loop's default one, so asyncio does
	# not join them on the way out of asyncio.run — but concurrent.futures
	# registers an atexit hook that WOULD, and a handler sitting in
	# proc.communicate() would hold this process open for the rest of its
	# timeout, 600s by default, long after there is anyone left to answer. Every
	# reply is flushed as it is written and logging flushes per record, so there
	# is nothing buffered left to drain.
	os._exit(0)


if __name__ == "__main__":
	main()
