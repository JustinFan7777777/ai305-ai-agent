"""Run: uv run --no-sync python lab8_edit.py"""

import ast
import json
from pathlib import Path

from lab8_common import bash, checked_path, new_workspace, read_file


def edit_file(root: Path, path: str, old_text: str, new_text: str) -> dict:
    # TODO: Resolve path with checked_path and read the current UTF-8 text.
    # Reject empty old_text. If text.count(old_text) is not 1, return
    # {"error": "match_count", "matches": count} without writing.
    # Replace once. For .py files, call ast.parse(updated, filename=path)
    # before writing; on SyntaxError return error="syntax_error", line,
    # and message. A rejected edit must leave the file unchanged.
    # Write valid text and return {"edited": path}.
    
    # Resolve the path and check if the file exists
    target = checked_path(root, path)

    # Read the current text of the file
    text = target.read_text(encoding="utf-8")

    # Check if old_text is empty
    if old_text:
        # Count occurrences of old_text in the current text
        matches = text.count(old_text)
    else:
        # Reject empty old_text
        matches = 0

    # If matches is not 1, return an error
    if matches != 1:
        return {
            "error": "match_count",
            "matches": matches,
        }

    # Replace the old_text with new_text once
    updated = text.replace(old_text, new_text, 1)

    if target.suffix == ".py":
        try:
            # Check for syntax errors in the updated Python code
            ast.parse(updated, filename=path)
        except SyntaxError as error:
            return {
                "error": "syntax_error",
                "line": error.lineno,
                "message": error.msg,
            }

    # Write the updated text back to the file
    target.write_text(updated, encoding="utf-8")

    return {
        "edited": path,
    }


def main() -> None:
    root = new_workspace()
    path = "exporters/csv_export.py"
    original = checked_path(root, path).read_bytes()
    attempts = [
        ("missing_marker", "replacement"),
        ("    ", "  "),
        ("def render_csv(tasks):", "def render_csv(tasks)"),
    ]
    for old, new in attempts:
        print("EDIT:", json.dumps(edit_file(root, path, old, new)))
        print("UNCHANGED:", checked_path(root, path).read_bytes() == original)
    print("VALID EDIT:", edit_file(root, path, "def render_csv(tasks):",
          'def render_csv(tasks):\n    """Export task rows."""'))
    print("FILE:", json.dumps(read_file(root, path), indent=2))
    print("RUN:", json.dumps(bash(root, "python todo_cli.py --csv"), indent=2))
    # Three rejected edits must print UNCHANGED: True. The last edit adds a
    # docstring and passes Python syntax checks; inspect the CSV to see why
    # exit_code=0 alone does not establish correct handling of titles.


if __name__ == "__main__":
    main()
