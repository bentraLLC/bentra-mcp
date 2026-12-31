"""Arguments for any registered tool, generated from its input schema, for the tool contract
suite (test_tool_contract.py). A new tool gets valid arguments without editing this file unless
its handler has a rule the schema can't express ("pass at least one of ..."): then it needs an
entry in OVERRIDES, and the suite says so."""

from typing import Any

from jsonschema import Draft202012Validator

UUID = "11111111-1111-4111-8111-111111111111"
PNG_BASE64 = "iVBORw0KGgo="

# Every `pattern` a tool argument uses, with a value that matches it. An unknown pattern fails
# the suite (add it here) instead of producing an argument the schema would reject.
PATTERN_EXAMPLES = {
    r"^[a-z][a-z0-9_-]*$": "nightly",
    r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$": "default",
    r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$": "1.0.0",
    r"^[a-z][a-z0-9_]*$": "apply",
    r"^[A-Za-z_][A-Za-z0-9_]*$": "BUCKET_NAME",
}

# Tools whose handler requires a combination the schema leaves optional, or an ID format the
# schema doesn't state. Merged over the generated required arguments.
OVERRIDES: dict[str, dict[str, Any]] = {
    "update_connector": {"name": "Renamed"},
    "add_connector_maintainer": {"user": "maintainer@bentra.test"},
    "update_workflow": {"name": "Renamed"},
    "add_approver": {"user": "approver@bentra.test"},
    "grant_workflow_role": {"user": "editor@bentra.test"},
    "update_variable_collection": {"name": "Renamed"},
    "set_collection_sharing": {"visibility": "all_workspaces"},
    "add_collection_maintainer": {"user": "maintainer@bentra.test"},
    "update_portal_branding": {"portal_name": "Portal"},
    "upload_portal_image": {"image_base64": PNG_BASE64},
    "upload_form_icon": {"image_base64": PNG_BASE64},
    "update_form_category": {"name": "Renamed"},
    "reorder_form_categories": {"category_ids": [UUID]},
    "update_workspace": {"name": "Renamed"},
    "add_workspace_member": {"users": ["member@bentra.test"]},
    "update_group": {"name": "Renamed"},
    "add_group_member": {"users": ["member@bentra.test"]},
    "remove_group_member": {"user": "member@bentra.test"},
    "update_module_source": {"ref": "main"},
    "update_project": {"name": "renamed"},
    "create_stack": {
        "connector_id": UUID,
        "repository": "https://git.example.test/acme/infra",
        "ref": "main",
    },
    "update_stack": {"name": "Renamed"},
    "grant_workflow_trigger": {"source_workflow_ids": [UUID]},
    "update_workflow_trigger_settings": {"accepts_workflow_triggers": True},
    "update_stack_variable": {"hcl": True},
    "update_state_backend": {"name": "Renamed"},
    "set_stack_permission": {"user_id": "42"},
    "update_identity_provider": {"name": "Renamed"},
    "get_trust_subjects": {"scope": "stack", "id": UUID},
}


class UnknownPattern(LookupError):
    pass


def _resolve(schema: dict, root: dict) -> dict:
    while "$ref" in schema:
        schema = root["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
    return schema


def example(name: str, schema: dict, root: dict) -> Any:
    """One valid value for `schema` (an argument called `name`)."""
    schema = _resolve(schema, root)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [o for o in schema[key] if _resolve(o, root).get("type") != "null"]
            return example(name, options[0], root)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "string":
        if "pattern" in schema:
            if schema["pattern"] not in PATTERN_EXAMPLES:
                raise UnknownPattern(f"{name}: add {schema['pattern']!r} to PATTERN_EXAMPLES")
            return PATTERN_EXAMPLES[schema["pattern"]]
        if schema.get("format") == "uuid" or name.endswith("_id") or name == "group":
            return UUID
        if schema.get("format") == "email" or "email" in name or name == "user":
            return "person@bentra.test"
        if schema.get("format") == "date-time":
            return "2026-01-01T00:00:00Z"
        return "value"
    if kind == "integer":
        return max(1, schema.get("minimum", 1))
    if kind == "number":
        return 1
    if kind == "boolean":
        return True
    if kind == "array":
        return [example(name, schema.get("items", {"type": "string"}), root)]
    if kind == "object":
        required = schema.get("required", [])
        return {
            k: example(k, v, root) for k, v in schema.get("properties", {}).items() if k in required
        }
    return "value"


def required_arguments(schema: dict) -> dict[str, Any]:
    required = schema.get("required", [])
    return {
        k: example(k, v, schema) for k, v in schema.get("properties", {}).items() if k in required
    }


def success_arguments(tool_name: str, schema: dict) -> dict[str, Any]:
    """Arguments expected to make the tool succeed; always valid against its schema."""
    arguments = {**required_arguments(schema), **OVERRIDES.get(tool_name, {})}
    Draft202012Validator(schema).validate(arguments)
    return arguments


def wrong_type(schema: dict, root: dict) -> Any:
    """A value of a JSON type the argument's schema doesn't allow."""
    schema = _resolve(schema, root)
    types = {
        _resolve(o, root).get("type") for o in schema.get("anyOf", schema.get("oneOf", [schema]))
    }
    for candidate in ({"not": "allowed"}, 12345, "not-allowed", [1, 2]):
        kind = {dict: "object", int: "integer", str: "string", list: "array"}[type(candidate)]
        if kind not in types and not (kind == "integer" and "number" in types):
            return candidate
    raise AssertionError("argument accepts every JSON type")
