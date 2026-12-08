"""Final-state behavior checks and a diff against the untouched input project."""

import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import tempfile
from pathlib import Path

from pydantic import Field

from pilab.tools.base import ToolArguments
from pilab.tools.filesystem import excluded, project_entries, resolve_file
from pilab.tools.shell import BashArguments, BashTool


class Check(ToolArguments):
    command: str = Field(min_length=1)
    expected_stdout: str | None = None
    expected_exit: int = 0
    preserve_output: bool = False


class Contract(ToolArguments):
    allowed_paths: list[str] = Field(description="Exact editable paths explicitly authorized by the task.")
    checks: list[Check] = Field(
        min_length=1,
        description="Behavior tests for the final code. Use "
        "expected_stdout, a self-checking command, or preserve_output.",
    )


def explicit_scope(task):
    # Recognize explicit lists only. If the remaining text is prose, let the
    # model register the full contract instead of silently dropping some paths.
    header = re.search(
        r"\b(?:(?:change|edit|modify|touch|update)\s+only\b|"
        r"only\s+(?:change|edit|modify|touch|update)\b|allowed\s+(?:paths|files)\s*:)",
        task,
        re.I,
    )
    if not header:
        return None
    tail = task[header.end() :].strip()
    if not tail:
        return None
    bullet = r"^\s*[-*]\s+(.+?)\s*$"
    if re.match(bullet, tail.splitlines()[0]):
        items = []
        for line in tail.splitlines():
            match = re.match(bullet, line)
            if not match:
                break
            items.append(match[1])
    else:
        items = [re.split(r"[.!?](?=\s|$)|[;\n]", tail, maxsplit=1)[0]]
    paths = set()
    for item in items:
        # shlex preserves quoted paths with spaces or commas. Only accept
        # unambiguous separators between path tokens.
        lexer = shlex.shlex(item, posix=True, punctuation_chars=",")
        lexer.quotes += chr(96)
        lexer.whitespace_split = True
        lexer.commenters = ""
        want_path = True
        try:
            for token in lexer:
                if token == "," or token.lower() == "and":
                    want_path = True
                elif want_path:
                    paths.add(str(Path(token)))
                    want_path = False
                else:
                    return None
        except ValueError:
            return None
    return paths or None


def entry_signature(path):
    if path.is_symlink():
        return "link", os.readlink(path)
    with path.open("rb") as f:
        return "file", hashlib.file_digest(f, "sha256").hexdigest(), path.stat().st_mode & 0o777


class Delivery:
    def __init__(self, workspace, prompt, session=None):
        self.workspace = workspace.resolve()
        self.prompt = prompt
        self.session = session
        self.scope = explicit_scope(prompt)
        self.checks = []
        self.tmp = None
        self.final_record = None

    def _copy(self, src, dest):
        def ignore(directory, entries):
            return {n for n in entries if excluded(Path(directory, n)) or Path(directory, n) == self.session}

        shutil.copytree(src, dest, symlinks=True, ignore=ignore)

    def start(self):
        if self.tmp is None:
            self.tmp = tempfile.TemporaryDirectory(prefix="pilab-baseline-")
            self.baseline = Path(self.tmp.name) / "original"
            self._copy(self.workspace, self.baseline)

    def register(self, allowed_paths, checks):
        paths = {str(resolve_file(self.workspace, p).relative_to(self.workspace)) for p in allowed_paths}
        if self.scope is not None and paths != self.scope:
            raise ValueError(f"Allowed paths must match the task: {sorted(self.scope)}")
        self.start()
        self.scope = paths
        self.checks = [Check.model_validate(c) for c in checks]
        return "Final checks registered. Use edit for precise changes and bash for feedback."

    def _run(self, root, command):
        # A behavior check may write caches or test data. Execute it on a fresh
        # copy so its side effects cannot repair the submission or mask a diff.
        with tempfile.TemporaryDirectory(prefix="pilab-check-") as temporary:
            sandbox = Path(temporary) / "project"
            self._copy(root, sandbox)
            # copytree preserves the literal symlink for the delivery diff. For
            # execution, an absolute link into the original project must instead
            # point at this particular replay copy, including on the baseline run.
            for entry in project_entries(sandbox):
                if entry.is_symlink():
                    target = Path(os.readlink(entry))
                    if target.is_absolute() and target.is_relative_to(self.workspace):
                        local = sandbox / target.relative_to(self.workspace)
                        entry.unlink()
                        entry.symlink_to(os.path.relpath(local, entry.parent))
            answer = BashTool(sandbox).execute(BashArguments(command=command), fingerprint=True)
            return json.loads(answer.content)

    def assess(self, model_complete):
        if self.tmp is None:
            return None
        paths = [
            {p.relative_to(root): entry_signature(p) for p in project_entries(root) if p != self.session}
            for root in (self.baseline, self.workspace)
        ]
        before, after = paths
        changes, diff = {}, []
        for rel in sorted(before.keys() | after.keys()):
            if before.get(rel) == after.get(rel):
                continue
            label = rel.as_posix()
            kind = "added" if rel not in before else "deleted" if rel not in after else "modified"
            changes[label] = kind
            lines = []
            for root, entries in [(self.baseline, before), (self.workspace, after)]:
                p = root / rel
                if rel not in entries:
                    lines.append([])
                elif p.is_symlink():
                    lines.append([f"symlink -> {os.readlink(p)}\n"])
                else:
                    try:
                        lines.append(p.read_bytes().decode("utf-8").splitlines(keepends=True))
                    except UnicodeDecodeError:
                        lines.append([f"binary sha256 {entries[rel][1]}\n"])
            diff.append(f"diff {kind} {label}\n")
            diff.extend(difflib.unified_diff(*lines, fromfile="a/" + label, tofile="b/" + label))
        checks = []
        for test in self.checks:
            row = test.model_dump()
            try:
                obs = self._run(self.workspace, test.command)
                ok = obs["exit_code"] == test.expected_exit and not obs["timed_out"]
                if test.expected_stdout is not None:
                    expected = test.expected_stdout.encode()
                    candidates = [expected]
                    if expected and not expected.endswith(b"\n"):
                        candidates.append(expected + b"\n")
                    ok &= obs["stream_sha256"]["stdout"] in {
                        hashlib.sha256(value).hexdigest() for value in candidates
                    }
                if test.preserve_output:
                    original = self._run(self.baseline, test.command)
                    row["original"] = original
                    ok &= (
                        not original["timed_out"]
                        and original["exit_code"] == obs["exit_code"]
                        and original["stream_sha256"] == obs["stream_sha256"]
                    )
                row.update(**obs, passed=ok)
            except Exception as exc:
                row.update(passed=False, error=str(exc))
            checks.append(row)
        unexpected = sorted(set(changes) - (self.scope or set()))
        return {
            "task": self.prompt,
            "allowed_paths": sorted(self.scope) if self.scope is not None else None,
            "changes": changes,
            "unexpected_files": unexpected,
            "checks": checks,
            "diff": "".join(diff),
            "accepted": bool(
                model_complete
                and checks
                and all(c["passed"] for c in checks)
                and self.scope is not None
                and not unexpected
            ),
        }

    def finish(self, model_complete):
        try:
            # A reviewed final turn has no intervening model/tool operations.
            # Reuse only that exact record. Errors and exhausted runs are checked
            # here against the final files and retain their unsuccessful status.
            if model_complete and self.final_record is not None:
                return self.final_record
            return self.assess(model_complete)
        finally:
            if self.tmp is not None:
                self.tmp.cleanup()
