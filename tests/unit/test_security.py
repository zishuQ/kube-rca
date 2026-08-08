from cloud_diag.ingest.redaction import redact_secrets
from cloud_diag.planner.actions import RetrievalAction


def test_incident_secret_redaction() -> None:
    value = "Authorization: Bearer abc.def.ghi\npassword: super-secret\n"
    redacted = redact_secrets(value)
    assert "abc.def.ghi" not in redacted
    assert "super-secret" not in redacted
    assert redacted.count("[REDACTED]") == 2


def test_planner_action_dsl_contains_no_external_tool_action() -> None:
    actions = {item.value for item in RetrievalAction}
    assert not any(token in action for action in actions for token in ("SHELL", "MCP", "HTTP"))

