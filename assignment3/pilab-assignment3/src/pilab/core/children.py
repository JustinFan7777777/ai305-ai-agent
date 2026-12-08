"""Parent-owned reader jobs with isolated conversations and interruptible model calls."""

import json
import multiprocessing as mp
import threading
import time
from dataclasses import dataclass, field
from uuid import uuid4

from pilab_support.messages import AssistantMessage, ToolMessage, UserMessage
from pydantic import Field

from pilab.core.context import inspect_request
from pilab.core.session import validate_history
from pilab.tools.base import Tool, ToolArguments, ToolOutput
from pilab.tools.filesystem import WorkspaceTool

TERMINAL = {"completed", "no_evidence", "failed", "timed_out", "cancelled"}
ROLE = (
    "You are a read-only research assistant. Work only on the parent's brief, using only "
    "the assigned optional tools. Cite paths and lines or MCP sources in your answer. "
    "Identify evidence gaps. If no evidence supports an answer, begin with NO_EVIDENCE:. "
    "Use ask_parent only when a concrete ambiguity blocks the task."
)


class Spawn(ToolArguments):
    task: str = Field(min_length=1)
    tools: list[str] | None = None


class Handle(ToolArguments):
    agent_id: str = Field(min_length=1)


class Poll(Handle):
    wait: bool = False


class MessageTo(Handle):
    message: str = Field(min_length=1)


class Resume(Handle):
    prompt: str = Field(min_length=1)


class Question(ToolArguments):
    question: str = Field(min_length=1)


class Action(Tool):
    def __init__(self, name, description, arguments_type, action):
        self.name, self.description = name, description
        self.arguments_type, self.action = arguments_type, action

    def execute(self, arguments):
        value = self.action(**arguments.model_dump())
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def model_worker(connection, backend, local_tools):
    """Keep the provider warm for one job; the owner can terminate a blocked HTTP call."""
    try:
        while True:
            operation, request = connection.recv()
            try:
                if operation == "model":
                    reply = backend.complete(*request)
                    value = (reply, getattr(backend, "last_usage", None))
                else:
                    value = local_tools[operation].invoke(request)
                connection.send((True, value))
            except Exception as exc:
                connection.send((False, f"{type(exc).__name__}: {exc}"))
    except (OSError, EOFError):
        pass
    finally:
        connection.close()


@dataclass
class Job:
    tools: dict
    history: list
    deadline: float
    agent_id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "running"
    summary: str = ""
    error: str | None = None
    question: str | None = None
    reply: str | None = None
    steering: list = field(default_factory=list)
    cancelled: bool = False
    accepting_guidance: bool = True
    changed: threading.Condition = field(default_factory=threading.Condition)
    thread: threading.Thread | None = None

    def snapshot(self):
        data = dict(agent_id=self.agent_id, status=self.status, summary=self.summary, error=self.error)
        if self.question:
            data["question"] = self.question
        return data

    def guard(self):
        if self.cancelled:
            raise InterruptedError("Parent cancelled this run")
        if time.monotonic() >= self.deadline:
            raise TimeoutError("Child deadline expired")


class Children:
    def __init__(self, parent, *, seconds=90, turns=6):
        self.parent, self.seconds, self.turns = parent, seconds, turns
        self.jobs = {}
        self.closed = False

    def controls(self):
        return [
            Action(
                "spawn_subagent",
                "Start a background reader. Pass exact read-only tool names and a "
                "self-contained task. Returns its agent_id.",
                Spawn,
                self.spawn,
            ),
            Action(
                "get_subagent_result",
                "Collect a result or a clarification question. Use wait=true when ready to collect.",
                Poll,
                self.result,
            ),
            Action(
                "steer_subagent", "Queue additional guidance for the next reader turn.", MessageTo, self.steer
            ),
            Action("cancel_subagent", "Stop an active reader.", Handle, self.cancel),
            Action(
                "resume",
                "Continue a finished reader with its observations and a fresh budget.",
                Resume,
                self.resume,
            ),
            Action(
                "send_message", "Answer a reader currently waiting for a parent reply.", MessageTo, self.send
            ),
        ]

    def _get(self, identity):
        # A UUID is a handle, not authorization. Look up exclusively in this
        # parent's own registry; other batch rows and restored sessions own none.
        if identity not in self.jobs:
            raise ValueError(f"Unknown child agent_id: {identity}")
        return self.jobs[identity]

    def _start(self, names, history, prompt):
        if self.closed:
            raise ValueError("Child manager is closed")
        allowed = self.parent.reader_tools()
        unknown = set(names) - allowed.keys()
        if unknown:
            raise ValueError(f"Tools not permitted for this reader: {sorted(unknown)}")
        job = Job(
            {k: allowed[k] for k in names},
            [*history, UserMessage(content=prompt)],
            time.monotonic() + self.seconds,
        )
        self.jobs[job.agent_id] = job
        job.thread = threading.Thread(target=self._work, args=(job,), name="pilab-reader", daemon=True)
        job.thread.start()
        return job.agent_id

    def spawn(self, task, tools=None):
        return self._start(tools or [], [], task)

    def resume(self, agent_id, prompt):
        old = self._get(agent_id)
        with old.changed:
            if old.status not in TERMINAL:
                raise ValueError("Resume requires a finished child")
            # A cancelled batch may end between a tool request and its reply.
            # Close missing observations explicitly rather than blindly replaying
            # any previously requested work when a follow-up is launched.
            history = list(old.history)
            if history:
                assistant = next((m for m in reversed(history) if isinstance(m, AssistantMessage)), None)
                if assistant:
                    seen = {m.tool_call_id for m in history if isinstance(m, ToolMessage)}
                    for c in assistant.tool_calls:
                        if c.id not in seen:
                            history.append(
                                ToolMessage(
                                    tool_call_id=c.id,
                                    name=c.name,
                                    is_error=True,
                                    content="Prior run stopped before a reply was recorded",
                                )
                            )
            return self._start(list(old.tools), history, prompt)

    def result(self, agent_id, wait=False):
        job = self._get(agent_id)
        with job.changed:
            if wait:
                job.changed.wait_for(
                    lambda: (
                        job.status in TERMINAL or (job.status == "waiting_for_parent" and not job.cancelled)
                    )
                )
            return job.snapshot()

    def steer(self, agent_id, message):
        job = self._get(agent_id)
        with job.changed:
            if job.status in TERMINAL or job.cancelled or not job.accepting_guidance:
                raise ValueError("Steering requires an active child")
            job.steering.append(message)
            return job.snapshot()

    def send(self, agent_id, message):
        job = self._get(agent_id)
        with job.changed:
            if job.status != "waiting_for_parent" or job.cancelled:
                raise ValueError("Child is not waiting for a parent reply")
            job.reply, job.question, job.status = message, None, "running"
            job.changed.notify_all()
            return job.snapshot()

    def cancel(self, agent_id):
        job = self._get(agent_id)
        with job.changed:
            if job.status in TERMINAL or job.cancelled:
                raise ValueError("Cancellation requires an active child")
            job.cancelled = True
            job.changed.notify_all()
            return {"agent_id": agent_id, "acknowledged": True}

    def _ask(self, job, question):
        with job.changed:
            job.guard()
            job.status, job.question = "waiting_for_parent", question
            job.changed.notify_all()
            # A single absolute deadline covers calls, tool dispatch and parent
            # waits. Steering never answers a pending question implicitly.
            job.changed.wait_for(
                lambda: job.reply is not None or job.cancelled,
                timeout=max(0, job.deadline - time.monotonic()),
            )
            job.guard()
            answer, job.reply = job.reply, None
            return answer

    def _trace(self, job, record):
        path = self.parent.state_dir / "children" / (job.agent_id + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(record, ensure_ascii=False) + "\n")

    @staticmethod
    def _exchange(job, connection, operation, payload):
        job.guard()
        connection.send((operation, payload))
        while not connection.poll(min(0.05, max(0, job.deadline - time.monotonic()))):
            job.guard()
        job.guard()
        ok, value = connection.recv()
        if not ok:
            raise RuntimeError(value)
        return value

    def _work(self, job):
        status, summary, error = "failed", "", None
        proc = parent_conn = child_conn = None
        try:
            # A thread alone cannot interrupt a blocked provider or filesystem
            # read. The process receives only authorized read tools. MCP keeps its
            # event loop in the parent and cancels the in-flight future on stop.
            ctx = mp.get_context("spawn")
            parent_conn, child_conn = ctx.Pipe()
            local = {k: v for k, v in job.tools.items() if isinstance(v, WorkspaceTool)}
            proc = ctx.Process(
                target=model_worker, args=(child_conn, self.parent.backend, local), daemon=True
            )
            proc.start()
            child_conn.close()
            optional = job.tools.copy()
            optional["ask_parent"] = Action(
                "ask_parent",
                "Pause to request a clarification.",
                Question,
                lambda question: self._ask(job, question),
            )
            definitions = [t.definition() for t in optional.values()]
            system = ROLE + "\n" + self.parent.project_context()
            for turn in range(1, self.turns + 1):
                with job.changed:
                    job.guard()
                    # Once the last permitted request starts, there is no next
                    # model turn on which a newly acknowledged steer can arrive.
                    job.accepting_guidance = turn < self.turns
                    for message in job.steering:
                        job.history.append(UserMessage(content="Parent guidance: " + message))
                    job.steering.clear()
                validate_history(job.history)
                budget = inspect_request(job.history, definitions, system, self.parent.input_budget)
                if not budget["fits"]:
                    raise ValueError("Child request exceeds input budget")
                start = time.monotonic()
                self._trace(
                    job,
                    {
                        "turn": turn,
                        "request": budget["request"],
                        "estimated_input_tokens": budget["input_tokens"],
                    },
                )
                assistant, usage = self._exchange(
                    job, parent_conn, "model", (job.history, definitions, system)
                )
                if assistant.finish_reason not in {"stop", "tool_calls"}:
                    raise ValueError(f"Child model stopped: {assistant.finish_reason}")
                placeholders = [
                    ToolMessage(tool_call_id=c.id, name=c.name, content="") for c in assistant.tool_calls
                ]
                validate_history([*job.history, assistant, *placeholders])
                job.history.append(assistant)
                self._trace(
                    job,
                    {
                        "response": assistant.model_dump(mode="json"),
                        "provider_usage": usage,
                        "elapsed_ms": round((time.monotonic() - start) * 1000),
                    },
                )
                if not assistant.tool_calls:
                    # An instruction can arrive while the provider is producing
                    # its final text. Consume acknowledged steering on another
                    # turn instead of silently discarding it at this boundary.
                    with job.changed:
                        job.guard()
                        if job.steering:
                            continue
                        job.accepting_guidance = False
                    summary = assistant.content.strip()
                    status = (
                        "no_evidence"
                        if not summary or summary.upper().startswith("NO_EVIDENCE")
                        else "completed"
                    )
                    break
                for c in assistant.tool_calls:
                    job.guard()
                    tool_start = time.monotonic()
                    tool = optional.get(c.name)
                    if tool is None:
                        output = ToolOutput(content=f"Tool not permitted: {c.name}", is_error=True)
                    elif c.name in local:
                        output = self._exchange(job, parent_conn, c.name, c.arguments)
                    elif c.name == "ask_parent":
                        output = tool.invoke(c.arguments)
                    else:
                        output = tool.invoke(c.arguments, guard=job.guard)
                    job.guard()
                    reply = ToolMessage(tool_call_id=c.id, name=c.name, **output.model_dump())
                    job.history.append(reply)
                    self._trace(
                        job,
                        {
                            "observation": reply.model_dump(mode="json"),
                            "elapsed_ms": round((time.monotonic() - tool_start) * 1000),
                        },
                    )
            else:
                error = f"Child exhausted its {self.turns} model turns"
        except InterruptedError as exc:
            status, error = "cancelled", str(exc)
        except TimeoutError as exc:
            status, error = "timed_out", str(exc)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        finally:
            if parent_conn:
                parent_conn.close()
            if child_conn:
                child_conn.close()
            if proc is not None and proc.pid is not None:
                proc.terminate()
                proc.join(1)
                if proc.is_alive():
                    proc.kill()
                    proc.join()
                proc.close()
            with job.changed:
                if job.cancelled:
                    status, error = "cancelled", "Parent cancelled this run"
                elif time.monotonic() >= job.deadline:
                    status, error = "timed_out", "Child deadline expired"
                job.status, job.summary, job.error, job.question = status, summary, error, None
                try:
                    # The parent may exit without polling again. Persist the
                    # terminal event even for cancellation during runner cleanup.
                    self._trace(job, {"event": "finished", **job.snapshot()})
                except OSError as exc:
                    job.status, job.error = "failed", f"Could not record terminal state: {exc}"
                finally:
                    job.changed.notify_all()

    def close(self):
        self.closed = True
        for job in self.jobs.values():
            with job.changed:
                if job.status not in TERMINAL:
                    job.cancelled = True
                    job.changed.notify_all()
        for job in self.jobs.values():
            job.thread.join()
