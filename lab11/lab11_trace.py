"""Run: uv run --no-sync python lab11_trace.py data/success.jsonl

No model key is needed. Supplied data/*.jsonl files are teaching simulations.
You can also pass the trace.jsonl path printed by Exercise 1 (`lab11_orchestrate.py`). Quote the path if it contains spaces. data/merge_blocked.jsonl is an optional decomposition sample.
"""

import argparse
import json
from pathlib import Path


def summarize(events: list[dict]) -> dict:
    """Summarize model use, worker outcomes, acceptance, and the first stop.

    Args:
        events: JSONL trace events in recorded order.

    Returns:
        A dictionary with model_calls, total_tokens, workers, elapsed_s,
        accepted, first_stop, and attribution. total_tokens is None unless
        every started call has a matching end with known usage. workers maps
        task_id to the final worker_end status; elapsed_s is the largest time_s
        (0 for an empty trace), and accepted is None when there is no decision.
        first_stop is None for a successful run; otherwise use
        `worker:<task>:<status>`, `merge`, or
        `checks:<name>[,<name>]` in that priority order. For checks, list all
        failed check names. attribution is "execution" when a worker failed or
        timed out, "decomposition" when the merge was blocked, and
        "verification" when accepted checks failed; it is None on success.
    """
    starts = [event for event in events if event.get("event") == "model_start"]

    ends_by_call = {}
    for event in events:
        if event.get("event") == "model_end":
            call_number = event.get("call_number")
            ends_by_call.setdefault(call_number, []).append(event)

    start_counts = {}
    for event in starts:
        call_number = event.get("call_number")
        start_counts[call_number] = start_counts.get(call_number, 0) + 1

    usage_complete = all(
        start.get("call_number") is not None
        and start_counts[start["call_number"]] == 1
        and len(ends_by_call.get(start["call_number"], [])) == 1
        and ends_by_call[start["call_number"]][0].get("total_tokens") is not None
        for start in starts
    )
    total_tokens = (
        sum(
            ends_by_call[start["call_number"]][0]["total_tokens"]
            for start in starts
        )
        if usage_complete
        else None
    )

    workers = {}
    for event in events:
        if event.get("event") == "worker_end":
            workers[event.get("task_id")] = event.get("status")

    last_decision = next(
        (
            event
            for event in reversed(events)
            if event.get("event") == "decision"
        ),
        None,
    )
    accepted = (
        last_decision.get("accepted")
        if last_decision is not None
        else None
    )

    first_stop = None
    attribution = None

    if accepted is False:
        failed_worker = next(
            (
                event
                for event in events
                if event.get("event") == "worker_end"
                and event.get("status") != "completed"
            ),
            None,
        )

        if failed_worker is not None:
            first_stop = (
                f"worker:{failed_worker.get('task_id')}:"
                f"{failed_worker.get('status')}"
            )
            attribution = "execution"
        else:
            merge_stop = None

            for index, event in enumerate(events):
                if event.get("event") == "merge_blocked":
                    merge_stop = event
                    break

                if event.get("event") == "stale_result_rejected":
                    merge_completed_follows = any(
                        later.get("event") == "merge_completed"
                        for later in events[index + 1 :]
                    )
                    if not merge_completed_follows:
                        merge_stop = event
                        break

            if merge_stop is not None:
                first_stop = "merge"
                attribution = "decomposition"
            else:
                checks = (
                    last_decision.get("checks", [])
                    if last_decision is not None
                    else []
                )
                failed_checks = [
                    check["name"]
                    for check in checks
                    if check.get("passed") is False
                ]

                if failed_checks:
                    first_stop = f"checks:{','.join(failed_checks)}"
                    attribution = "verification"

    elapsed_s = max(
        (event.get("time_s", 0) for event in events),
        default=0,
    )

    return {
        "model_calls": len(starts),
        "total_tokens": total_tokens,
        "workers": workers,
        "elapsed_s": elapsed_s,
        "accepted": accepted,
        "first_stop": first_stop,
        "attribution": attribution,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    # Compare the supplied data/*.jsonl traces.
    # The timeout has unknown total usage; two completed workers can still fail checks.
    events = [json.loads(line) for line in args.trace.read_text(encoding="utf-8").splitlines() if line.strip()]
    summary = summarize(events)
    print(json.dumps(summary, indent=2))
    print("FIRST STOP:", summary["first_stop"])
    for event in events:
        if event["event"] in {"worker_end", "merge_blocked", "decision"}:
            print(json.dumps(event, ensure_ascii=False))
    if summary["accepted"] is True:
        print("Run accepted; no first stop.")
    elif summary["accepted"] is None:
        print("No decision; do not infer a first stop.")
    else:
        print("Find the first failure. Did it occur in a model call, a worker, the merge, or the checks?")


if __name__ == "__main__":
    main()
