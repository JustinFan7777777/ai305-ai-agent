"""Run a workspace command with bounded pipe capture and a process-group timeout."""

import hashlib
import json
import os
import selectors
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path

from pydantic import Field

from pilab.tools.base import Tool, ToolArguments, ToolOutput

TIMEOUT_SECONDS = 10
STREAM_LIMIT = 12_000


class BashArguments(ToolArguments):
    command: str = Field(min_length=1)


class BashTool(Tool):
    name = "bash"
    description = "Run Bash in the workspace for up to 10 seconds. Returns both streams and exit status."
    arguments_type = BashArguments

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def execute(self, arguments: BashArguments, *, fingerprint: bool = False) -> ToolOutput:
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TMPDIR") if k in os.environ}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        streams = {"stdout": bytearray(), "stderr": bytearray()}
        # Verification compares every byte, even after the model preview fills.
        # Hash each pipe independently so stderr cannot be mistaken for stdout.
        hashes = {k: hashlib.sha256() for k in streams} if fingerprint else {}
        deadline = time.monotonic() + TIMEOUT_SECONDS
        truncated = timed_out = False
        with (
            subprocess.Popen(
                ["/bin/bash", "-c", arguments.command],
                cwd=self.workspace,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            ) as proc,
            selectors.DefaultSelector() as selector,
        ):
            for name in streams:
                selector.register(getattr(proc, name), selectors.EVENT_READ, name)
            try:
                # Drain both pipes even after reaching their display limits. Stopping
                # reads early can block the child forever on a full stderr pipe.
                while selector.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(arguments.command, TIMEOUT_SECONDS)
                    for key, _ in selector.select(remaining):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            selector.unregister(key.fd)
                            continue
                        if fingerprint:
                            hashes[key.data].update(chunk)
                        buf = streams[key.data]
                        available = STREAM_LIMIT - len(buf)
                        truncated |= len(chunk) > available
                        buf.extend(chunk[:available])
                proc.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                # Descendants may still hold an inherited output pipe after Bash
                # exits. The entire group belongs to this one foreground tool call.
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        payload = {k: v.decode("utf-8", errors="replace") for k, v in streams.items()}
        payload.update(
            exit_code=None if timed_out else proc.returncode, timed_out=timed_out, truncated=truncated
        )
        if fingerprint:
            payload["stream_sha256"] = {k: h.hexdigest() for k, h in hashes.items()}
        if timed_out:
            payload["error"] = f"Command timed out after {TIMEOUT_SECONDS} seconds"
        return ToolOutput(content=json.dumps(payload), is_error=timed_out or proc.returncode != 0)
