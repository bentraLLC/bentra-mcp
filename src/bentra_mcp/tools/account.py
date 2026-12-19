"""The account console's API: administer a Bentra account (an Enterprise License) across its
organizations. Account admins only, and separate from every organization tool: being an
account admin gives no access inside an organization, and an organization role gives none
here. Needs the account console on the plan (402 otherwise).

Locally: BENTRA_ACCOUNT and BENTRA_ACCOUNT_TOKEN (account console, API tokens). Hosted: tick
"Let it administer the account" when connecting."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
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
UserStatus = Literal["active", "suspended", "removed"]
UserId = Annotated[str, Field(description="The user's `id` from list_account_users.")]
GroupId = Annotated[str, Field(description="The group's `id` from list_account_groups.")]
IdentityDomainId = Annotated[
    str,
    Field(
        description="Domain `id` from get_account_identity (starts with org_domain_).",
        pattern=r"^[A-Za-z0-9_]{1,64}$",
    ),
]
PrincipalId = Annotated[
    str,
    Field(
        description="The service principal's `id` from list_service_principals.",
        pattern=r"^[a-z0-9]{6,32}$",
    ),
]
OrganizationId = Annotated[
    str,
    Field(
        description="The organization's ID (`id` from list_organizations_of_account).",
        pattern=r"^[a-z0-9][a-z0-9-]*$",
    ),
]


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

    async def list_account_users(
        q: Annotated[str | None, Field(description="Part of a name or email.")] = None,
        status: Annotated[
            UserStatus | None,
            Field(description="active, suspended or removed. Default: active and suspended."),
        ] = None,
        role: Annotated[
            Literal["admin", "user"] | None, Field(description="admin = account admins only.")
        ] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[int, Field(ge=1, le=100)] = 25,
        account: Account = None,
    ) -> dict[str, Any]:
        """Everyone in the account: `id` (the user's account id, for the other user tools),
        `email`, `name`, `role`, `status`, how they joined (`sources`) and the
        `organizations` they are in with their role in each. Being in the account gives no
        access by itself."""
        return await client.account_request(
            "GET",
            account,
            "users/",
            params={"q": q, "status": status, "role": role, "page": page, "page_size": page_size},
        )

    async def get_account_user(user_id: UserId, account: Account = None) -> dict[str, Any]:
        """One account user, with their organizations and the workspaces they hold in each."""
        return await client.account_request("GET", account, f"users/{uid(user_id, 'user_id')}/")

    async def invite_account_user(
        email: Annotated[str, Field(description="Who to invite.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Email someone an invitation to join the account. Accepting makes them an account
        user with no access to anything until you assign an organization
        (assign_user_to_organization)."""
        return await client.account_request("POST", account, "invitations/", json={"email": email})

    async def list_account_invitations(account: Account = None) -> dict[str, Any]:
        """Invitations to the account that are still waiting to be accepted."""
        return await client.account_request("GET", account, "invitations/")

    async def revoke_account_invitation(
        invitation_id: Annotated[str, Field(description="`id` from list_account_invitations.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Cancel a pending invitation: its link stops working."""
        return await client.account_request(
            "DELETE", account, f"invitations/{uid(invitation_id, 'invitation_id')}/"
        )

    async def suspend_account_user(user_id: UserId, account: Account = None) -> dict[str, Any]:
        """Shut a user out of every organization in the account, by sign-in and by API
        token, without removing anything they have. Lasts until reactivate_account_user.
        Confirm with the user before calling."""
        return await client.account_request(
            "POST", account, f"users/{uid(user_id, 'user_id')}/suspend/"
        )

    async def reactivate_account_user(user_id: UserId, account: Account = None) -> dict[str, Any]:
        """Lift a suspension: the user gets back the access they had."""
        return await client.account_request(
            "POST", account, f"users/{uid(user_id, 'user_id')}/reactivate/"
        )

    async def remove_account_user(user_id: UserId, account: Account = None) -> dict[str, Any]:
        """Remove a user from the account: out of every organization on it, with their
        workspace and workflow roles, and their API tokens revoked. Refused if they are the
        last owner of an organization or the last account admin. Can't be undone. Confirm
        with the user before calling."""
        return await client.account_request("DELETE", account, f"users/{uid(user_id, 'user_id')}/")

    async def assign_user_to_organization(
        user_id: UserId,
        organization: OrganizationId,
        role: Annotated[
            Literal["owner", "admin", "member", "requester"],
            Field(description="requester = request portal only."),
        ] = "member",
        account: Account = None,
    ) -> dict[str, Any]:
        """Put an account user in one of the account's organizations with a role, or change
        the role they have there. Needs a free seat in that organization's plan."""
        return await client.account_request(
            "PUT",
            account,
            f"users/{uid(user_id, 'user_id')}/organizations/{organization}/",
            json={"role": role},
        )

    async def unassign_user_from_organization(
        user_id: UserId, organization: OrganizationId, account: Account = None
    ) -> dict[str, Any]:
        """Take a user out of an organization: they lose its workspaces, roles and API
        tokens. They stay in the account. Confirm with the user before calling."""
        return await client.account_request(
            "DELETE", account, f"users/{uid(user_id, 'user_id')}/organizations/{organization}/"
        )

    async def assign_user_to_workspace(
        user_id: UserId,
        organization: OrganizationId,
        workspace: Annotated[str, Field(description="Workspace slug, e.g. default.")],
        role: Literal["owner", "member"] = "member",
        account: Account = None,
    ) -> dict[str, Any]:
        """Give a user a role in a workspace, or change it. They must already be in the
        organization (assign_user_to_organization) as more than a requester."""
        return await client.account_request(
            "PUT",
            account,
            f"users/{uid(user_id, 'user_id')}/organizations/{organization}/workspaces/{workspace}/",
            json={"role": role},
        )

    async def unassign_user_from_workspace(
        user_id: UserId,
        organization: OrganizationId,
        workspace: Annotated[str, Field(description="Workspace slug.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Take a user out of a workspace. They stay in the organization."""
        return await client.account_request(
            "DELETE",
            account,
            f"users/{uid(user_id, 'user_id')}/organizations/{organization}/workspaces/{workspace}/",
        )

    async def list_organizations_of_account(account: Account = None) -> dict[str, Any]:
        """Every organization on the account: `id` (pass it as `organization` here, or as
        `org` to organization tools if you are a member), `name`, and how many platform
        `users` and `requesters` it has."""
        return await client.account_request("GET", account, "organizations/")

    async def create_organization_in_account(
        name: Annotated[str, Field(description="The new organization's name.")],
        owner: Annotated[
            str, Field(description="Email of an account user who will own the organization.")
        ],
        account: Account = None,
    ) -> dict[str, Any]:
        """Create an organization on the account, owned by `owner`. The caller gets no
        access to it unless they are the owner. Counts against the plan's organization
        limit. Confirm with the user before calling."""
        return await client.account_request(
            "POST", account, "organizations/", json={"name": name, "owner": owner}
        )

    async def list_account_groups(
        q: Annotated[str | None, Field(description="Part of a group name.")] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[int, Field(ge=1, le=100)] = 25,
        account: Account = None,
    ) -> dict[str, Any]:
        """The account's groups: `id`, `name`, how many `members` and how many
        `organizations` each is assigned to, and `directory_managed` (synced from the
        identity provider: read-only). A group gives access only where it is assigned."""
        return await client.account_request(
            "GET", account, "groups/", params={"q": q, "page": page, "page_size": page_size}
        )

    async def get_account_group(group_id: GroupId, account: Account = None) -> dict[str, Any]:
        """One account group with its `assignments`: each organization it is assigned to,
        the role its members get there, and the workspaces it has in that organization."""
        return await client.account_request("GET", account, f"groups/{uid(group_id, 'group_id')}/")

    async def create_account_group(
        name: Annotated[str, Field(description="Unique in the account.")],
        description: str = "",
        account: Account = None,
    ) -> dict[str, Any]:
        """Create an account group. It gives no access until it has members
        (add_account_group_members) and is assigned (assign_group_to_organization)."""
        return await client.account_request(
            "POST", account, "groups/", json={"name": name, "description": description}
        )

    async def update_account_group(
        group_id: GroupId,
        name: str | None = None,
        description: str | None = None,
        account: Account = None,
    ) -> dict[str, Any]:
        """Rename or describe an account group. Its copies inside organizations follow."""
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if not body:
            raise ToolError("Pass a name or a description to change.")
        return await client.account_request(
            "PATCH", account, f"groups/{uid(group_id, 'group_id')}/", json=body
        )

    async def delete_account_group(group_id: GroupId, account: Account = None) -> dict[str, Any]:
        """Delete an account group. Members who were in an organization only through it
        leave that organization. Can't be undone. Confirm with the user before calling."""
        return await client.account_request(
            "DELETE", account, f"groups/{uid(group_id, 'group_id')}/"
        )

    async def list_account_group_members(
        group_id: GroupId,
        kind: Annotated[
            Literal["member", "group"],
            Field(description="member = users and service principals; group = nested groups."),
        ] = "member",
        q: Annotated[str | None, Field(description="Part of a name or email.")] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[int, Field(ge=1, le=100)] = 25,
        account: Account = None,
    ) -> dict[str, Any]:
        """The direct members of an account group. Each result has a `kind`: `user` or
        `service_principal`, or with kind="group" the groups nested in it (whose members
        count as members of this group too)."""
        return await client.account_request(
            "GET",
            account,
            f"groups/{uid(group_id, 'group_id')}/members/",
            params={
                "kind": "group" if kind == "group" else None,
                "q": q,
                "page": page,
                "page_size": page_size,
            },
        )

    async def add_account_group_members(
        group_id: GroupId,
        users: Annotated[
            list[str] | None,
            Field(description="Account users, by email or `id`.", max_length=100),
        ] = None,
        groups: Annotated[
            list[str] | None,
            Field(description="Other account groups to nest in this one, by `id`.", max_length=100),
        ] = None,
        service_principals: Annotated[
            list[str] | None,
            Field(description="Service principals, by `id`.", max_length=100),
        ] = None,
        account: Account = None,
    ) -> dict[str, Any]:
        """Add users, service principals and other groups to an account group, all or
        nothing. Everyone in a group you add, including groups nested inside it, becomes a
        member. They join every organization this group reaches, if it has seats; anyone
        without a seat is left out and recorded in the account's audit log. A group can't
        contain itself or a group it is inside of."""
        body = {
            key: value
            for key, value in {
                "users": users,
                "groups": [uid(g, "groups") for g in groups or []],
                "service_principals": service_principals,
            }.items()
            if value
        }
        if not body:
            raise ToolError("Pass users, groups or service_principals to add.")
        return await client.account_request(
            "POST", account, f"groups/{uid(group_id, 'group_id')}/members/", json=body
        )

    async def remove_account_group_member(
        group_id: GroupId,
        user: Annotated[str | None, Field(description="A user's email or `id`.")] = None,
        group: Annotated[str | None, Field(description="A nested group's `id`.")] = None,
        service_principal: Annotated[
            str | None, Field(description="A service principal's `id`.")
        ] = None,
        account: Account = None,
    ) -> dict[str, Any]:
        """Remove one member from a group: a user, a service principal or a nested group.
        Whoever was in an organization only through it leaves that organization. Confirm
        with the user before calling."""
        given = {
            "user": user,
            "group": uid(group, "group") if group else None,
            "service_principal": service_principal,
        }
        body = {key: value for key, value in given.items() if value}
        if len(body) != 1:
            raise ToolError("Pass exactly one of user, group or service_principal.")
        return await client.account_request(
            "POST", account, f"groups/{uid(group_id, 'group_id')}/members/remove/", json=body
        )

    async def assign_group_to_organization(
        group_id: GroupId,
        organization: OrganizationId,
        role: Annotated[
            Literal["member", "requester"],
            Field(description="What its members become there. requester = portal only."),
        ] = "member",
        account: Account = None,
    ) -> dict[str, Any]:
        """Give a group's members a role in one of the account's organizations, or change
        the role. Every member needs a seat: with too few, nothing is assigned and the
        answer says how many are needed. Owners and admins are assigned to a person
        (assign_user_to_organization), never through a group."""
        return await client.account_request(
            "PUT",
            account,
            f"groups/{uid(group_id, 'group_id')}/organizations/{organization}/",
            json={"role": role},
        )

    async def unassign_group_from_organization(
        group_id: GroupId, organization: OrganizationId, account: Account = None
    ) -> dict[str, Any]:
        """Take a group out of an organization: members who were there only through it
        leave, and the group loses its workspaces there. Confirm with the user first."""
        return await client.account_request(
            "DELETE", account, f"groups/{uid(group_id, 'group_id')}/organizations/{organization}/"
        )

    async def assign_group_to_workspace(
        group_id: GroupId,
        organization: OrganizationId,
        workspace: Annotated[str, Field(description="Workspace slug, e.g. default.")],
        role: Literal["owner", "member"] = "member",
        account: Account = None,
    ) -> dict[str, Any]:
        """Give a group a role in a workspace of an organization it is assigned to."""
        return await client.account_request(
            "PUT",
            account,
            f"groups/{uid(group_id, 'group_id')}/organizations/{organization}"
            f"/workspaces/{workspace}/",
            json={"role": role},
        )

    async def unassign_group_from_workspace(
        group_id: GroupId,
        organization: OrganizationId,
        workspace: Annotated[str, Field(description="Workspace slug.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Take a group out of a workspace. It stays assigned to the organization."""
        return await client.account_request(
            "DELETE",
            account,
            f"groups/{uid(group_id, 'group_id')}/organizations/{organization}"
            f"/workspaces/{workspace}/",
        )

    async def list_account_previews(account: Account = None) -> dict[str, Any]:
        """Features in preview that this account may switch on: `key`, `name`,
        `description`, `stage` (beta or private_preview) and whether each is `enabled`.
        Empty when Bentra has nothing in preview."""
        return await client.account_request("GET", account, "previews/")

    async def set_account_preview(
        key: Annotated[
            str,
            Field(description="`key` from list_account_previews.", pattern=r"^[a-z0-9][a-z0-9-]*$"),
        ],
        enabled: bool,
        account: Account = None,
    ) -> dict[str, Any]:
        """Switch a preview on or off for every organization on the account. It changes
        nobody's permissions. Confirm with the user before calling."""
        return await client.account_request(
            "PUT", account, f"previews/{key}/", json={"enabled": enabled}
        )

    async def list_service_principals(
        q: Annotated[str | None, Field(description="Part of a name.")] = None,
        page: Annotated[int, Field(ge=1)] = 1,
        page_size: Annotated[int, Field(ge=1, le=100)] = 25,
        account: Account = None,
    ) -> dict[str, Any]:
        """The account's service principals (identities for automation): `id`, `name`,
        `status` (active or disabled) and how many `organizations` each is in. They can't
        sign in, approve requests or own an organization, and use no seat."""
        return await client.account_request(
            "GET",
            account,
            "service-principals/",
            params={"q": q, "page": page, "page_size": page_size},
        )

    async def get_service_principal(
        principal_id: PrincipalId, account: Account = None
    ) -> dict[str, Any]:
        """One service principal: its `organizations` with the role in each, and its
        `tokens` (which organization each is for, when it expires, when it was last used;
        never the token itself)."""
        return await client.account_request("GET", account, f"service-principals/{principal_id}/")

    async def create_service_principal(
        name: Annotated[str, Field(description="Unique in the account, e.g. deploy pipeline.")],
        description: str = "",
        account: Account = None,
    ) -> dict[str, Any]:
        """Create a service principal. It can do nothing until it is assigned to an
        organization (assign_service_principal_to_organization) and a token is issued for
        it in the account console (a token is shown once, to a person, never to an agent)."""
        return await client.account_request(
            "POST",
            account,
            "service-principals/",
            json={"name": name, "description": description},
        )

    async def update_service_principal(
        principal_id: PrincipalId,
        name: str | None = None,
        description: str | None = None,
        account: Account = None,
    ) -> dict[str, Any]:
        """Rename or describe a service principal."""
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if not body:
            raise ToolError("Pass a name or a description to change.")
        return await client.account_request(
            "PATCH", account, f"service-principals/{principal_id}/", json=body
        )

    async def disable_service_principal(
        principal_id: PrincipalId, account: Account = None
    ) -> dict[str, Any]:
        """Stop a service principal working everywhere at once: every token it has is
        refused until it is enabled again. Confirm with the user before calling."""
        return await client.account_request(
            "POST", account, f"service-principals/{principal_id}/disable/"
        )

    async def enable_service_principal(
        principal_id: PrincipalId, account: Account = None
    ) -> dict[str, Any]:
        """Let a disabled service principal work again; its tokens are valid again."""
        return await client.account_request(
            "POST", account, f"service-principals/{principal_id}/enable/"
        )

    async def delete_service_principal(
        principal_id: PrincipalId, account: Account = None
    ) -> dict[str, Any]:
        """Delete a service principal: it leaves every organization and all its tokens are
        revoked. Can't be undone. Confirm with the user before calling."""
        return await client.account_request(
            "DELETE", account, f"service-principals/{principal_id}/"
        )

    async def assign_service_principal_to_organization(
        principal_id: PrincipalId,
        organization: OrganizationId,
        role: Annotated[
            Literal["member", "admin"], Field(description="Never owner: a person owns.")
        ] = "member",
        account: Account = None,
    ) -> dict[str, Any]:
        """Put a service principal in one of the account's organizations as Member or
        Admin, or change which. It uses no seat."""
        return await client.account_request(
            "PUT",
            account,
            f"service-principals/{principal_id}/organizations/{organization}/",
            json={"role": role},
        )

    async def unassign_service_principal_from_organization(
        principal_id: PrincipalId, organization: OrganizationId, account: Account = None
    ) -> dict[str, Any]:
        """Take a service principal out of an organization; its token there is revoked.
        Confirm with the user before calling."""
        return await client.account_request(
            "DELETE", account, f"service-principals/{principal_id}/organizations/{organization}/"
        )

    async def revoke_service_principal_token(
        principal_id: PrincipalId,
        token_id: Annotated[str, Field(description="`id` of a token from get_service_principal.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Revoke one of a service principal's tokens: anything using it stops at once.
        Confirm with the user before calling."""
        return await client.account_request(
            "DELETE",
            account,
            f"service-principals/{principal_id}/tokens/{uid(token_id, 'token_id')}/",
        )

    async def get_account_identity(account: Account = None) -> dict[str, Any]:
        """The account's identity configuration, shared by every organization on it: its
        single sign-on connection and state, its Directory Sync, its allowed email domains
        (with the DNS TXT record to add while pending), and each organization's own
        automatic-join setting (`organizations[].jit_role`). An account has one connection
        and one directory; `problems` says when WorkOS holds more."""
        return await client.account_request("GET", account, "identity/")

    async def add_account_domain(
        domain: Annotated[str, Field(description="Email domain, like acme.com.")],
        account: Account = None,
    ) -> dict[str, Any]:
        """Add an allowed email domain for the account. It starts pending: tell the user to
        add the returned DNS TXT record (txt_name / txt_value), then call
        verify_account_domain."""
        return await client.account_request(
            "POST", account, "identity/domains/", json={"domain": domain}
        )

    async def verify_account_domain(
        domain_id: IdentityDomainId, account: Account = None
    ) -> dict[str, Any]:
        """Check a pending domain's DNS TXT record now. DNS changes can take a while; if
        `verified` is still false, ask the user to retry later."""
        return await client.account_request(
            "POST", account, f"identity/domains/{domain_id}/verify/"
        )

    async def remove_account_domain(
        domain_id: IdentityDomainId, account: Account = None
    ) -> dict[str, Any]:
        """Remove an allowed email domain from the account. People at it stop being sent to
        the identity provider, in every organization. Confirm with the user first."""
        return await client.account_request("DELETE", account, f"identity/domains/{domain_id}/")

    async def get_account_setup_link(
        intent: Literal["sso", "dsync", "domain_verification"] = "sso",
        account: Account = None,
    ) -> dict[str, Any]:
        """A single-use link (about 5 minutes) to the WorkOS setup assistant for the
        account: `sso` connects or changes its identity provider, `dsync` its directory,
        `domain_verification` verifies a domain. Give the link to the user; a person
        completes setup, you can't."""
        return await client.account_request(
            "POST", account, "identity/setup-link/", json={"intent": intent}
        )

    async def set_organization_auto_join(
        organization: OrganizationId,
        jit_role: Annotated[
            Literal["off", "requester", "member"],
            Field(description="off = invite or assign only."),
        ],
        account: Account = None,
    ) -> dict[str, Any]:
        """Choose whether someone at a verified domain who signs in through the account's
        single sign-on joins this organization without an invite, and as what. Off by
        default; each organization is set on its own. Existing members keep their role."""
        return await client.account_request(
            "PUT",
            account,
            f"identity/organizations/{organization}/",
            json={"jit_role": jit_role},
        )

    return [
        read(get_account_identity),
        write(add_account_domain),
        write(verify_account_domain, idempotent=True),
        destructive(remove_account_domain, idempotent=True),
        write(get_account_setup_link),
        write(set_organization_auto_join, idempotent=True),
        read(list_service_principals),
        read(get_service_principal),
        write(create_service_principal),
        write(update_service_principal, idempotent=True),
        destructive(disable_service_principal, idempotent=True),
        write(enable_service_principal, idempotent=True),
        destructive(delete_service_principal, idempotent=True),
        write(assign_service_principal_to_organization, idempotent=True),
        destructive(unassign_service_principal_from_organization, idempotent=True),
        destructive(revoke_service_principal_token, idempotent=True),
        read(list_account_previews),
        write(set_account_preview, idempotent=True),
        read(list_account_groups),
        read(get_account_group),
        write(create_account_group),
        write(update_account_group, idempotent=True),
        destructive(delete_account_group, idempotent=True),
        read(list_account_group_members),
        write(add_account_group_members, idempotent=True),
        destructive(remove_account_group_member, idempotent=True),
        write(assign_group_to_organization, idempotent=True),
        destructive(unassign_group_from_organization, idempotent=True),
        write(assign_group_to_workspace, idempotent=True),
        destructive(unassign_group_from_workspace, idempotent=True),
        read(list_accounts),
        read(get_account),
        read(list_account_admins),
        write(grant_account_admin, idempotent=True),
        destructive(revoke_account_admin, idempotent=True),
        read(list_account_audit_events),
        read(list_account_users),
        read(get_account_user),
        write(invite_account_user),
        read(list_account_invitations),
        destructive(revoke_account_invitation, idempotent=True),
        destructive(suspend_account_user),
        write(reactivate_account_user),
        destructive(remove_account_user, idempotent=True),
        write(assign_user_to_organization, idempotent=True),
        destructive(unassign_user_from_organization, idempotent=True),
        write(assign_user_to_workspace, idempotent=True),
        destructive(unassign_user_from_workspace, idempotent=True),
        read(list_organizations_of_account),
        write(create_organization_in_account),
    ]
