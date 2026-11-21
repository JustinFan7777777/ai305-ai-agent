"""Run: uv run --no-sync python lab8_harness.py [--inspect RUN_DIRECTORY]

Complete Exercise 1 before this run. The search tool is supplied.
Reuse DASHSCOPE_API_KEY; this exercise uses API credit. The model defaults
match Lab 7: qwen3.8-flash and the DashScope endpoint.
"""

import argparse
import json
from pathlib import Path

from lab8_common import (ALLOWED_CHANGES, ROOT, check_behavior, new_workspace,
                         run_agent, save_delivery, search_code, snapshot)
from lab8_edit import edit_file


def finish_run(root: Path, before: dict[str, bytes], report: str) -> dict:
    # TODO: Call check_behavior(root, before) against the original input.
    # Compare before and snapshot(root), including new and deleted files.
    # Collect changed paths and paths outside ALLOWED_CHANGES.
    # Accept only if every behavior check passed and no unexpected path changed.
    # Return accepted, checks, changed_files, unexpected_files, and model_report.
    # Call save_delivery(root, before, result) to save report.json and changes.diff.
    
    # Get the current snapshot of the workspace
    checks = check_behavior(root, before)

    # Get the snapshot after the edits
    after = snapshot(root)

    # Collect changed files by comparing before and after snapshots
    changed_files = sorted(
        path
        for path in before.keys() | after.keys()
        if before.get(path) != after.get(path)
    )

    # Check for unexpected changes outside of ALLOWED_CHANGES
    unexpected_files = sorted(
        path
        for path in changed_files
        if path not in ALLOWED_CHANGES
    )

    # Determine if the run is accepted based on checks and unexpected files
    accepted = (
        all(check["passed"] for check in checks)
        and not unexpected_files
    )

    result = {
        "accepted": accepted,
        "checks": checks,
        "changed_files": changed_files,
        "unexpected_files": unexpected_files,
        "model_report": report,
    }

    # Save the delivery report and changes
    save_delivery(root, before, result)

    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inspect", type=Path, help="Check an existing run without calling the model.")
    args = parser.parse_args()
    if args.inspect:
        root = args.inspect / "project"
        before = snapshot(ROOT / "project")
        report = json.loads((args.inspect / "report.json").read_text(encoding="utf-8"))["model_report"]
    else:
        root = new_workspace()
        before = snapshot(root)
        print("BEFORE:", json.dumps(check_behavior(root, before), ensure_ascii=False, indent=2))
        try:
            report = run_agent(root, search_code, edit_file)
        except Exception as error:
            failed = {"accepted": False, "model_report": "", "checks": [],
                      "run_error": f"{type(error).__name__}: {error}"}
            save_delivery(root, before, failed)
            print("INCOMPLETE RUN:", json.dumps(failed, ensure_ascii=False, indent=2))
            return
    print("MODEL REPORT:", report)
    print("DELIVERY:", json.dumps(finish_run(root, before, report), ensure_ascii=False, indent=2))
    # Inspect changes.diff and report.json in RUN DIRECTORY. In messages.json,
    # follow search/read/edit/bash calls and the observations the model received.
    # A successful run preserves the listing and every title after CSV parsing.
    # After inspecting success, overwrite the exporter in this same temporary
    # project with the original project/exporters/csv_export.py. Then run:
    # uv run --no-sync python lab8_harness.py --inspect RUN_DIRECTORY
    # This replaces report.json with fresh results and makes no model request.


if __name__ == "__main__":
    main()
