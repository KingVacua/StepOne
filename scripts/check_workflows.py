#!/usr/bin/env python3
"""Check GitHub workflow files for the CI mistakes listed in ci-causes.md.

Usage:
    python3 scripts/check_workflows.py <repo-checkout> [--repo-name owner/name]

Output: one line per finding, `repo/file.yml:line: P<n> what is wrong and how to
fix it`, then a count. Exit 1 when there are findings, 0 when clean.

Rules:
    P1 A check must match a marker, not exact content text.
    P2 Every `uses:` action must be pinned to a full 40-character commit SHA.
    P3 Every pip requirement must be pinned with `==`.
    P4 Every shell script a workflow runs must be mode 100755 in git.
    P5 A later step that needs an earlier step must check that it ran.
    P6 A test job must run where its package is importable.
    P7 A `paths:` filter must include the test files it gates.
    P8 A step that needs a token must fail when the token is empty.

Plain Python 3, no third-party packages. The reader below handles only the
subset of YAML that GitHub workflows use: block maps, block lists, `|` and `>`
blocks, quoted scalars and flow lists.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys


class Rec:
    """One meaningful line of YAML."""

    __slots__ = ("indent", "text", "line", "block")

    def __init__(self, indent, text, line, block=None):
        self.indent = indent
        self.text = text
        self.line = line
        self.block = block


class Doc:
    def __init__(self, data, lines):
        self.data = data
        self.lines = lines

    def line(self, path, default=1):
        p = path
        while True:
            if p in self.lines:
                return self.lines[p]
            if not p:
                return default
            p = p[:-1]


def _strip_comment(text):
    out = []
    quote = None
    for ch in text:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _split_flow(text):
    parts, buf, quote = [], [], None
    for ch in text:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if "".join(buf).strip():
        parts.append("".join(buf))
    return [p.strip() for p in parts]


def _scalar(text):
    t = text.strip()
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        return [] if not inner else [_scalar(p) for p in _split_flow(inner)]
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
        body = t[1:-1]
        if t[0] == "'":
            return body.replace("''", "'")
        return body.replace('\\"', '"').replace("\\n", "\n")
    return t


def _parse_map(recs, idx, indent, path, lines):
    result = {}
    while idx < len(recs) and recs[idx].indent == indent and not recs[idx].text.startswith("- "):
        rec = recs[idx]
        m = re.match(r"^([^:]+):(?:[ ](.*))?$", rec.text)
        if not m:
            idx += 1
            continue
        key = m.group(1).strip().strip("\"'")
        rest = m.group(2)
        lines[path + (key,)] = rec.line
        if rec.block is not None:
            result[key] = rec.block
            lines[path + (key, "#block")] = rec.line + 1
            idx += 1
            continue
        if rest is None or rest.strip() == "":
            if idx + 1 < len(recs) and recs[idx + 1].indent > indent:
                child, idx = _parse_block(recs, idx + 1, recs[idx + 1].indent, path + (key,), lines)
                result[key] = child
            else:
                result[key] = None
                idx += 1
            continue
        result[key] = _scalar(rest)
        idx += 1
    return result, idx


def _parse_list(recs, idx, indent, path, lines):
    result = []
    while idx < len(recs) and recs[idx].indent == indent and recs[idx].text.startswith("-"):
        rec = recs[idx]
        item_path = path + (len(result),)
        text = rec.text[1:].lstrip()
        if text == "":
            if idx + 1 < len(recs) and recs[idx + 1].indent > indent:
                child, idx = _parse_block(recs, idx + 1, recs[idx + 1].indent, item_path, lines)
                result.append(child)
            else:
                result.append(None)
                idx += 1
            continue
        if re.match(r"^[^:]+:(?:[ ].*)?$", text):
            # A list item that starts a mapping: `- name: value`.
            lines[item_path] = rec.line
            recs[idx] = Rec(indent + 2, text, rec.line, rec.block)
            child, idx = _parse_map(recs, idx, indent + 2, item_path, lines)
            result.append(child)
            continue
        result.append(_scalar(text))
        lines[item_path] = rec.line
        idx += 1
    return result, idx


def _parse_block(recs, idx, indent, path, lines):
    if idx >= len(recs):
        return None, idx
    if recs[idx].text.startswith("- "):
        return _parse_list(recs, idx, indent, path, lines)
    return _parse_map(recs, idx, indent, path, lines)


def load_yaml(text):
    raw = text.replace("\r\n", "\n").split("\n")
    recs = []
    i = 0
    while i < len(raw):
        line = _strip_comment(raw[i])
        if not line.strip():
            i += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        content = line.strip()
        lineno = i + 1
        marker = None
        m = re.search(r":\s*([|>])[+-]?\s*$", content)
        if m is None:
            m = re.match(r"^-[ ]*([|>])[+-]?\s*$", content)
        if m is not None:
            marker = m.group(1)
            body = []
            j = i + 1
            base = None
            while j < len(raw):
                nxt = raw[j]
                if not nxt.strip():
                    body.append("")
                    j += 1
                    continue
                ind = len(nxt) - len(nxt.lstrip(" "))
                if ind <= indent:
                    break
                if base is None:
                    base = ind
                body.append(nxt[base:] if ind >= base else nxt.lstrip(" "))
                j += 1
            while body and not body[-1].strip():
                body.pop()
            if marker == ">":
                block = " ".join(b.strip() for b in body if b.strip())
            else:
                block = "\n".join(body)
            recs.append(Rec(indent, content, lineno, block + "\n"))
            i = j
            continue
        recs.append(Rec(indent, content, lineno))
        i += 1

    lines = {}
    if not recs:
        return Doc({}, lines)
    data, _ = _parse_block(recs, 0, recs[0].indent, (), lines)
    return Doc(data if isinstance(data, dict) else {}, lines)
