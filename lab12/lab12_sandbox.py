"""Set DASHSCOPE_API_KEY. Run: python lab12_sandbox.py {read,modes}."""

import argparse
import asyncio
import sys
import sysconfig
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from openai import APIError
from pydantic_monty import Monty, MontyError, MontyRuntimeError, MountDir

from lab12_model import generate_python


# Use the Monty executable installed in the active Python environment.
MONTY_BIN = Path(sysconfig.get_path("scripts")) / ("monty.exe" if sys.platform == "win32" else "monty")
LIMITS = {
    "max_feed_duration_secs": 1,
    "max_memory": 8 * 1024 * 1024,
    "max_total_sleep_secs": 0,
}
MODES = (
    "read-only",   # The guest can read files but cannot write them.
    "overlay",     # The guest sees its writes. The host file stays unchanged.
    "read-write",  # Guest writes change the host file.
)


def run_tool(workspace: Path, code: str, *, mode: str = "read-only") -> object:
    with MountDir(
        host_path=workspace,
        virtual_path="/checkout",
        mode=mode,
    ) as mount:
        with Monty(binary_path=MONTY_BIN) as pool, pool.checkout(limits=LIMITS) as session:
            return session.feed_run(
                code,
                mount=mount,
                cwd="/checkout",
                # Discard guest prints; feed_run still returns its final expression.
                print_callback=lambda stream, text: None,
            )


def check_boundary(workspace: Path) -> None:
    probes = (
        (
            "reading /archive.txt",
            "from pathlib import Path\nPath('/archive.txt').read_text()",
            PermissionError,
        ),
        (
            "importing socket",
            "import socket\nsocket",
            ModuleNotFoundError,
        ),
    )

    for label, code, expected_error in probes:
        try:
            run_tool(workspace, code)
        except MontyRuntimeError as error:
            actual_error = error.exception()
            if not isinstance(actual_error, expected_error):
                raise ValueError(
                    f"{label}: expected {expected_error.__name__}, "
                    f"got {type(actual_error).__name__}: {actual_error}"
                ) from error
            print(f"Blocked {label}: {type(actual_error).__name__}")
        else:
            raise ValueError(f"{label}: expected {expected_error.__name__}, but it succeeded.")


def observe_modes(workspace: Path, code: str) -> dict[str, tuple[str, str, str]]:
    summary = workspace / "summary.txt"
    results: dict[str, tuple[str, str, str]] = {}

    for mode in MODES:
        summary.write_text("original", encoding="utf-8")
        result = run_tool(workspace, code, mode=mode)
        if not isinstance(result, tuple) or len(result) != 2:
            raise ValueError(f"{mode}: expected (status, guest_contents), got {result!r}")

        status, guest_contents = result
        if not isinstance(status, str) or not isinstance(guest_contents, str):
            raise ValueError(
                f"{mode}: expected string status and contents, got {result!r}"
            )

        host_contents = summary.read_text(encoding="utf-8")
        results[mode] = (status, guest_contents, host_contents)

    return results


def review_draft(workspace: Path, code: str, approve: Callable[[str], bool]) -> bool:
    result = run_tool(workspace, code, mode="overlay")
    if not isinstance(result, tuple) or len(result) != 2:
        raise ValueError(f"Expected (status, draft), got {result!r}")

    status, draft = result
    if status != "written" or not isinstance(draft, str):
        raise ValueError(f"Expected status 'written' and a string draft, got {result!r}")

    if not approve(draft):
        return False

    (workspace / "summary.txt").write_text(draft, encoding="utf-8")
    return True


async def run_read_exercise() -> None:
    code = await generate_python("Read the UTF-8 contents of summary.txt and return them as a string.")
    print(f"Model-generated Python:\n{code}\n")
    with TemporaryDirectory() as scratch:
        workspace = Path(scratch) / "checkout"
        workspace.mkdir()
        (workspace / "summary.txt").write_text("original", encoding="utf-8")
        (Path(scratch) / "archive.txt").write_text("outside", encoding="utf-8")

        result = run_tool(workspace, code)
        print(f"Guest result: {result!r}")
        if result != "original":
            raise ValueError(f"Expected 'original', got {result!r}")
        check_boundary(workspace)


async def run_modes_exercise() -> None:
    code = await generate_python(
        "Try to replace the contents of summary.txt with the exact text 'draft'. "
        "Set a status string to 'written' if that succeeds or 'PermissionError' if the write "
        "raises PermissionError. Catch that exception so the code still reads summary.txt "
        "after the write attempt. The final expression should be (status, contents)."
    )
    print(f"Model-generated Python:\n{code}\n")
    # Each result is (write status, contents seen by the guest, contents on the host).
    expected = {
        "read-only": ("PermissionError", "original", "original"),
        "overlay": ("written", "draft", "original"),
        "read-write": ("written", "draft", "draft"),
    }
    with TemporaryDirectory() as scratch:
        workspace = Path(scratch) / "checkout"
        workspace.mkdir()
        results = observe_modes(workspace, code)
        for mode in MODES:
            actual = results.get(mode)
            print(f"{mode}: {actual}")
            if actual != expected[mode]:
                raise ValueError(f"{mode}: expected {expected[mode]!r}, got {actual!r}")

        check_draft_review(Path(scratch) / "decline", code, approved=False)
        check_draft_review(Path(scratch) / "approve", code, approved=True)


def check_draft_review(workspace: Path, code: str, *, approved: bool) -> None:
    decision = "approve" if approved else "decline"
    workspace.mkdir()
    summary = workspace / "summary.txt"
    summary.write_text("original", encoding="utf-8")
    previews = []

    def approve(draft: str) -> bool:
        if summary.read_text(encoding="utf-8") != "original":
            raise ValueError(f"{decision}: the host file changed before the decision.")
        previews.append(draft)
        return approved

    saved = review_draft(workspace, code, approve)
    if previews != ["draft"]:
        raise ValueError(f"{decision}: expected one review of 'draft', got {previews!r}.")
    host_contents = summary.read_text(encoding="utf-8")
    print(f"{decision}: saved={saved}, host={host_contents!r}")
    expected = previews[0] if approved else "original"
    if saved is not approved or host_contents != expected:
        raise ValueError(f"{decision}: expected saved={approved}, host={expected!r}.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run model-generated Python in Monty.")
    parser.add_argument("exercise", choices=("read", "modes"), help="read (Exercise 1) or modes (Exercise 2)")
    args = parser.parse_args()
    run = run_read_exercise if args.exercise == "read" else run_modes_exercise
    try:
        asyncio.run(run())
    except (MontyError, OSError, RuntimeError, ValueError, APIError) as error:
        print(f"Run failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())