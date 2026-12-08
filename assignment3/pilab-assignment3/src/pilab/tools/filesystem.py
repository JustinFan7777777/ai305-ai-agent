"""Bounded repository inspection and byte-preserving, syntax-checked edits."""

import json
import os
import stat
import tempfile
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

from pydantic import Field

from pilab.tools.base import Tool, ToolArguments

IGNORED = {
    ".git",
    ".pilab",
    ".venv",
    "venv",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    ".mypy_cache",
    ".uv-cache",
    ".DS_Store",
}
MAX_MATCHES = 80


def excluded(path: Path) -> bool:
    # Virtual environments can have arbitrary names. Recognize their standard
    # marker while pruning, so lookup, snapshots and verification see the same files.
    return path.name in IGNORED or (
        not path.is_symlink() and path.is_dir() and (path / "pyvenv.cfg").is_file()
    )


def project_entries(root: Path):
    """Prune state before descending. Never follow symlinked directories."""
    for directory, folders, files in os.walk(root, followlinks=False):
        parent = Path(directory)
        folders[:] = sorted(n for n in folders if not excluded(parent / n))
        for name in [*folders, *sorted(set(files) - IGNORED)]:
            path = parent / name
            if path.is_symlink() or path.is_file():
                yield path


def resolve_file(workspace: Path, path: str) -> Path:
    raw = Path(path)
    if raw.is_absolute():
        raise ValueError("Use a workspace-relative path.")
    target = (workspace / raw).resolve()
    if not target.is_relative_to(workspace.resolve()):
        raise ValueError("Path escapes the workspace.")
    return target


class ReadArguments(ToolArguments):
    path: str = Field(min_length=1)
    offset: int = Field(default=1, ge=1)
    limit: int = Field(default=60, ge=1, le=200)


class WriteArguments(ToolArguments):
    path: str = Field(min_length=1)
    content: str


class EditArguments(ToolArguments):
    path: str = Field(min_length=1)
    old_text: str = Field(min_length=1)
    new_text: str


class FindArguments(ToolArguments):
    pattern: str = Field(min_length=1)


class SearchArguments(ToolArguments):
    query: str = Field(min_length=1)


class WorkspaceTool(Tool):
    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()


class ReadTool(WorkspaceTool):
    name = "read"
    description = "Read UTF-8 lines, numbered from 1. Follow next_offset for the next page."
    arguments_type = ReadArguments

    def execute(self, arguments: ReadArguments) -> str:
        path = resolve_file(self.workspace, arguments.path)
        start = arguments.offset - 1
        page, total = [], 0
        # newline="" keeps the exact terminators required by a subsequent edit.
        # Stream physical lines; retain only the requested page while counting.
        with path.open(encoding="utf-8", newline="") as stream:
            for total, line in enumerate(stream, 1):
                if start < total <= start + arguments.limit:
                    page.append(line)
        if start >= max(1, total):
            raise ValueError(f"Offset {arguments.offset} exceeds {total} lines.")
        end = start + len(page)
        return json.dumps(
            dict(
                path=arguments.path,
                content="".join(page),
                start_line=start + 1 if total else 0,
                end_line=end,
                total_lines=total,
                next_offset=end + 1 if end < total else None,
                lines=[{"line": n, "text": s.rstrip("\r\n")} for n, s in enumerate(page, start + 1)],
            )
        )


def save_text(path: Path, content: str, requested: str) -> str:
    data = content.encode("utf-8")
    if ".py" in {path.suffix.lower(), Path(requested).suffix.lower()}:
        # Compile the exact bytes that would reach the interpreter, including any
        # encoding declaration. No code runs and no .pyc is created.
        compile(data, str(path), "exec")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            if path.exists():
                tmp.chmod(stat.S_IMODE(path.stat().st_mode))
            # Replace only after validation and the complete write. A rejected
            # edit cannot leave a partly written file or a changed line ending.
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    return json.dumps({"path": requested, "bytes_written": len(data)})


class WriteTool(WorkspaceTool):
    name = "write"
    description = "Create or replace a complete UTF-8 file. Validate Python syntax before saving."
    arguments_type = WriteArguments

    def execute(self, arguments: WriteArguments) -> str:
        return save_text(resolve_file(self.workspace, arguments.path), arguments.content, arguments.path)


class EditTool(WorkspaceTool):
    name = "edit"
    description = "Replace one exact, nonempty substring. Include nearby context to make it unique."
    arguments_type = EditArguments

    def execute(self, arguments: EditArguments) -> str:
        path = resolve_file(self.workspace, arguments.path)
        source = path.read_bytes().decode("utf-8")
        old = arguments.old_text
        first = source.find(old)
        # Count overlapping matches as well: 'aa' is ambiguous in 'aaa'.
        if first < 0 or source.find(old, first + 1) >= 0:
            count = 0
            pos = first
            while pos >= 0:
                count += 1
                pos = source.find(old, pos + 1)
            raise ValueError(f"Expected one exact match; match_count={count}")
        return save_text(
            path, source[:first] + arguments.new_text + source[first + len(old) :], arguments.path
        )


def bounded(matches):
    items = []
    for item in matches:
        if len(items) == MAX_MATCHES:
            return json.dumps({"matches": items, "truncated": True})
        items.append(item)
    return json.dumps({"matches": items, "truncated": False})


class FindTool(WorkspaceTool):
    name = "find_files"
    description = "Find workspace-relative paths by filename glob, including **. Reports truncation."
    arguments_type = FindArguments

    def execute(self, arguments: FindArguments) -> str:
        pattern = arguments.pattern
        if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            raise ValueError("Use a workspace-relative glob without '..'.")
        prefix = []
        for part in Path(pattern).parts:
            if any(c in part for c in "*?["):
                break
            prefix.append(part)
        if prefix:
            resolve_file(self.workspace, str(Path(*prefix)))
        segments = Path(pattern).parts
        if not segments:
            raise ValueError("Use a nonempty filename pattern")

        def matches(relative):
            if len(segments) == 1 and "/" not in pattern:
                return fnmatchcase(relative.name, segments[0])
            parts = relative.parts

            @cache
            def match(i, j):
                if i == len(segments):
                    return j == len(parts)
                # A globstar consumes zero or more whole segments. A normal
                # wildcard consumes exactly one, keeping directory prefixes anchored.
                if segments[i] == "**":
                    return match(i + 1, j) or (j < len(parts) and match(i, j + 1))
                return j < len(parts) and fnmatchcase(parts[j], segments[i]) and match(i + 1, j + 1)

            return match(0, 0)

        return bounded(
            str(p.relative_to(self.workspace))
            for p in project_entries(self.workspace)
            if matches(p.relative_to(self.workspace))
            and p.resolve().is_relative_to(self.workspace)
            and p.is_file()
        )


class SearchTool(WorkspaceTool):
    name = "search_code"
    description = "Find literal text in UTF-8 project files. Return relative path, line number and line."
    arguments_type = SearchArguments

    def execute(self, arguments: SearchArguments) -> str:
        def matches():
            for path in project_entries(self.workspace):
                if path.is_symlink():
                    continue
                try:
                    with path.open(encoding="utf-8") as source:
                        for number, line in enumerate(source, 1):
                            position = line.find(arguments.query)
                            if position >= 0:
                                text = line.rstrip("\r\n")
                                # Include the match even when it falls beyond the preview width.
                                start = max(0, min(position, len(text) - 1000))
                                yield {
                                    "path": str(path.relative_to(self.workspace)),
                                    "line": number,
                                    "text": text[start : start + 1000],
                                    "line_truncated": len(text) > 1000,
                                }
                except (UnicodeDecodeError, OSError):
                    continue

        return bounded(matches())
