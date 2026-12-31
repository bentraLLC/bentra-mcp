"""Tool definitions grouped into toolsets. Each module's build(client) returns ToolSpecs."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from uuid import UUID

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BeforeValidator, Field

Org = Annotated[
    str | None,
    Field(
        description="Organization slug to act in. Omit when you belong to one organization; "
        "see list_organizations."
    ),
]


def _admin_for_owner(role: object) -> object:
    """`owner` was the name of the workspace Admin role: still taken, never advertised."""
    return "admin" if role == "owner" else role


WorkspaceRole = Annotated[
    Literal["admin", "member"],
    BeforeValidator(_admin_for_owner),
    Field(
        description="admin: manages the workspace, its members and groups, and every stack in it. "
        "member: works in it."
    ),
]


@dataclass(frozen=True)
class ToolSpec:
    fn: Callable[..., Any]
    read_only: bool = False
    destructive: bool = False
    idempotent: bool = False

    @property
    def name(self) -> str:
        return self.fn.__name__


def read(fn: Callable[..., Any]) -> ToolSpec:
    return ToolSpec(fn, read_only=True, idempotent=True)


def write(fn: Callable[..., Any], *, idempotent: bool = False) -> ToolSpec:
    return ToolSpec(fn, idempotent=idempotent)


def destructive(fn: Callable[..., Any], *, idempotent: bool = False) -> ToolSpec:
    return ToolSpec(fn, destructive=True, idempotent=idempotent)


def maintainer_body(user: str | None, group: str | None) -> dict[str, list[str]]:
    """{"users": [email]} or {"groups": [id]} for a connector or collection maintainer (the
    API adds lists, all or nothing)."""
    if bool(user) == bool(group):
        raise ToolError("Pass either user (an email) or group (a group UUID).")
    return {"users": [user]} if user else {"groups": [uid(group, "group")]}


def uid(value: str, what: str) -> str:
    """Validate an ID before it goes into a URL path."""
    try:
        return str(UUID(str(value)))
    except ValueError as exc:
        raise ToolError(f"{what} must be a UUID, got {value!r}.") from exc
