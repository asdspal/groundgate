"""M1.10 acceptance: least-privilege harness and admin roles over the synth template."""

import json
import subprocess
from pathlib import Path

import pytest

FORBIDDEN_SHELL_ACTIONS = {
    "ssm:SendCommand",
    "ssm:StartSession",
    "ec2-instance-connect:SendSSHPublicKey",
    "ecs:ExecuteCommand",
}


@pytest.fixture(scope="module")
def template() -> dict:
    subprocess.run(
        ["npx", "cdk", "synth", "--app", ".venv/bin/python infra/app.py", "--quiet"],
        check=True, capture_output=True, timeout=300,
    )
    candidates = sorted(Path("cdk.out").glob("groundgate-dev.template.json"))
    if not candidates:
        pytest.skip("synth did not produce the dev template")
    return json.loads(candidates[0].read_text())


def _role_policies(template: dict, role_logical_fragment: str) -> list[dict]:
    statements = []
    for logical_id, resource in template.get("Resources", {}).items():
        if resource.get("Type") == "AWS::IAM::Policy" and role_logical_fragment in logical_id:
            doc = resource["Properties"]["PolicyDocument"]
            statements.extend(doc["Statement"])
    return statements


def _actions(statements) -> list[str]:
    out = []
    for stmt in statements:
        actions = stmt.get("Action", [])
        out.extend([actions] if isinstance(actions, str) else actions)
    return out


def test_harness_role_has_no_wildcard_action(template):
    stmts = _role_policies(template, "HarnessExecutionRole")
    assert stmts, "harness execution role policy missing from template"
    for action in _actions(stmts):
        assert "*" not in action, f"wildcard action forbidden: {action}"


def test_harness_role_has_no_shell_permission(template):
    actions = {a.lower() for a in _actions(_role_policies(template, "HarnessExecutionRole"))}
    for forbidden in FORBIDDEN_SHELL_ACTIONS:
        assert forbidden.lower() not in actions


def test_harness_role_only_grants_what_the_harness_uses(template):
    actions = set(_actions(_role_policies(template, "HarnessExecutionRole")))
    allowed = {
        "lambda:InvokeFunction",
        "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
        "dynamodb:DeleteItem", "dynamodb:Query",
        "logs:CreateLogStream", "logs:PutLogEvents",
    }
    assert actions <= allowed, f"unexpected actions: {actions - allowed}"


def test_admin_role_cannot_invoke_ground(template):
    actions = set(_actions(_role_policies(template, "AdminRole")))
    assert "lambda:InvokeFunction" not in actions
    assert not any("bedrock-agentcore" in a for a in actions)


def test_no_role_policy_has_star_resource_without_need(template):
    for fragment in ("HarnessExecutionRole", "AdminRole"):
        for stmt in _role_policies(template, fragment):
            resources = stmt.get("Resource", [])
            resources = [resources] if isinstance(resources, str) else resources
            for resource in resources:
                assert resource != "*", f"{fragment} has a bare star resource"
