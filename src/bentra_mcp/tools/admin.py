"""Organization administration: the organization's details, request-portal branding, form
categories and custom form icons (tools/form_icons.py), single sign-on, members and
invitations, workspaces and their members, and groups.
Everything needs the matching admin permission in Bentra; people are named by username or
email."""

import base64
import binascii
import re
from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from ..client import BentraClient
from . import Org, ToolSpec, destructive, form_icons, read, uid, write

# Bentra's limits per portal image (organizations/branding.py MAX_ASSET_BYTES).
MAX_IMAGE_BYTES = {"icon": 256 * 1024, "logo": 512 * 1024}
PORTAL_FONTS = Literal["inter", "system", "serif", "ibm_plex_sans", "source_sans_3"]
LOGO_TYPES = {"png": "image/png", "jpeg": "image/jpeg", "jpg": "image/jpeg", "webp": "image/webp"}

OrgRole = Literal["owner", "admin", "member", "requester"]
WorkspaceRole = Literal["owner", "admin", "member"]
User = Annotated[str, Field(description="Username or email of an organization member.")]
Workspace = Annotated[
    str,
    Field(
        description="Workspace slug (list_workspaces).", pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$"
    ),
]
GroupId = Annotated[str, Field(description="Group UUID (list_groups).")]
MemberId = Annotated[str, Field(description="Membership `id` from list_members.")]
DomainId = Annotated[str, Field(description="Domain `id` from get_sso (starts with org_domain_).")]
CategoryId = Annotated[str, Field(description="Category `id` from list_form_categories.")]
FormIconName = Literal[
    "file-text",
    "cloud",
    "server",
    "database",
    "layout-grid",
    "shield",
    "lock",
    "users",
    "code-xml",
    "git-branch",
    "key-round",
    "zap",
]
JitRole = Literal["off", "requester", "member"]
SetupIntent = Literal["sso", "dsync", "domain_verification"]
_WORKOS_ID = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def workos_id(value: str, what: str) -> str:
    """Validate a WorkOS ID before it goes into a URL path."""
    if not _WORKOS_ID.match(value or ""):
        raise ToolError(f"{what} must be a WorkOS ID like org_domain_01H..., got {value!r}.")
    return value


def build(client: BentraClient) -> list[ToolSpec]:
    # Organization and portal branding ---------------------------------------------------

    async def get_organization(org: Org = None) -> dict[str, Any]:
        """The organization's name, ID (`slug`, used in URLs and as `org`), description, plan
        and your role in it."""
        return await client.get(org, "organization/")

    async def update_organization(description: str, org: Org = None) -> dict[str, Any]:
        """Change the organization's description. The name and ID can't be changed here."""
        return await client.patch(org, "organization/", {"description": description})

    # Plan and account ----------------------------------------------------------------------

    async def get_plan(org: Org = None) -> dict[str, Any]:
        """The organization's plan, which features it includes, its limits and current usage.
        `users` are platform users (owners, admins, members); `requesters` are portal-only
        people, on Business and Enterprise. A null limit is unlimited, 0 is not included.
        Runs per month are never limited; `max_concurrent_runs` is how many execute at once,
        and the rest wait in the queue. Admins also see the license key. Billing is managed in
        Bentra (Settings > Billing), not here."""
        plan = await client.get(org, "plan/")
        return {key: value for key, value in plan.items() if key != "subscription"}

    async def list_account_organizations(org: Org = None) -> dict[str, Any]:
        """Organizations that share this organization's plan (account). Admins only."""
        return await client.get(org, "account/organizations/")

    async def create_account_organization(name: str, org: Org = None) -> dict[str, Any]:
        """Add an organization to this org's account (Business: up to 3, Enterprise:
        unlimited). You become its owner. Names don't have to be unique; the new org's
        `slug` is its ID."""
        return await client.post(org, "account/organizations/", {"name": name})

    async def get_preferences(org: Org = None) -> dict[str, Any]:
        """Your own Bentra preferences: the UI theme (system, light or dark). Personal to
        you, the same in every organization."""
        return await client.get(org, "me/preferences/")

    async def update_preferences(
        theme: Annotated[
            Literal["system", "light", "dark"],
            Field(description="system follows your device's light/dark setting."),
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Set your Bentra UI theme. Only changes how Bentra looks for you; the request
        portal is always light."""
        return await client.patch(org, "me/preferences/", {"theme": theme})

    async def get_portal_branding(org: Org = None) -> dict[str, Any]:
        """The request portal's branding: name, welcome message, brand and accent colours,
        font, icon and logo URLs, whether the logo is preferred over the icon, and the
        colours' contrast (accent against white; the text colour used on each)."""
        return await client.get(org, "branding/")

    async def update_portal_branding(
        portal_name: Annotated[str | None, Field(max_length=100)] = None,
        welcome_message: Annotated[str | None, Field(max_length=1000)] = None,
        brand_color: Annotated[
            str | None,
            Field(
                description="Identity colour (the portal's welcome band), hex like #0f172a; "
                "empty to reset."
            ),
        ] = None,
        accent_color: Annotated[
            str | None,
            Field(description="Buttons, links and focus, hex like #1f6feb; empty to reset."),
        ] = None,
        portal_font: PORTAL_FONTS | None = None,
        prefer_logo: Annotated[
            bool | None,
            Field(description="Show the logo rather than the icon in the portal header."),
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Brand the request portal requestors see. Only what you pass changes; an empty
        string resets that field."""
        body = {
            k: v
            for k, v in {
                "portal_name": portal_name,
                "welcome_message": welcome_message,
                "brand_color": brand_color,
                "accent_color": accent_color,
                "portal_font": portal_font,
                "prefer_logo": prefer_logo,
            }.items()
            if v is not None
        }
        if not body:
            raise ToolError("Pass at least one branding field to change.")
        return await client.patch(org, "branding/", body)

    async def upload_portal_image(
        kind: Annotated[
            Literal["icon", "logo"],
            Field(
                description="icon: square, for compact spaces and the browser tab; "
                "logo: the full logo for the portal header."
            ),
        ],
        image_base64: Annotated[str, Field(description="The image file's bytes, base64-encoded.")],
        image_format: Literal["png", "jpeg", "jpg", "webp"],
        org: Org = None,
    ) -> dict[str, Any]:
        """Set the request portal's icon (PNG, JPEG or WebP up to 256 KB) or logo (up to
        512 KB). SVG isn't accepted. Read the file and pass its bytes base64-encoded."""
        try:
            data = base64.b64decode(image_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ToolError("image_base64 isn't valid base64.") from exc
        if not data:
            raise ToolError("The image is empty.")
        if len(data) > MAX_IMAGE_BYTES[kind]:
            raise ToolError(f"The {kind} must be at most {MAX_IMAGE_BYTES[kind] // 1024} KB.")
        content_type = LOGO_TYPES[image_format]
        return await client.upload(
            org, f"branding/{kind}/", kind, (f"{kind}.{image_format}", data, content_type)
        )

    async def remove_portal_image(kind: Literal["icon", "logo"], org: Org = None) -> dict[str, Any]:
        """Remove the request portal's icon or logo. The header falls back to the other
        image, then to the portal name's initial."""
        return await client.delete(org, f"branding/{kind}/")

    # Single sign-on -------------------------------------------------------------------

    async def list_form_categories(org: Org = None) -> dict[str, Any]:
        """The organization's form categories in display order, each with how many forms are
        filed under it. Requestors browse the request portal by them and members filter the
        Forms list by them; file a form under any number with update_workflow_settings
        (`categories`)."""
        return await client.get(org, "form-categories/")

    async def create_form_category(
        name: Annotated[str, Field(min_length=1, max_length=60)],
        icon: FormIconName = "file-text",
        org: Org = None,
    ) -> dict[str, Any]:
        """Add a form category at the end of the list (owners and admins; at most 50, names
        unique ignoring case)."""
        return await client.post(org, "form-categories/", {"name": name, "icon": icon})

    async def update_form_category(
        category_id: CategoryId,
        name: Annotated[str | None, Field(min_length=1, max_length=60)] = None,
        icon: FormIconName | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a form category or change its icon. Forms filed under it keep it."""
        body = {k: v for k, v in {"name": name, "icon": icon}.items() if v is not None}
        if not body:
            raise ToolError("Pass name or icon.")
        return await client.patch(org, f"form-categories/{uid(category_id, 'category_id')}/", body)

    async def reorder_form_categories(
        category_ids: Annotated[
            list[str], Field(description="Every category id, in the new order.")
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Put the categories in this order (the portal sidebar and Forms list filter)."""
        ids = [uid(i, "category_ids") for i in category_ids]
        return await client.post(org, "form-categories/reorder/", {"ids": ids})

    async def delete_form_category(category_id: CategoryId, org: Org = None) -> dict[str, Any]:
        """Delete a form category. It is removed from every form filed under it; the forms
        themselves don't change. Returns how many forms it was removed from."""
        return await client.delete(org, f"form-categories/{uid(category_id, 'category_id')}/")

    async def get_sso(org: Org = None) -> dict[str, Any]:
        """Single sign-on as this organization sees it: the account's identity provider and
        its state, allowed email domains (with the DNS TXT record to add while pending),
        Directory Sync, and this organization's own `jit_role` (what someone at a verified
        domain becomes here on first SSO sign-in). The connection and domains are shared by
        every organization on the account. `managed_by` says who changes them: `account`
        (the account tools, e.g. get_account_identity) or `organization` (the tools here)."""
        return await client.get(org, "sso/")

    async def update_sso(jit_role: JitRole, org: Org = None) -> dict[str, Any]:
        """Set member provisioning: `off` (invite only), `requester` or `member` for people
        at verified domains who sign in through SSO without an invite. Existing members keep
        their role."""
        return await client.patch(org, "sso/", {"jit_role": jit_role})

    async def add_sso_domain(
        domain: Annotated[str, Field(description="Email domain, like acme.com.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Add an allowed email domain. It starts pending: tell the user to add the returned
        DNS TXT record (txt_name / txt_value), then call verify_sso_domain. Refused (409)
        when get_sso says `managed_by` is `account`: use add_account_domain there."""
        return await client.post(org, "sso/domains/", {"domain": domain})

    async def verify_sso_domain(domain_id: DomainId, org: Org = None) -> dict[str, Any]:
        """Check a pending domain's DNS TXT record now. DNS changes can take a while; if
        `verified` is still false, ask the user to retry later."""
        return await client.post(org, f"sso/domains/{workos_id(domain_id, 'domain_id')}/verify/")

    async def remove_sso_domain(domain_id: DomainId, org: Org = None) -> Any:
        """Remove an allowed email domain. People at it stop being sent to the identity
        provider. Confirm with the user first."""
        return await client.delete(org, f"sso/domains/{workos_id(domain_id, 'domain_id')}/")

    async def get_sso_setup_link(intent: SetupIntent = "sso", org: Org = None) -> dict[str, Any]:
        """A single-use link (about 5 minutes) to the WorkOS setup assistant: `sso` connects an
        identity provider, `dsync` sets up Directory Sync, `domain_verification` verifies a
        domain. Give the link to the user; a person completes setup, you can't. Refused (409)
        when get_sso says `managed_by` is `account`: use get_account_setup_link there."""
        return await client.post(org, "sso/setup-link/", {"intent": intent})

    # Members and invitations -----------------------------------------------------------

    async def list_members(
        query: Annotated[str, Field(description="Match username or email.")] = "",
        role: OrgRole | None = None,
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """Members of the organization with their role: owner, admin, member, or requester
        (portal only: submits and follows requests, no workspace access)."""
        return await client.get(org, "members/", q=query or None, role=role, page=page)

    async def change_member_role(
        member_id: MemberId, role: OrgRole, org: Org = None
    ) -> dict[str, Any]:
        """Change a member's organization role. Only owners can grant or change the owner
        role. Making someone a requestor removes them from every workspace and revokes their
        API tokens."""
        return await client.patch(org, f"members/{uid(member_id, 'member_id')}/", {"role": role})

    async def remove_member(member_id: MemberId, org: Org = None) -> dict[str, Any]:
        """Remove someone from the organization: their workspaces, groups and roles go, and
        their API tokens for it are revoked."""
        return await client.delete(org, f"members/{uid(member_id, 'member_id')}/")

    async def list_invitations(org: Org = None) -> dict[str, Any]:
        """Pending invitations to the organization that have not expired."""
        return await client.get(org, "invitations/", page_size=100)

    async def invite_member(
        email: str, role: OrgRole = "member", org: Org = None
    ) -> dict[str, Any]:
        """Invite someone by email; Bentra sends the invitation (valid 7 days). Use role
        `requester` for people who only use the request portal."""
        return await client.post(org, "invitations/", {"email": email, "role": role})

    async def revoke_invitation(
        invitation_id: Annotated[str, Field(description="`id` from list_invitations.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Revoke a pending invitation."""
        return await client.delete(org, f"invitations/{uid(invitation_id, 'invitation_id')}/")

    # Workspaces -------------------------------------------------------------------------

    async def create_workspace(
        name: Annotated[str, Field(min_length=1, max_length=255)],
        description: str = "",
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a workspace; you join it as owner. Its slug comes from the name."""
        return await client.post(org, "workspaces/", {"name": name, "description": description})

    async def update_workspace(
        workspace: Workspace,
        name: Annotated[
            str | None, Field(description="New name. Changes the slug and its URLs.")
        ] = None,
        description: str | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a workspace or change its description."""
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if not body:
            raise ToolError("Pass a name or a description.")
        return await client.patch(org, f"workspaces/{workspace}/", body)

    async def delete_workspace(workspace: Workspace, org: Org = None) -> dict[str, Any]:
        """Delete an empty workspace. One that still has workflows, runs, requests, variable
        collections or runner pools is refused; the default workspace can't be deleted."""
        return await client.delete(org, f"workspaces/{workspace}/")

    async def list_workspace_members(
        workspace: Workspace,
        query: str = "",
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """A workspace's direct members and their role, paged (`count`, `next`, `results`);
        `query` matches username or email. People who are in it through a group are not
        listed here: see list_workspace_groups."""
        return await client.get(org, f"workspaces/{workspace}/members/", q=query or None, page=page)

    async def list_workspace_groups(
        workspace: Workspace,
        query: str = "",
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """Groups with access to a workspace, with their role and `member_count`, paged.
        Change or remove one with grant_group_workspace_access /
        revoke_group_workspace_access."""
        return await client.get(org, f"workspaces/{workspace}/groups/", q=query or None, page=page)

    async def add_workspace_member(
        workspace: Workspace,
        users: Annotated[
            list[str] | None, Field(description="Usernames or emails.", max_length=100)
        ] = None,
        groups: Annotated[
            list[str] | None,
            Field(
                description="Group UUIDs or names: their members follow the group.", max_length=100
            ),
        ] = None,
        role: WorkspaceRole = "member",
        org: Org = None,
    ) -> dict[str, Any]:
        """Add people and/or groups to a workspace at one role, all or nothing. Ones already
        there keep their role (`added_users` / `added_groups` count the new ones). Requestors
        can't join workspaces. Org owners and admins can do this for any workspace, workspace
        owners for theirs."""
        if not users and not groups:
            raise ToolError("Pass at least one user or group.")
        return await client.post(
            org,
            f"workspaces/{workspace}/members/",
            {"users": list(users or []), "groups": list(groups or []), "role": role},
        )

    async def change_workspace_member_role(
        workspace: Workspace,
        workspace_member_id: Annotated[str, Field(description="`id` from list_workspace_members.")],
        role: WorkspaceRole,
        org: Org = None,
    ) -> dict[str, Any]:
        """Change someone's role in a workspace."""
        return await client.patch(
            org,
            f"workspaces/{workspace}/members/{uid(workspace_member_id, 'workspace_member_id')}/",
            {"role": role},
        )

    async def remove_workspace_member(
        workspace: Workspace,
        workspace_member_id: Annotated[str, Field(description="`id` from list_workspace_members.")],
        org: Org = None,
    ) -> dict[str, Any]:
        """Remove someone from a workspace (they stay in the organization)."""
        return await client.delete(
            org,
            f"workspaces/{workspace}/members/{uid(workspace_member_id, 'workspace_member_id')}/",
        )

    # Groups -----------------------------------------------------------------------------

    async def list_groups(
        query: str = "", page: Annotated[int, Field(ge=1)] = 1, org: Org = None
    ) -> dict[str, Any]:
        """Groups of organization members, optionally filtered by name. Groups can approve
        requests, hold workflow roles, be given access to workspaces and contain other groups."""
        return await client.get(org, "groups/", q=query or None, page=page)

    async def get_group(group_id: GroupId, org: Org = None) -> dict[str, Any]:
        """A group's owners, nested groups (`member_groups`), workspace access and
        `member_count` (including nested groups). Its members are paged: list_group_members."""
        return await client.get(org, f"groups/{uid(group_id, 'group_id')}/")

    async def list_group_members(
        group_id: GroupId,
        query: str = "",
        page: Annotated[int, Field(ge=1)] = 1,
        org: Org = None,
    ) -> dict[str, Any]:
        """A group's direct members, paged (`count`, `next`, `results`); `query` matches
        username, email or name. Members of a nested group are listed on that group."""
        return await client.get(
            org, f"groups/{uid(group_id, 'group_id')}/members/", q=query or None, page=page
        )

    async def create_group(
        name: Annotated[str, Field(min_length=1, max_length=255)],
        description: str = "",
        org: Org = None,
    ) -> dict[str, Any]:
        """Create a group; you become its owner."""
        return await client.post(org, "groups/", {"name": name, "description": description})

    async def update_group(
        group_id: GroupId,
        name: str | None = None,
        description: str | None = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Rename a group or change its description."""
        body = {
            k: v for k, v in {"name": name, "description": description}.items() if v is not None
        }
        if not body:
            raise ToolError("Pass a name or a description.")
        return await client.patch(org, f"groups/{uid(group_id, 'group_id')}/", body)

    async def delete_group(group_id: GroupId, org: Org = None) -> dict[str, Any]:
        """Delete a group. Approver and workflow-role grants made to it go too."""
        return await client.delete(org, f"groups/{uid(group_id, 'group_id')}/")

    async def add_group_member(
        group_id: GroupId,
        users: Annotated[
            list[str] | None, Field(description="Usernames or emails.", max_length=100)
        ] = None,
        groups: Annotated[
            list[str] | None, Field(description="Group UUIDs or names to nest.", max_length=100)
        ] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Add people and/or other groups to a group, all or nothing. A nested group's members
        (and members of groups nested in it) count as members of this group everywhere. Loops
        and adding to a directory-synced group are refused."""
        if not users and not groups:
            raise ToolError("Pass at least one user or group.")
        return await client.post(
            org,
            f"groups/{uid(group_id, 'group_id')}/members/",
            {"users": list(users or []), "groups": list(groups or [])},
        )

    async def remove_group_member(
        group_id: GroupId,
        user: str | None = None,
        group: Annotated[str | None, Field(description="Nested group UUID or name.")] = None,
        org: Org = None,
    ) -> dict[str, Any]:
        """Take a person (username or email) or a nested group out of a group."""
        if bool(user) == bool(group):
            raise ToolError("Pass either a user or a group.")
        body = {"user": user} if user else {"group": group}
        return await client.post(org, f"groups/{uid(group_id, 'group_id')}/members/remove/", body)

    async def add_group_owner(
        group_id: GroupId,
        users: Annotated[
            list[str], Field(description="Usernames or emails.", min_length=1, max_length=100)
        ],
        org: Org = None,
    ) -> dict[str, Any]:
        """Make people owners of a group: they can manage its members. Groups can't be owners."""
        return await client.post(
            org, f"groups/{uid(group_id, 'group_id')}/owners/", {"users": list(users)}
        )

    async def remove_group_owner(group_id: GroupId, user: User, org: Org = None) -> dict[str, Any]:
        """Remove a group owner. A group keeps at least one owner."""
        return await client.post(
            org, f"groups/{uid(group_id, 'group_id')}/owners/remove/", {"user": user}
        )

    async def grant_group_workspace_access(
        group_id: GroupId, workspace: Workspace, role: WorkspaceRole = "member", org: Org = None
    ) -> dict[str, Any]:
        """Give a group's members access to a workspace with a role (or change the role).
        Needs organization admin rights."""
        return await client.post(
            org,
            f"groups/{uid(group_id, 'group_id')}/workspaces/",
            {"workspaces": [workspace], "role": role},
        )

    async def revoke_group_workspace_access(
        group_id: GroupId, workspace: Workspace, org: Org = None
    ) -> dict[str, Any]:
        """Take a group's access to a workspace away."""
        return await client.post(
            org, f"groups/{uid(group_id, 'group_id')}/workspaces/remove/", {"workspace": workspace}
        )

    return [
        read(get_organization),
        write(update_organization, idempotent=True),
        read(get_plan),
        read(list_account_organizations),
        write(create_account_organization),
        read(get_preferences),
        write(update_preferences, idempotent=True),
        read(get_portal_branding),
        write(update_portal_branding, idempotent=True),
        write(upload_portal_image, idempotent=True),
        destructive(remove_portal_image, idempotent=True),
        *form_icons.build(client),
        read(list_form_categories),
        write(create_form_category),
        write(update_form_category, idempotent=True),
        write(reorder_form_categories, idempotent=True),
        destructive(delete_form_category),
        read(get_sso),
        write(update_sso, idempotent=True),
        write(add_sso_domain),
        write(verify_sso_domain, idempotent=True),
        destructive(remove_sso_domain, idempotent=True),
        write(get_sso_setup_link),
        read(list_members),
        destructive(change_member_role, idempotent=True),
        destructive(remove_member),
        read(list_invitations),
        write(invite_member),
        destructive(revoke_invitation, idempotent=True),
        write(create_workspace),
        write(update_workspace, idempotent=True),
        destructive(delete_workspace),
        read(list_workspace_members),
        read(list_workspace_groups),
        write(add_workspace_member),
        write(change_workspace_member_role, idempotent=True),
        destructive(remove_workspace_member, idempotent=True),
        read(list_groups),
        read(get_group),
        read(list_group_members),
        write(create_group),
        write(update_group, idempotent=True),
        destructive(delete_group),
        write(add_group_member, idempotent=True),
        destructive(remove_group_member, idempotent=True),
        write(add_group_owner, idempotent=True),
        destructive(remove_group_owner, idempotent=True),
        write(grant_group_workspace_access, idempotent=True),
        destructive(revoke_group_workspace_access, idempotent=True),
    ]
