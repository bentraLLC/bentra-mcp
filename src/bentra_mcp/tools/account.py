"""The account console's API: administer a Bentra account (an Enterprise License) across its
organizations. Account admins only, and separate from every organization tool: being an
account admin gives no access inside an organization, and an organization role gives none
here. Needs the account console on the plan (402 otherwise).

Locally: BENTRA_ACCOUNT and BENTRA_ACCOUNT_TOKEN (account console, API tokens). Hosted: tick
"Let it administer the account" when connecting."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..client import BentraClient
from . import ToolSpec, destructive, read, uid, write

Account = Annotated[
    str | None,
    Field(
        description="Account ID to administer. Omit when you administer one account; "
        "see list_accounts."
    ),
]
ActorType = Literal["user", "api_token", "mcp", "runner", "system"]


def build(client: BentraClient) -> list[ToolSpec]:
    async def list_accounts() -> dict[str, Any]:
        """Bentra accounts this connection can administer: `id`, `name`, `plan`. Pass an
        `id` as `account` to the other account tools. Empty when you are not an account
        admin, or did not allow account administration when connecting."""
        return {"accounts": await client.credentials.accounts()}

    async def get_account(account: Account = None) -> dict[str, Any]:
        """One account: its name, plan, how many organizations and admins it has, and which
        account features the plan includes (`sso`, `scim`, `audit_logs`)."""
        return await client.account_request("GET", account, "")

    async def list_account_admins(account: Account = None) -> dict[str, Any]:
        """The account's admins: `id` (use it with revoke_account_admin), `email`, `name`,
        `since`. Account admins run the account console; the role gives no access to any
        organization by itself."""
        return await client.account_request("GET", account, "admins/")

    async def grant_account_admin(
        email: Annotated[str, Field(description="Email of someone already in the account.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Make an account member an account admin. They can then manage the whole account.
        The person must already belong to the account (be in one of its organizations).
        Confirm with the user before calling."""
        return await client.account_request("POST", account, "admins/", json={"email": email})

    async def revoke_account_admin(
        admin_id: Annotated[str, Field(description="The admin's `id` from list_account_admins.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Remove someone's account admin role. They stay in the account, lose the account
        console, and their account API tokens stop working. The last admin can't be removed.
        Confirm with the user before calling."""
        return await client.account_request(
            "DELETE", account, f"admins/{uid(admin_id, 'admin_id')}/"
        )

    async def list_account_audit_events(
        action: Annotated[
            str | None,
            Field(description="Exact action, e.g. account.admin_granted."),
        ] = None,
        actor_type: Annotated[
            ActorType | None,
            Field(description="user, api_token, mcp (an AI agent), runner or system (Bentra)."),
        ] = None,
        actor: Annotated[str | None, Field(description="The actor's email.")] = None,
        since: Annotated[str | None, Field(description="From this date (YYYY-MM-DD).")] = None,
        until: Annotated[str | None, Field(description="Up to this date (YYYY-MM-DD).")] = None,
        cursor: Annotated[
            str | None, Field(description="`next_cursor` from the previous page.")
        ] = None,
        page_size: Annotated[int, Field(ge=1, le=200)] = 50,
        account: Account = None,
    ) -> dict[str, Any]:
        """The account's own audit log, newest first: changes to the account itself (admins,
        account API tokens), not what happens inside its organizations (use
        list_audit_events for those). `results` and `next_cursor` for the next, older page."""
        return await client.account_request(
            "GET",
            account,
            "audit/",
            params={
                "action": action,
                "actor_type": actor_type,
                "actor": actor,
                "since": since,
                "until": until,
                "cursor": cursor,
                "page_size": page_size,
            },
        )

    return [
        read(list_accounts),
        read(get_account),
        read(list_account_admins),
        write(grant_account_admin, idempotent=True),
        destructive(revoke_account_admin, idempotent=True),
        read(list_account_audit_events),
    ]
