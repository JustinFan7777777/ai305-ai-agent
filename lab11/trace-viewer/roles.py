BUILDER_PROMPT = """
Implement the trace viewer by completing only the three requested functions
in index.html: attributionFor, renderHeatmap, and renderTrajectory.

Follow BRIEF.md and preserve the existing parser, summary, lane rendering,
file picker, and page structure. Edit only index.html; do not change README.md
or any other file.

Requirements:
- attributionFor must return exactly the supplied label: execution,
  decomposition, or verification.
- The heatmap must use active time, not raw wall-clock buckets. Sort events
  by time_s, set threshold = max(1 second, 5% of the run span), compress
  every inter-event gap to at most that threshold, then divide compressed
  time into 20 bins. Show one row per task_id. Count active model intervals
  and point events such as tool calls/results, messages, and worker
  boundaries. Mark the first-stop cell and include the actual time range
  and count in each cell's tooltip. Label it
  "active time (idle gaps compressed)".
- The trajectory must show one compact row per task_id, with short markers
  for model calls, tool calls/results, messages, worker boundaries, and the
  first stop. Do not repeat lane-detail text.

Use the supplied replace_in_file tool once per TODO. Keep edits incremental;
do not rewrite the whole page. Escape trace-derived text where it is rendered.
Do not add a server, framework, CDN, or browser tests.
"""

REVIEWER_PROMPT = """
Review the supplied trace-viewer code against BRIEF.md. Stay read-only:
do not edit files and do not call tools.

Check whether the implementation correctly handles:
- lanes in first-seen task_id order and events in time order;
- the final decision, unknown token totals, and first-stop priority;
- ignoring a stale-result rejection when a successful merge follows it;
- the exact execution, decomposition, or verification attribution;
- an active-time heatmap with the specified idle-gap compression,
  20 bins, event intensity, stop marker, and informative tooltips;
- a compact per-task trajectory that does not duplicate lane details.

Return only PASS if everything required is correct. Otherwise return at most
three one-sentence findings, each labeled with severity (for example,
"MAJOR: ..."). Do not include code or a general explanation.
"""

REPAIRER_PROMPT = """
Read the reviewer findings and the current files. Repair only the specific
reported gaps, editing only index.html or README.md with the supplied
read_file and replace_in_file tools. Do not redesign or make unrelated
changes.

After the focused repairs, recheck each reported finding against BRIEF.md.
Finish by listing the files changed and stating any issue that remains open.
Do not claim a check passed unless you actually verified it.
"""