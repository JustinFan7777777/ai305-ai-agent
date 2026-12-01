"""Run: uv run --no-sync python lab11_orchestrate.py

Set DASHSCOPE_API_KEY; the run calls the real model API once per worker.
"""

import asyncio
import json
import shutil
from pathlib import Path

from lab11_common import (
    JOBS,
    connect,
    new_run,
    revision,
    run_worker,
    verify_project,
    worker_messages,
)

DEPENDENCIES = {"function": set(), "cli": set(), "verify": {"function", "cli"}}


def ready_tasks(dependencies: dict, results: dict) -> list[str]:
    """Return tasks whose prerequisites are all completed."""
    ready = []

    for task_id, prerequisites in dependencies.items():
        if task_id in results:
            continue

        if all(
            dependency in results
            and results[dependency].get("status") == "completed"
            for dependency in prerequisites
        ):
            ready.append(task_id)

    return ready


async def run_parallel(session, base: Path) -> list[dict]:
    """Run every initially ready worker on its own project copy."""
    ready = ready_tasks(DEPENDENCIES, {})
    if not ready:
        return []

    workspace_root = base.parent / "workers"
    workspace_root.mkdir(exist_ok=True)

    coroutines = []
    for task_id in ready:
        job = JOBS[task_id]
        workspace = workspace_root / task_id
        shutil.copytree(base, workspace)

        coroutines.append(
            run_worker(
                session,
                job,
                workspace,
                worker_messages(job),
                parent_id="orchestrator",
            )
        )

    return list(await asyncio.gather(*coroutines))


def merge_results(base: Path, results: list[dict], destination: Path) -> None:
    """Validate all worker artifacts, then create one integrated project."""
    by_task = {}

    for result in results:
        task_id = result.get("task_id")
        if task_id not in JOBS:
            raise ValueError(f"Unknown worker task: {task_id!r}")
        if task_id in by_task:
            raise ValueError(f"Duplicate result for task_id: {task_id}")
        by_task[task_id] = result

    missing = set(JOBS) - set(by_task)
    if missing:
        raise ValueError(f"Missing worker results: {', '.join(sorted(missing))}")

    expected_base_id = revision(base)
    owned_files = set()
    artifacts = {}

    for task_id, job in JOBS.items():
        result = by_task[task_id]
        expected_file = job["owned_file"]

        if result.get("status") != "completed":
            raise ValueError(f"Worker {task_id} did not complete.")
        if result.get("base_id") != expected_base_id:
            raise ValueError(f"Worker {task_id} used a stale base.")
        if result.get("owned_file") != expected_file:
            raise ValueError(f"Worker {task_id} owns the wrong file.")
        if result.get("changed_files") != [expected_file]:
            raise ValueError(f"Worker {task_id} changed an unexpected file.")
        if expected_file in owned_files:
            raise ValueError(f"File is owned more than once: {expected_file}")

        owned_files.add(expected_file)

        workspace = result.get("workspace")
        if not workspace:
            raise ValueError(f"Worker {task_id} has no workspace.")
        artifact = Path(workspace) / expected_file
        if not artifact.is_file():
            raise ValueError(f"Worker {task_id} artifact is missing: {artifact}")

        artifacts[expected_file] = artifact

    shutil.copytree(base, destination)
    for owned_file, artifact in artifacts.items():
        shutil.copy2(artifact, destination / owned_file)


async def main() -> None:
    root = new_run()
    print("TRACE:", root / "trace.jsonl")
    base, integrated = root / "project", root / "integrated"

    async with connect(root) as session:
        results = await run_parallel(session, base)
        print("WORKERS:", json.dumps(results, ensure_ascii=False, indent=2))
        by_id = {result["task_id"]: result for result in results}
        print("NEXT READY:", ready_tasks(DEPENDENCIES, by_id))

        # ready_tasks preserves DEPENDENCIES order, so function is first here.
        stale = [dict(result) for result in results]
        stale[0]["base_id"] = "stale"
        rejected = root / "rejected"
        try:
            merge_results(base, stale, rejected)
        except ValueError as error:
            session.event("orchestrator", "stale_result_rejected", reason=str(error))
            print("STALE RESULT REJECTED:", error)
        if rejected.exists():
            raise RuntimeError("A rejected merge created the destination directory.")

        try:
            merge_results(base, results, integrated)
        except ValueError as error:
            session.event("orchestrator", "merge_blocked", reason=str(error))
            session.event("orchestrator", "decision", accepted=False)
            print("MERGE BLOCKED:", error)
            return

        session.event("orchestrator", "merge_completed", base_id=revision(base))
        checks = verify_project(integrated)
        accepted = bool(checks) and all(check["passed"] for check in checks)
        session.event("orchestrator", "decision", accepted=accepted, checks=checks)

    print("ACCEPTED:", accepted)
    print("INTEGRATED PROJECT:", integrated)


if __name__ == "__main__":
    asyncio.run(main())
