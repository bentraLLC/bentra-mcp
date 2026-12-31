"""Each tool calls the right Bentra endpoint with the right body."""

import base64

import pytest
from mcp.server.mcpserver.exceptions import ToolError

pytestmark = pytest.mark.anyio

WF = "11111111-1111-1111-1111-111111111111"
COL = "22222222-2222-2222-2222-222222222222"
VAR = "33333333-3333-3333-3333-333333333333"
REQ = "44444444-4444-4444-4444-444444444444"
COMMENT = "45454545-4545-4545-4545-454545454545"
RUN = "55555555-5555-5555-5555-555555555555"
CON = "66666666-6666-6666-6666-666666666666"
ITEM = "77777777-7777-7777-7777-777777777777"
POOL = "88888888-8888-8888-8888-888888888888"
GRP = "99999999-9999-9999-9999-999999999999"
MOD = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
API = "/orgs/acme/api/v1/"

CASES = [
    # tool, arguments, method, path, query, json body
    ("list_workflows", {}, "GET", "workflows/", {"page": "1", "page_size": "25"}, None),
    (
        "list_workflows",
        {"identity": "denied"},
        "GET",
        "workflows/",
        {"page": "1", "page_size": "25", "identity": "denied"},
        None,
    ),
    ("get_workflow", {"workflow_id": WF}, "GET", f"workflows/{WF}/", {}, None),
    (
        "get_workflow_identity",
        {"workflow_id": WF},
        "GET",
        f"workflows/{WF}/identity/",
        {},
        None,
    ),
    (
        "create_workflow",
        {
            "workspace": "default",
            "name": "Bucket",
            "workflow_type": "request",
            "tags": [{"key": "team", "value": "infra"}],
        },
        "POST",
        "workflows/",
        {},
        {
            "workspace": "default",
            "name": "Bucket",
            "workflow_type": "request",
            "description": "",
            "tags": [{"key": "team", "value": "infra"}],
        },
    ),
    (
        "update_workflow_settings",
        {
            "workflow_id": WF,
            "require_approvers": False,
            "required_approvals": 2,
            "allow_self_approval": True,
        },
        "PATCH",
        f"workflows/{WF}/settings/",
        {},
        {"require_approvers": False, "required_approvals": 2, "allow_self_approval": True},
    ),
    (
        "update_workflow_settings",
        {"workflow_id": WF, "schedule": {"enabled": True, "cron": "0 3 * * *"}},
        "PATCH",
        f"workflows/{WF}/settings/",
        {},
        {"schedule": {"enabled": True, "cron": "0 3 * * *", "timezone": "UTC"}},
    ),
    (
        "set_workflow_status",
        {"workflow_id": WF, "status": "paused"},
        "POST",
        f"workflows/{WF}/status/",
        {},
        {"status": "paused"},
    ),
    ("delete_workflow", {"workflow_id": WF}, "DELETE", f"workflows/{WF}/", {}, None),
    ("get_form", {"workflow_id": WF}, "GET", f"workflows/{WF}/form/", {}, None),
    (
        "update_form",
        {"workflow_id": WF, "yaml": "name: x", "branch_name": "bentra/form"},
        "PUT",
        f"workflows/{WF}/form/",
        {},
        {"yaml": "name: x", "acknowledge_invalid": False, "branch_name": "bentra/form"},
    ),
    ("get_workflow_file", {"workflow_id": WF}, "GET", f"workflows/{WF}/workflow-file/", {}, None),
    (
        "update_workflow_file",
        {"workflow_id": WF, "yaml": "steps: []", "commit_message": "Edit steps"},
        "PUT",
        f"workflows/{WF}/workflow-file/",
        {},
        {"yaml": "steps: []", "acknowledge_invalid": False, "commit_message": "Edit steps"},
    ),
    ("list_files", {"workflow_id": WF}, "GET", f"workflows/{WF}/files/", {}, None),
    (
        "read_file",
        {"workflow_id": WF, "path": "main.py"},
        "GET",
        f"workflows/{WF}/files/content/",
        {"path": "main.py"},
        None,
    ),
    (
        "create_file",
        {"workflow_id": WF, "path": "main.py", "content": "x"},
        "POST",
        f"workflows/{WF}/files/",
        {},
        {"path": "main.py", "content": "x"},
    ),
    (
        "update_file",
        {"workflow_id": WF, "path": "main.py", "content": "y"},
        "PUT",
        f"workflows/{WF}/files/content/",
        {},
        {"path": "main.py", "content": "y"},
    ),
    (
        "delete_file",
        {"workflow_id": WF, "path": "main.py"},
        "DELETE",
        f"workflows/{WF}/files/content/",
        {"path": "main.py"},
        None,
    ),
    (
        "publish_version",
        {"workflow_id": WF, "label": "v2"},
        "POST",
        f"workflows/{WF}/versions/",
        {},
        {"label": "v2"},
    ),
    (
        "validate_workflow",
        {"workflow_id": WF, "content": "steps: []"},
        "POST",
        f"workflows/{WF}/files/validate/",
        {},
        {"content": "steps: []"},
    ),
    ("validate_workflow", {"workflow_id": WF}, "POST", f"workflows/{WF}/files/validate/", {}, {}),
    (
        "activate_version",
        {"workflow_id": WF, "version_id": ITEM},
        "POST",
        f"workflows/{WF}/versions/{ITEM}/activate/",
        {},
        {},
    ),
    ("get_sync_status", {"workflow_id": WF}, "GET", f"workflows/{WF}/sync/", {}, None),
    ("sync_workflow", {"workflow_id": WF}, "POST", f"workflows/{WF}/sync/", {}, {}),
    (
        "list_variable_collections",
        {"workspace": "default"},
        "GET",
        "variable-collections/",
        {"workspace": "default", "page": "1"},
        None,
    ),
    (
        "create_variable_collection",
        {"workspaces": ["platform"], "name": "AWS"},
        "POST",
        "variable-collections/",
        {},
        {
            "name": "AWS",
            "description": "",
            "visibility": "selected_workspaces",
            "workspaces": ["platform"],
        },
    ),
    (
        "add_collection_variable",
        {"collection_id": COL, "key": "REGION", "value": "eu-west-1"},
        "POST",
        f"variable-collections/{COL}/variables/",
        {},
        {"key": "REGION", "value": "eu-west-1", "is_secret": False, "treat_as_json": False},
    ),
    (
        "update_collection_variable",
        {"collection_id": COL, "variable_id": VAR, "key": "ZONE"},
        "PATCH",
        f"variable-collections/{COL}/variables/{VAR}/",
        {},
        {"key": "ZONE"},
    ),
    (
        "delete_workflow_variable",
        {"workflow_id": WF, "variable_id": VAR},
        "DELETE",
        f"workflows/{WF}/variables/{VAR}/",
        {},
        None,
    ),
    (
        "attach_collection",
        {"workflow_id": WF, "collection_id": COL},
        "POST",
        f"workflows/{WF}/variable-collections/",
        {},
        {"collection_id": COL},
    ),
    (
        "detach_collection",
        {"workflow_id": WF, "collection_id": COL},
        "DELETE",
        f"workflows/{WF}/variable-collections/{COL}/",
        {},
        None,
    ),
    (
        "submit_request",
        {"workflow_id": WF, "form_data": {"bucket": "logs"}},
        "POST",
        f"workflows/{WF}/submit/",
        {},
        {"form_data": {"bucket": "logs"}, "skip_approval": False},
    ),
    (
        "list_requests",
        {"status": "pending", "workflow_id": WF},
        "GET",
        "requests/",
        {"status": "pending", "workflow": WF, "page": "1"},
        None,
    ),
    (
        "list_requests",
        {"awaiting_me": True},
        "GET",
        "requests/",
        {"awaiting": "me", "page": "1"},
        None,
    ),
    ("get_request_activity", {"request_id": REQ}, "GET", f"requests/{REQ}/activity/", {}, None),
    ("list_request_comments", {"request_id": REQ}, "GET", f"requests/{REQ}/comments/", {}, None),
    (
        "list_request_comments",
        {"request_id": REQ, "before": COMMENT},
        "GET",
        f"requests/{REQ}/comments/",
        {"before": COMMENT},
        None,
    ),
    (
        "add_request_comment",
        {"request_id": REQ, "content": "On it", "parent": COMMENT},
        "POST",
        f"requests/{REQ}/comments/",
        {},
        {"content": "On it", "parent": COMMENT},
    ),
    (
        "edit_request_comment",
        {"request_id": REQ, "comment_id": COMMENT, "content": "Fixed"},
        "PATCH",
        f"requests/{REQ}/comments/{COMMENT}/",
        {},
        {"content": "Fixed"},
    ),
    (
        "delete_request_comment",
        {"request_id": REQ, "comment_id": COMMENT},
        "DELETE",
        f"requests/{REQ}/comments/{COMMENT}/",
        {},
        None,
    ),
    (
        "react_to_request_comment",
        {"request_id": REQ, "comment_id": COMMENT, "emoji": "🚀"},
        "PUT",
        f"requests/{REQ}/comments/{COMMENT}/reactions/",
        {},
        {"emoji": "🚀"},
    ),
    (
        "react_to_request_comment",
        {"request_id": REQ, "comment_id": COMMENT, "emoji": "🚀", "remove": True},
        "DELETE",
        f"requests/{REQ}/comments/{COMMENT}/reactions/",
        {},
        {"emoji": "🚀"},
    ),
    (
        "add_request_comment",
        {"request_id": REQ, "content": "Need it by Friday"},
        "POST",
        f"requests/{REQ}/comments/",
        {},
        {"content": "Need it by Friday"},
    ),
    (
        "update_request",
        {"request_id": REQ, "form_data": {"bucket": "logs-eu"}},
        "PATCH",
        f"requests/{REQ}/",
        {},
        {"form_data": {"bucket": "logs-eu"}},
    ),
    (
        "approve_request",
        {"request_id": REQ, "revision": 2},
        "POST",
        f"requests/{REQ}/approve/",
        {},
        {"notes": "", "revision": 2},
    ),
    ("start_request", {"request_id": REQ}, "POST", f"requests/{REQ}/start/", {}, None),
    (
        "reject_request",
        {"request_id": REQ, "notes": "wrong region"},
        "POST",
        f"requests/{REQ}/reject/",
        {},
        {"notes": "wrong region"},
    ),
    (
        "reject_request",
        {"request_id": REQ, "notes": "wrong region", "revision": 0},
        "POST",
        f"requests/{REQ}/reject/",
        {},
        {"notes": "wrong region", "revision": 0},
    ),
    (
        "request_changes",
        {"request_id": REQ, "notes": "use eu"},
        "POST",
        f"requests/{REQ}/request-changes/",
        {},
        {"notes": "use eu"},
    ),
    (
        "request_changes",
        {"request_id": REQ, "notes": "use eu", "revision": 3},
        "POST",
        f"requests/{REQ}/request-changes/",
        {},
        {"notes": "use eu", "revision": 3},
    ),
    (
        "trigger_run",
        {"workflow_id": WF},
        "POST",
        f"workflows/{WF}/runs/trigger/",
        {},
        {"runtime_variables": {}},
    ),
    ("list_runs", {"workflow_id": WF}, "GET", f"workflows/{WF}/runs/", {"page": "1"}, None),
    ("list_runs", {}, "GET", "runs/", {"page": "1"}, None),
    (
        "get_run_logs",
        {"run_id": RUN, "step": 0, "after": 499},
        "GET",
        f"runs/{RUN}/logs/",
        {"step": "0", "after": "499"},
        None,
    ),
    ("cancel_run", {"run_id": RUN}, "POST", f"runs/{RUN}/cancel/", {}, {}),
    (
        "list_runs",
        {"status": "needs_approval"},
        "GET",
        "runs/",
        {"page": "1", "status": "needs_approval"},
        None,
    ),
    (
        "approve_run",
        {"run_id": RUN},
        "POST",
        f"runs/{RUN}/approve/",
        {},
        {"note": "", "allow_destroy": False},
    ),
    (
        "reject_run",
        {"run_id": RUN, "note": "wrong env"},
        "POST",
        f"runs/{RUN}/reject/",
        {},
        {"note": "wrong env"},
    ),
    ("list_workspaces", {}, "GET", "workspaces/", {"page_size": "100"}, None),
    (
        "list_workspaces",
        {"query": "prod"},
        "GET",
        "workspaces/",
        {"q": "prod", "page_size": "100"},
        None,
    ),
    ("list_connectors", {}, "GET", "connectors/", {"page_size": "100"}, None),
    (
        "list_connectors",
        {"workspace": "platform"},
        "GET",
        "connectors/",
        {"workspace": "platform", "page_size": "100"},
        None,
    ),
    (
        "update_connector",
        {"connector_id": CON, "name": "GH", "workspaces": ["data"]},
        "PATCH",
        f"connectors/{CON}/",
        {},
        {"name": "GH", "workspaces": ["data"]},
    ),
    (
        "add_connector_maintainer",
        {"connector_id": CON, "user": "ana@example.com"},
        "POST",
        f"connectors/{CON}/maintainers/",
        {},
        {"users": ["ana@example.com"]},
    ),
    (
        "remove_connector_maintainer",
        {"connector_id": CON, "maintainer_id": ITEM},
        "DELETE",
        f"connectors/{CON}/maintainers/{ITEM}/",
        {},
        None,
    ),
    ("test_connector", {"connector_id": CON}, "POST", f"connectors/{CON}/test/", {}, None),
    (
        "list_repositories",
        {"connector_id": CON, "query": "infra"},
        "GET",
        f"connectors/{CON}/repositories/",
        {"q": "infra", "page": "1", "per_page": "20"},
        None,
    ),
    (
        "list_repository_refs",
        {"connector_id": CON, "repository": "acme/infra"},
        "GET",
        f"connectors/{CON}/refs/",
        {"repo": "acme/infra"},
        None,
    ),
    ("list_runner_pools", {}, "GET", "runner-pools/", {"page_size": "100"}, None),
    (
        "create_workflow",
        {
            "workspace": "default",
            "name": "Bucket",
            "workflow_type": "job",
            "repository": "acme/infra",
            "connector_id": CON,
            "tag": "v1.2.0",
            "working_directory": "inventory",
        },
        "POST",
        "workflows/",
        {},
        {
            "workspace": "default",
            "name": "Bucket",
            "workflow_type": "job",
            "description": "",
            "tags": [],
            "source": {
                "type": "vcs",
                "connector_id": CON,
                "repository": "acme/infra",
                "tag": "v1.2.0",
                "working_directory": "inventory",
            },
        },
    ),
    (
        "update_workflow",
        {"workflow_id": WF, "name": "Bucket v2", "runner_pool_id": POOL, "branch": "release"},
        "PATCH",
        f"workflows/{WF}/",
        {},
        {"name": "Bucket v2", "runner_pool_id": POOL, "source": {"branch": "release"}},
    ),
    (
        "update_workflow",
        {"workflow_id": WF, "tag_pattern": "v*", "working_directory": "infra"},
        "PATCH",
        f"workflows/{WF}/",
        {},
        {"source": {"tag_pattern": "v*", "working_directory": "infra"}},
    ),
    (
        "update_workflow",
        {"workflow_id": WF, "use_default_runner_pool": True, "tags": []},
        "PATCH",
        f"workflows/{WF}/",
        {},
        {"tags": [], "runner_pool_id": None},
    ),
    (
        "update_workflow_settings",
        {"workflow_id": WF, "portal_enabled": True},
        "PATCH",
        f"workflows/{WF}/settings/",
        {},
        {"portal_enabled": True},
    ),
    (
        "update_workflow_settings",
        {"workflow_id": WF, "icon": "database"},
        "PATCH",
        f"workflows/{WF}/settings/",
        {},
        {"icon": "database"},
    ),
    (
        "update_workflow_settings",
        {
            "workflow_id": WF,
            "form_theme": "emerald",
            "form_background": "gradient",
            "form_surface": "tinted",
            "form_decoration": "subtle",
        },
        "PATCH",
        f"workflows/{WF}/settings/",
        {},
        {
            "form_theme": "emerald",
            "form_background": "gradient",
            "form_surface": "tinted",
            "form_decoration": "subtle",
        },
    ),
    ("list_approvers", {"workflow_id": WF}, "GET", f"workflows/{WF}/approvers/", {}, None),
    (
        "add_approver",
        {"workflow_id": WF, "user": "alice@acme.com"},
        "POST",
        f"workflows/{WF}/approvers/",
        {},
        {"user": "alice@acme.com"},
    ),
    (
        "add_approver",
        {"workflow_id": WF, "group": "Platform"},
        "POST",
        f"workflows/{WF}/approvers/",
        {},
        {"group": "Platform"},
    ),
    (
        "remove_approver",
        {"workflow_id": WF, "approver_id": ITEM},
        "DELETE",
        f"workflows/{WF}/approvers/{ITEM}/",
        {},
        None,
    ),
    (
        "list_workflow_permissions",
        {"workflow_id": WF},
        "GET",
        f"workflows/{WF}/permissions/",
        {},
        None,
    ),
    (
        "grant_workflow_role",
        {"workflow_id": WF, "group": "Platform", "role": "editor"},
        "POST",
        f"workflows/{WF}/permissions/",
        {},
        {"group": "Platform", "role": "editor"},
    ),
    (
        "change_workflow_role",
        {"workflow_id": WF, "permission_id": ITEM, "role": "admin"},
        "PATCH",
        f"workflows/{WF}/permissions/{ITEM}/",
        {},
        {"role": "admin"},
    ),
    (
        "revoke_workflow_role",
        {"workflow_id": WF, "permission_id": ITEM},
        "DELETE",
        f"workflows/{WF}/permissions/{ITEM}/",
        {},
        None,
    ),
    (
        "get_form_visibility",
        {"workflow_id": WF},
        "GET",
        f"workflows/{WF}/form-visibility/",
        {},
        None,
    ),
    (
        "share_form_with_workspace",
        {"workflow_id": WF, "workspace": "data"},
        "POST",
        f"workflows/{WF}/form-visibility/",
        {},
        {"workspace": "data"},
    ),
    (
        "unshare_form_with_workspace",
        {"workflow_id": WF, "entry_id": ITEM},
        "DELETE",
        f"workflows/{WF}/form-visibility/{ITEM}/",
        {},
        None,
    ),
    ("list_job_datasets", {"workflow_id": WF}, "GET", f"workflows/{WF}/datasets/", {}, None),
    (
        "promote_dataset_version",
        {"workflow_id": WF, "dataset": "accounts", "version_id": ITEM},
        "POST",
        f"workflows/{WF}/datasets/accounts/promote/",
        {},
        {"version": ITEM},
    ),
    (
        "freeze_dataset",
        {"workflow_id": WF, "dataset": "accounts", "frozen": True},
        "POST",
        f"workflows/{WF}/datasets/accounts/freeze/",
        {},
        {"frozen": True},
    ),
    (
        "update_data_sharing",
        {"workflow_id": WF, "visibility": "selected_workspaces", "workspace_ids": [ITEM]},
        "PUT",
        f"workflows/{WF}/data-sharing/",
        {},
        {"visibility": "selected_workspaces", "workspace_ids": [ITEM], "dry_run": False},
    ),
    (
        "grant_data_access",
        {"workflow_id": WF, "consumer_workflow_id": ITEM},
        "POST",
        f"workflows/{WF}/data-grants/",
        {},
        {"consumer_id": ITEM},
    ),
    (
        "revoke_data_access",
        {"workflow_id": WF, "grant_id": ITEM},
        "DELETE",
        f"workflows/{WF}/data-grants/{ITEM}/",
        {},
        None,
    ),
    ("get_data_access", {"workflow_id": WF}, "GET", f"workflows/{WF}/data-access/", {}, None),
    ("get_organization", {}, "GET", "organization/", {}, None),
    ("get_plan", {}, "GET", "plan/", {}, None),
    ("list_account_organizations", {}, "GET", "account/organizations/", {}, None),
    (
        "create_account_organization",
        {"name": "Acme EU"},
        "POST",
        "account/organizations/",
        {},
        {"name": "Acme EU"},
    ),
    (
        "update_organization",
        {"description": "Platform"},
        "PATCH",
        "organization/",
        {},
        {"description": "Platform"},
    ),
    ("get_preferences", {}, "GET", "me/preferences/", {}, None),
    (
        "update_preferences",
        {"theme": "dark"},
        "PATCH",
        "me/preferences/",
        {},
        {"theme": "dark"},
    ),
    ("get_portal_branding", {}, "GET", "branding/", {}, None),
    (
        "update_portal_branding",
        {"portal_name": "Acme Help", "accent_color": "#1f6feb"},
        "PATCH",
        "branding/",
        {},
        {"portal_name": "Acme Help", "accent_color": "#1f6feb"},
    ),
    ("remove_portal_image", {"kind": "icon"}, "DELETE", "branding/icon/", {}, None),
    (
        "update_portal_branding",
        {"brand_color": "#0f172a", "portal_font": "serif", "prefer_logo": False},
        "PATCH",
        "branding/",
        {},
        {"brand_color": "#0f172a", "portal_font": "serif", "prefer_logo": False},
    ),
    (
        "list_members",
        {"query": "bob", "role": "admin"},
        "GET",
        "members/",
        {"q": "bob", "role": "admin", "page": "1"},
        None,
    ),
    (
        "change_member_role",
        {"member_id": ITEM, "role": "requester"},
        "PATCH",
        f"members/{ITEM}/",
        {},
        {"role": "requester"},
    ),
    ("remove_member", {"member_id": ITEM}, "DELETE", f"members/{ITEM}/", {}, None),
    ("list_invitations", {}, "GET", "invitations/", {"page_size": "100"}, None),
    (
        "invite_member",
        {"email": "new@acme.com"},
        "POST",
        "invitations/",
        {},
        {"email": "new@acme.com", "role": "member"},
    ),
    ("revoke_invitation", {"invitation_id": ITEM}, "DELETE", f"invitations/{ITEM}/", {}, None),
    (
        "create_workspace",
        {"name": "Data"},
        "POST",
        "workspaces/",
        {},
        {"name": "Data", "description": ""},
    ),
    (
        "update_workspace",
        {"workspace": "data", "name": "Data Eng"},
        "PATCH",
        "workspaces/data/",
        {},
        {"name": "Data Eng"},
    ),
    ("delete_workspace", {"workspace": "data"}, "DELETE", "workspaces/data/", {}, None),
    (
        "add_workspace_member",
        {"workspace": "data", "users": ["bob"], "groups": ["Platform"], "role": "admin"},
        "POST",
        "workspaces/data/members/",
        {},
        {"users": ["bob"], "groups": ["Platform"], "role": "admin"},
    ),
    (
        "list_workspace_members",
        {"workspace": "data", "query": "bob", "page": 2},
        "GET",
        "workspaces/data/members/",
        {"q": "bob", "page": "2"},
        None,
    ),
    (
        "list_workspace_groups",
        {"workspace": "data"},
        "GET",
        "workspaces/data/groups/",
        {"page": "1"},
        None,
    ),
    (
        "remove_workspace_member",
        {"workspace": "data", "workspace_member_id": ITEM},
        "DELETE",
        f"workspaces/data/members/{ITEM}/",
        {},
        None,
    ),
    (
        "change_workspace_group_role",
        {"workspace": "data", "workspace_group_id": ITEM, "role": "admin"},
        "PATCH",
        f"workspaces/data/groups/{ITEM}/",
        {},
        {"role": "admin"},
    ),
    (
        "remove_workspace_group",
        {"workspace": "data", "workspace_group_id": ITEM},
        "DELETE",
        f"workspaces/data/groups/{ITEM}/",
        {},
        None,
    ),
    ("list_groups", {}, "GET", "groups/", {"page": "1"}, None),
    (
        "list_group_members",
        {"group_id": ITEM, "query": "bob"},
        "GET",
        f"groups/{ITEM}/members/",
        {"q": "bob", "page": "1"},
        None,
    ),
    (
        "create_group",
        {"name": "Platform"},
        "POST",
        "groups/",
        {},
        {"name": "Platform", "description": ""},
    ),
    (
        "add_group_member",
        {"group_id": GRP, "users": ["bob"], "groups": ["SRE"]},
        "POST",
        f"groups/{GRP}/members/",
        {},
        {"users": ["bob"], "groups": ["SRE"]},
    ),
    (
        "remove_group_member",
        {"group_id": GRP, "group": "SRE"},
        "POST",
        f"groups/{GRP}/members/remove/",
        {},
        {"group": "SRE"},
    ),
    (
        "add_group_owner",
        {"group_id": GRP, "users": ["bob"]},
        "POST",
        f"groups/{GRP}/owners/",
        {},
        {"users": ["bob"]},
    ),
    (
        "remove_group_owner",
        {"group_id": GRP, "user": "bob"},
        "POST",
        f"groups/{GRP}/owners/remove/",
        {},
        {"user": "bob"},
    ),
    (
        "grant_group_workspace_access",
        {"group_id": GRP, "workspace": "data"},
        "POST",
        f"groups/{GRP}/workspaces/",
        {},
        {"workspaces": ["data"], "role": "member"},
    ),
    (
        "update_variable_collection",
        {"collection_id": COL, "name": "AWS prod"},
        "PATCH",
        f"variable-collections/{COL}/",
        {},
        {"name": "AWS prod"},
    ),
    (
        "set_collection_sharing",
        {"collection_id": COL, "visibility": "selected_workspaces", "workspaces": ["data"]},
        "PATCH",
        f"variable-collections/{COL}/sharing/",
        {},
        {"visibility": "selected_workspaces", "workspaces": ["data"]},
    ),
    (
        "add_collection_maintainer",
        {"collection_id": COL, "group": GRP},
        "POST",
        f"variable-collections/{COL}/maintainers/",
        {},
        {"groups": [GRP]},
    ),
    (
        "remove_collection_maintainer",
        {"collection_id": COL, "maintainer_id": ITEM},
        "DELETE",
        f"variable-collections/{COL}/maintainers/{ITEM}/",
        {},
        None,
    ),
    (
        "delete_variable_collection",
        {"collection_id": COL},
        "DELETE",
        f"variable-collections/{COL}/",
        {},
        None,
    ),
    (
        "list_modules",
        {"query": "terra", "category": "cloud"},
        "GET",
        "modules/",
        {"q": "terra", "category": "cloud", "status": "active", "page": "1"},
        None,
    ),
    ("get_module", {"module_id": MOD}, "GET", f"modules/{MOD}/", {}, None),
    (
        "list_module_versions",
        {"module_id": MOD},
        "GET",
        f"modules/{MOD}/versions/",
        {"page_size": "100"},
        None,
    ),
    (
        "get_module_version",
        {"module_id": MOD, "version": "1.2.0"},
        "GET",
        f"modules/{MOD}/versions/1.2.0/",
        {},
        None,
    ),
    (
        "get_module_action",
        {"module_id": MOD, "version": "1.2.0", "action": "start_run"},
        "GET",
        f"modules/{MOD}/versions/1.2.0/actions/start_run/",
        {},
        None,
    ),
    (
        "inspect_module_source",
        {
            "connector_id": CON,
            "repository": "acme/platform",
            "ref": "v1",
            "ref_type": "tag",
            "working_directory": "bentra/modules/terraform-cloud",
        },
        "POST",
        "modules/inspect/",
        {},
        {
            "connector_id": CON,
            "repository": "acme/platform",
            "ref": "v1",
            "ref_type": "tag",
            "working_directory": "bentra/modules/terraform-cloud",
        },
    ),
    (
        "register_module",
        {
            "connector_id": CON,
            "repository": "acme/platform",
            "ref": "main",
            "working_directory": "terraform-cloud",
        },
        "POST",
        "modules/",
        {},
        {
            "connector_id": CON,
            "repository": "acme/platform",
            "ref": "main",
            "ref_type": "branch",
            "working_directory": "terraform-cloud",
        },
    ),
    (
        "update_module",
        {"module_id": MOD, "status": "archived"},
        "PATCH",
        f"modules/{MOD}/",
        {},
        {"status": "archived"},
    ),
    (
        "update_module_source",
        {"module_id": MOD, "ref": "release", "working_directory": ""},
        "PATCH",
        f"modules/{MOD}/source/",
        {},
        {"ref": "release", "working_directory": ""},
    ),
    ("refresh_module", {"module_id": MOD}, "POST", f"modules/{MOD}/refresh/", {}, {}),
    ("delete_module", {"module_id": MOD}, "DELETE", f"modules/{MOD}/", {}, None),
    (
        "validate_module",
        {"module_id": MOD},
        "POST",
        f"modules/{MOD}/publications/",
        {},
        {"dry_run": True},
    ),
    (
        "set_active_module_version",
        {"module_id": MOD, "version": "1.2.0"},
        "POST",
        f"modules/{MOD}/versions/1.2.0/activate/",
        {},
        None,
    ),
    (
        "set_active_module_version",
        {"module_id": MOD},
        "POST",
        f"modules/{MOD}/follow-newest/",
        {},
        None,
    ),
    (
        "get_module_publication",
        {"module_id": MOD, "publication_id": ITEM},
        "GET",
        f"modules/{MOD}/publications/{ITEM}/",
        {},
        None,
    ),
    (
        "list_module_publications",
        {"module_id": MOD},
        "GET",
        f"modules/{MOD}/publications/",
        {"page_size": "100"},
        None,
    ),
    (
        "set_module_version_status",
        {"module_id": MOD, "version": "1.2.0", "change": "revoke", "message": "Leaked key"},
        "POST",
        f"modules/{MOD}/versions/1.2.0/revoke/",
        {},
        {"message": "Leaked key"},
    ),
]


@pytest.mark.parametrize(("tool", "arguments", "method", "path", "query", "body"), CASES)
async def test_tool_calls_endpoint(server, bentra, tool, arguments, method, path, query, body):
    bentra.body = {"success": True, "echo": tool}
    result = await server.call_tool(tool, arguments)
    assert not result.is_error, result
    request = bentra.last
    assert request.method == method
    assert request.url.path == API + path
    assert dict(request.url.params) == query
    if body is not None:
        assert bentra.last_json() == body


async def test_get_plan_leaves_out_billing(server, bentra):
    bentra.body = {"plan": {"key": "team"}, "subscription": {"status": "active", "prices": []}}
    result = await server.call_tool("get_plan", {})
    assert '"team"' in result.content[0].text
    assert "subscription" not in result.content[0].text


async def test_rejects_non_uuid_ids_before_calling_bentra(server, bentra):
    with pytest.raises(ToolError, match="workflow_id must be a UUID"):
        await server.call_tool("get_workflow", {"workflow_id": "../../settings"})
    assert bentra.calls == []


async def test_reject_requires_notes(server, bentra):
    with pytest.raises(ToolError):
        await server.call_tool("reject_request", {"request_id": REQ, "notes": ""})
    assert bentra.calls == []


async def test_bentra_errors_surface_as_tool_errors(server, bentra):
    bentra.status, bentra.body = 403, {"error": "Permission denied."}
    with pytest.raises(ToolError, match="Permission denied"):
        await server.call_tool("delete_file", {"workflow_id": WF, "path": "main.py"})


async def test_repo_workflow_needs_a_connector(server, bentra):
    with pytest.raises(ToolError, match="connector_id"):
        await server.call_tool(
            "create_workflow",
            {"workspace": "d", "name": "x", "workflow_type": "job", "repository": "a/b"},
        )
    assert bentra.calls == []


async def test_approver_takes_exactly_one_of_user_or_group(server, bentra):
    for args in ({}, {"user": "a", "group": "b"}):
        with pytest.raises(ToolError, match="exactly one"):
            await server.call_tool("add_approver", {"workflow_id": WF, **args})
    assert bentra.calls == []


async def test_maintainer_takes_a_user_or_a_group(server, bentra):
    for arguments in ({}, {"user": "ana@example.com", "group": GRP}):
        with pytest.raises(ToolError, match="either user"):
            await server.call_tool("add_connector_maintainer", {"connector_id": CON, **arguments})


async def test_update_workflow_needs_a_change(server, bentra):
    with pytest.raises(ToolError, match="at least one"):
        await server.call_tool("update_workflow", {"workflow_id": WF})
    assert bentra.calls == []


async def test_portal_image_upload_is_multipart(server, bentra):
    png = b"\x89PNG\r\n\x1a\nrest"
    await server.call_tool(
        "upload_portal_image",
        {"kind": "icon", "image_base64": base64.b64encode(png).decode(), "image_format": "png"},
    )
    request = bentra.last
    assert request.method == "PUT"
    assert request.url.path == API + "branding/icon/"
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert png in request.content


async def test_portal_image_upload_validates_before_calling_bentra(server, bentra):
    for kind, limit in (("icon", 256 * 1024), ("logo", 512 * 1024)):
        too_big = base64.b64encode(b"x" * (limit + 1)).decode()
        for image in ("not base64!", too_big):
            with pytest.raises(ToolError):
                await server.call_tool(
                    "upload_portal_image",
                    {"kind": kind, "image_base64": image, "image_format": "png"},
                )
    assert bentra.calls == []


async def test_module_tools_validate_before_calling_bentra(server, bentra):
    with pytest.raises(ToolError, match="module_id must be a UUID"):
        await server.call_tool("get_module", {"module_id": "../settings"})
    with pytest.raises(ToolError):
        await server.call_tool(
            "set_active_module_version", {"module_id": MOD, "version": "1.2.0/../x"}
        )
    with pytest.raises(ToolError):
        await server.call_tool("update_module", {"module_id": MOD})
    with pytest.raises(ToolError):
        await server.call_tool(
            "inspect_module_source",
            {"connector_id": CON, "repository": "acme/platform", "ref": "main"},
        )
    assert bentra.calls == []


async def test_approving_needs_the_revision_that_was_read(server, bentra):
    with pytest.raises(ToolError, match="revision"):
        await server.call_tool("approve_request", {"request_id": REQ})
    assert bentra.calls == []
