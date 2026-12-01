# Brief: a static viewer for Lab 11 traces

Build a small static page that explains one multi-agent run to someone who was
not there. Apply the fixed-role pattern through the supplied `run_roles.py`
wrapper. You act as the orchestrator: you define the three roles and their
handoffs. Edit only `roles.py`; the wrapper uses the Agents SDK with the current
DashScope endpoint to run the builder, reviewer, and repairer. The agents write
`index.html` and `README.md`; the wrapper records `RUN.md` and `trace.jsonl`.
You do not hand-write HTML or JavaScript.

## Deliverables

- `index.html` — the viewer, opened directly in a browser.
- `README.md` — provided shell; no update is required.
- `RUN.md` — roles, prompts, reviewer findings, and repairs.
- `trace.jsonl` — the wrapper's own builder/reviewer/repairer run, including
  role messages, tool calls, tool results, and token usage.

No server, build step, framework, or CDN. Everything must work from `file://`.

## Input

The page loads a `.jsonl` file with the browser file picker. Each line is one
event from `lab11_common.Session.event`, for example:

```json
{"time_s": 0.0, "task_id": "orchestrator", "event": "run_start"}
{"time_s": 0.1, "task_id": "function", "event": "worker_start", "parent_id": "orchestrator", "base_id": "9f3c1a", "owned_file": "stats.py"}
{"time_s": 1.2, "task_id": "function", "event": "model_start", "call_number": 1}
{"time_s": 2.4, "task_id": "function", "event": "model_end", "call_number": 1, "total_tokens": 1150}
{"time_s": 91.0, "task_id": "cli", "event": "worker_end", "status": "timed_out"}
{"time_s": 6.2, "task_id": "orchestrator", "event": "merge_blocked", "reason": "..."}
{"time_s": 6.2, "task_id": "orchestrator", "event": "stale_result_rejected", "reason": "..."}
{"time_s": 6.3, "task_id": "orchestrator", "event": "decision", "accepted": false, "checks": [{"name": "empty CLI", "passed": false}]}
```

## What the page must show

1. One lane per `task_id`, in first-seen order (this includes `orchestrator`), with its events in `time_s` order.
2. The first stop, only when the final decision is not accepted. In this
   priority order: the first `worker_end` whose status is not `completed`, a
   blocked merge or stale rejection, then a failed check. A stale rejection
   followed by a successful merge is Exercise 1's negative test, not a stop.
   Use the same label formats as `lab11_trace.py`:
   `worker:<task>:<status>`, `merge`, or `checks:<name>[,<name>]`.
   For checks, list all failed names.
3. Summary numbers: model calls, token total or `unknown`, and the final
   `accepted` value when the trace contains a decision. If there is no decision,
   show `accepted` as not decided and do not infer a first stop.
4. A short attribution line: return exactly `execution`, `decomposition`, or
   `verification`, using the same rules as `lab11_trace.py`; do not append a
   description.
5. An activity heatmap using **active time**, not raw wall-clock buckets:
   - sort events by `time_s`;
   - `threshold = max(1 second, 5% of the run span)`;
   - compress every inter-event gap to at most `threshold`;
   - split compressed time into 20 bins; one row per `task_id`;
   - intensity = active model intervals covering the bin plus point events
     (tool calls/results, messages, worker boundaries);
   - mark the first-stop cell; show actual time range and count in its tooltip;
   - label it `active time (idle gaps compressed)`.
6. A trajectory view: one compact row per `task_id`, with short markers for
   model calls, tool calls/results, messages, worker boundaries, and the first
   stop. Do not repeat the full event text from the lane detail.

## Workflow

1. Fill the three prompt TODOs in `roles.py`.
2. Run `uv run --no-sync python trace-viewer/run_roles.py`.
3. The wrapper runs the builder, reviewer, and repairer in order. The builder
   edits `index.html` incrementally with `read_file` and `replace_in_file`; the
   wrapper records `RUN.md` and `trace.jsonl`.
4. Open `index.html`, load the supplied traces, then load the generated
   `trace.jsonl` and check the role lanes.

## Check

Open `index.html` and load a supplied trace from `../data/`. The page should
make the run readable:

- one lane per `task_id`, in first-seen order;
- the first stop highlighted, if the run has one;
- model calls, token total or `unknown`, and `accepted`;
- an attribution line when the run is not accepted;
- the heatmap is idle-compressed and readable, not a mostly empty wall-clock row;
- the trajectory is compact and shows the expected event order per role.

Exact counts come from the trace; do not hard-code them. A quick manual check is
enough.
