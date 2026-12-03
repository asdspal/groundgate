"""Least-privilege IAM roles (R-023; srd.md section 11.2).

One execution role per harness with an explicit action list and resource ARNs -
no wildcard action, no shell or command-execution permission (no ssm:SendCommand
or equivalent). A separate admin role carries the purge/promote data actions but
no invoke permission on `ground`.
"""

from aws_cdk import aws_iam as iam


def build_harness_execution_role(scope, environment: str, *, broker_function, exact_cache) -> iam.Role:
    """The harness role: only the actions the harness uses, on exact resources."""
    role = iam.Role(
        scope,
        "HarnessExecutionRole",
        role_name=f"groundgate-{environment}-harness",
        assumed_by=iam.ServicePrincipal("bedrock-agentcore.amazonaws.com"),
        description="GroundGate harness execution role; no shell actions permitted",
    )

    # invoke the broker Lambda target through the Gateway - the one tool
    role.add_to_policy(
        iam.PolicyStatement(
            sid="InvokeBrokerTool",
            actions=["lambda:InvokeFunction"],
            resources=[broker_function.function_arn],
        )
    )
    # read/write only the exact-cache table and its indexes
    role.add_to_policy(
        iam.PolicyStatement(
            sid="ExactCacheAccess",
            actions=[
                "dynamodb:GetItem",
                "dynamodb:PutItem",
                "dynamodb:UpdateItem",
                "dynamodb:DeleteItem",
                "dynamodb:Query",
            ],
            resources=[exact_cache.table_arn, f"{exact_cache.table_arn}/index/*"],
        )
    )
    # observability: scoped log group only
    role.add_to_policy(
        iam.PolicyStatement(
            sid="ScopedLogs",
            actions=["logs:CreateLogStream", "logs:PutLogEvents"],
            resources=[
                f"arn:aws:logs:*:*:log-group:/groundgate/{environment}/*",
            ],
        )
    )
    return role


def build_admin_role(scope, environment: str) -> iam.Role:
    """The SecOps admin role: purge/promote data actions, NO invoke on ground.

    Notably absent: lambda:InvokeFunction, bedrock-agentcore invocation actions,
    and any shell/command-execution permission."""
    role = iam.Role(
        scope,
        "AdminRole",
        role_name=f"groundgate-{environment}-admin",
        assumed_by=iam.ServicePrincipal("bedrock-agentcore.amazonaws.com"),
        description="GroundGate SecOps admin role; cannot invoke the ground tool",
    )
    role.add_to_policy(
        iam.PolicyStatement(
            sid="SharedCachePurge",
            actions=["dynamodb:Scan", "dynamodb:DeleteItem", "dynamodb:Query", "dynamodb:PutItem"],
            resources=[f"arn:aws:dynamodb:*:*:table/groundgate-{environment}-shared-*"],
        )
    )
    role.add_to_policy(
        iam.PolicyStatement(
            sid="AuditRead",
            actions=["dynamodb:GetItem", "dynamodb:Query"],
            resources=[f"arn:aws:dynamodb:*:*:table/groundgate-{environment}-audit-*"],
        )
    )
    return role
