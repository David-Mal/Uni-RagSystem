"""MCP client side of the orchestrator (plan §5.7): one session per request, ``list_tools``, injected arguments.

``McpTools`` starts ``src.mcp_server.server`` as a stdio subprocess. ``InProcessTools`` talks to a server object in the
same process, for tests. Both expose the same async interface, and both inject ``log_id`` and the allowed sets, which
neither the controller nor a model ever sets.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from src.orchestrator.actions import inject

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Scope:
    """What the orchestrator injects into every call: the log and the sets the gate allows."""

    log_id: str
    allowed_exercise_ids: frozenset[str]
    excluded_exercise_ids: frozenset[str] = frozenset()
    allowed_hypotheses: frozenset[str] = frozenset()


@dataclass
class CallRecord:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]


class ToolSession(Protocol):
    """An open MCP session: the tool list and a call that returns the tool's JSON."""

    tools: list[dict[str, Any]]
    calls: list[CallRecord]

    async def call(self, name: str, **arguments: Any) -> dict[str, Any]: ...


def _json(result: Any) -> dict[str, Any]:
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        text = result.content[0].text if result.content else "tool error"
        return {"code": "tool_exception", "message": text}
    return json.loads(result.content[0].text)


@dataclass
class _Session:
    raw: Any
    scope: Scope
    tools: list[dict[str, Any]] = field(default_factory=list)
    calls: list[CallRecord] = field(default_factory=list)

    async def call(self, name: str, **arguments: Any) -> dict[str, Any]:
        """Call a tool by name with the scope injected. Unknown tools raise ``KeyError``."""
        schema = next((t["input_schema"] for t in self.tools if t["name"] == name), None)
        if schema is None:
            raise KeyError(f"no tool {name!r} on the server")
        args = inject(name, arguments, schema, self.scope)
        result = _json(await self.raw.call_tool(name, args))
        self.calls.append(CallRecord(name, args, result))
        return result


async def _list(raw: Any) -> list[dict[str, Any]]:
    listed = await raw.list_tools()
    tools = getattr(listed, "tools", listed)
    return [
        {"name": t.name, "description": t.description or "", "input_schema": dict(_attr(t, "input_schema", "inputSchema"))}
        for t in tools
    ]


def _attr(obj: Any, *names: str) -> Any:
    """SDK 2.x uses snake_case attributes, 1.x camelCase; read whichever exists."""
    for name in names:
        if hasattr(obj, name):
            return getattr(obj, name)
    raise AttributeError(names[0])


@asynccontextmanager
async def mcp_session(scope: Scope, *, env: Mapping[str, str] | None = None) -> AsyncIterator[_Session]:
    """Start the MCP server over stdio for one request and close it afterwards."""
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    full_env = {**os.environ, "PYTHONPATH": str(REPO_ROOT), **(env or {})}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "src.mcp_server.server"], env=full_env, cwd=REPO_ROOT
    )
    async with AsyncExitStack() as stack:
        read, write = await stack.enter_async_context(stdio_client(params))
        raw = await stack.enter_async_context(ClientSession(read, write))
        await raw.initialize()
        session = _Session(raw, scope)
        session.tools = await _list(raw)
        yield session


@asynccontextmanager
async def in_process_session(scope: Scope, server: Any | None = None) -> AsyncIterator[_Session]:
    """The same session on a server object in this process (``create_server()`` by default)."""
    if server is None:
        from src.mcp_server.server import create_server

        server = create_server()
    session = _Session(server, scope)
    session.tools = await _list(server)
    yield session
