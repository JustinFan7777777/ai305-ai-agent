# PiLab Assignment 3

PiLab combines a repository editing loop, a client for a selected read-only MCP service, and background readers. The course CLI, TUI, JSONL batch contract and `Agent.run(prompt)` entry point come from the cumulative project.

## Install and run

Use Python 3.11 or newer and Bash on macOS or Linux.

```sh
uv sync --locked --reinstall-package pilab-support
uv run pilab --help
```

Alternatively, activate a virtual environment, install `requirements.txt` from this directory, and reinstall the supplied wheel with `python -m pip install --force-reinstall --no-deps wheels/*.whl`. Configure `PILAB_MODEL`, `PILAB_API_BASE` and `PILAB_API_KEY` in the calling environment. The course example uses `qwen3.8-flash` at the DashScope compatible-mode endpoint. The MCP client dependency is pinned to `fastmcp-slim[client]==4.1.6`. Run the Lab 9 servers in their own server environment.

```sh
run_dir=$(mktemp -d)
cp -R examples/assignment2/workspace "$run_dir/project"
uv run pilab --cwd "$run_dir/project" --session "$run_dir/parent.jsonl" \
  -p 'Add --count to print only the number of tasks. Keep the usual listing. Change only todo_cli.py. Run it with and without --count.'
uv run pilab --cwd "$run_dir/project" --session "$run_dir/readers.jsonl" \
  -p 'Give task_store.py and tasks.json to separate readers with the read tool. Report the loader function name and the title of task 1.'
uv run pilab --cwd "$run_dir/project" --mcp-url "$DIRECT_URL" \
  -p 'Use the railway service to find the remaining seats on G1003.'
uv run pilab --mcp-url "$CODE_URL" batch --input examples/assignment2/tasks.jsonl --output "$run_dir/batch.jsonl"
```

Omit `-p` for the TUI. Each batch item creates and closes its own Agent and child registry. When batch mode receives `--session PATH`, each row gets a uniquely suffixed sibling of that path.

## A2 comparison and design decisions

| Area | Supplied A2 reference | Starting implementation and A3 changes |
|---|---|---|
| Application and tools | Separate service modules and a tool factory expose listing, reading, writing and Bash. | The student's A2 Agent owns a validated dispatcher and the app composes its tools. A3 extends this dispatcher with the exact Lab 8 names, remote tools and reader controls. |
| Context and memory | The reference separates context, memory and session services and caps summary generation separately. | A3 retains the student's whole-interaction compaction, project rules, on-demand Skills, input estimates and append-only checkpoint recovery. Discovered schemas count toward input budgets. |
| Permissions | Planning and approved execution have different tool sets. | The A2 slash workflow keeps approval for writes. Ordinary A3 workspace tasks may edit directly in response to the user's instructions. Readers receive an exact subset of read-only tools. |
| Verification | The reference provides a verification script for its own internal classes. | The student's contract and real-CLI regression suites run against the public interfaces. A3 updates the paging fixture to 60 lines, uses syntactically valid Python and checks the new Bash result fields. |

**Repository tools.** Read locations are one-based. Both editing tools compile proposed Python bytes before replacing a file. The exact-edit tool detects overlapping matches and retains untouched line endings. Filename and literal search prune virtual environments, including custom names, and cap the number of matches. Long-line search previews include the matched location. Each Bash call drains both streams, limits captured bytes, and terminates its process group after ten seconds. Bash starts in the selected workspace and runs with the current user's filesystem privileges. Use disposable, trusted course projects.

**Delivery checks.** For editing tasks the parent registers an editable file list and executable checks through `register_checks`. Each check can assert stdout, assert an exit code, compare an existing behavior against its original output, or run a self-checking test command. The harness snapshots the original project before any edit or shell call. After the model finishes, it reruns checks on disposable copies of the final project, compares all project files and writes `.pilab/delivery.json`. The record includes per-command outcomes, added/modified/deleted paths, a unified diff and out-of-scope changes. Scope declarations support inline and bulleted lists, including quoted names, and constrain direct edits at dispatch. Verification hashes both complete output streams before preview truncation and resolves absolute internal links against each replay copy. A failed draft delivery returns its exact check diagnostics to the model for one repair within its existing turn budget. The harness retains the original workspace baseline and reruns final verification. An incomplete or failed verification of a scoped edit gives a nonzero CLI exit. Test quality for arbitrary natural-language tasks depends on the registered assertions. The public example also has an external checker that independently compares the files and executes both CLI behaviors.

**Remote tools.** The MCP connection has one owner task on a dedicated event loop. Tool aliases map to original server names. JSON Schema validation occurs before dispatch. Tool observations preserve protocol error flags, structured results and content blocks. Listed resource URIs and prompt names/arguments become separate model operations. Code Mode programs execute at the remote service. Optional catalog failures preserve the other discovered capabilities. Startup failures leave local tools available.

**Reader lifecycle.** Each parent owns its handle registry. A fresh reader receives the brief, project instructions, an isolated transcript, the selected read-only tools and the child-only `ask_parent` control. Steering arrives at turn boundaries. Parent replies complete the pending tool call. Each launch and resume has a six-turn budget and a 90-second wall-clock deadline. Blocking model calls and local reads run in a terminable process. Remote calls share the parent's MCP connection and are cancellable. Resuming uses the prior transcript and returns a fresh handle. Child findings, gaps and terminal reasons are collected explicitly by the parent.

**Evidence.** A supplied session contains messages linked by tool-call ID and telemetry for the model request and tool duration. Without a session, the parent writes a private trace under `.pilab/traces/`. Child request/response/tool records live in `.pilab/children/<agent_id>.jsonl`. Token estimates are labeled. The supplied streaming backend exposes assembled messages without provider token usage, so that field may be null. Session files contain prompt text and repository observations and are excluded from the source archive.

## Reproduce the checks

From a fresh extraction, run the following commands. The loopback TUI test needs a pseudo-terminal. The example workflow uses a fresh `output/` workspace for each invocation.

```sh
uv run ruff check src examples tests
uv run python tests/check_agent.py
uv run python tests/check_example_workflow.py
uv run python tests/check_cli_transport.py .
uv run python -m unittest discover -s tests -p 'test_*.py' -v
```

For real HTTP integration, start one Lab 9 direct server and a second Lab 9 Code Mode server, then export their full endpoints as `DIRECT_URL` and `CODE_URL`. The first command below makes no model calls. The second uses the configured model for the eight published scenarios and retains private traces in a fresh directory.

```sh
uv run python tests/check_rail.py
uv run python tests/check_live.py
```

The external live checker verifies count/list preservation, allowable file changes, reader results and source reads, and the railway observations for G1003, G1001 and G9999 in both modes.

## Build the submission

```sh
uv lock
uv export --locked --group dev --no-hashes --no-header --no-annotate --output-file requirements.txt
uv build --sdist
```

The archive includes the source, examples, hidden example Skill, tests, wheel, license and installation files. Rename the sdist to the course's student ID/name filename before submission.

