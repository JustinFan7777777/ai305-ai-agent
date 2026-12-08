"""Composition root kept stable while coursework modules are integrated."""

import sys
from dataclasses import dataclass
from pathlib import Path

from pilab_support.llm import LiteLLMBackend

from pilab.core import Agent
from pilab.tools import BashTool, ReadTool, WriteTool
from pilab.tools.filesystem import EditTool, FindTool, SearchTool


@dataclass(frozen=True, slots=True)
class AppConfig:
    cwd: Path
    model: str
    api_key: str | None = None
    api_base: str | None = None
    provider: str | None = None
    session: Path | None = None
    mcp_url: str | None = None
    skills: tuple[str, ...] = ()
    context_limit: int = 32000
    output_reserve: int = 4000
    compact_at: int = 20000


def create_agent(config: AppConfig, *, backend=None) -> Agent:
    cwd = config.cwd.resolve()
    if not cwd.is_dir():
        raise ValueError(f"Workspace is not a directory: {cwd}")
    agent = Agent(
        backend=backend
        or LiteLLMBackend(
            config.model,
            api_key=config.api_key,
            api_base=config.api_base,
            provider=config.provider,
            max_tokens=config.output_reserve,
        ),
        system_prompt=(
            "You are a coding assistant. Inspect source before changing it. Prefer exact edits. "
            "Use the provided MCP tools for remote data. A successful result can be empty or zero. "
            "For server-side Code Mode send the program through that tool and propagate errors. "
            "When asked to use separate readers, launch them before waiting; give each its exact "
            "tool names and a self-contained brief. Collect each result with wait=true, reply to "
            "clarification questions, and cite sources and gaps in the final answer. "
            f"The current working directory is {cwd}."
        ),
        tools=[FindTool(cwd), SearchTool(cwd), ReadTool(cwd), EditTool(cwd), WriteTool(cwd), BashTool(cwd)],
        repository=True,
        workspace=cwd,
        session=config.session,
        skills=config.skills,
        context_limit=config.context_limit,
        output_reserve=config.output_reserve,
        compact_at=config.compact_at,
    )
    if config.mcp_url:
        from pilab.tools.mcp import McpBridge

        try:
            agent.bridge = McpBridge(config.mcp_url, {*agent.tools, "ask_parent"})
            agent.tools.update({tool.name: tool for tool in agent.bridge.tools})
            for notice in agent.bridge.notices:
                print(notice, file=sys.stderr)
                agent.system_prompt += "\n" + notice
                agent._event({"event": "mcp_discovery_warning", "message": notice})
        except Exception as exc:
            notice = f"MCP service unavailable ({type(exc).__name__}); local tools remain available."
            print(notice, file=sys.stderr)
            agent.system_prompt += "\n" + notice
            agent._event({"event": "mcp_unavailable", "message": notice})
    return agent
