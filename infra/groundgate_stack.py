"""GroundGate CDK stack.

M0.8 walking skeleton: harness execution role (no shell actions), the minimal
exact-tier store, the broker Lambda, and the AgentCore Gateway with a single
Lambda target exposing exactly one tool: `ground`. The vector store is not
provisioned until M2 (per plan).
"""

import aws_cdk as cdk
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_kms as kms
from aws_cdk import aws_lambda as lambda_
from constructs import Construct
from iam import build_admin_role, build_harness_execution_role

GROUND_TOOL_SCHEMA = [
    {
        "Name": "ground",
        "Description": (
            "Ground a short query in governed, citation-backed web evidence. "
            "Returns a schema-valid evidence-only answer with a signed receipt id."
        ),
        "InputSchema": {
            "Type": "object",
            "Required": ["query"],
            "Properties": {
                "query": {
                    "Type": "string",
                    "Description": "The query to ground, 1 to 200 characters.",
                },
                "max_results": {
                    "Type": "integer",
                    "Description": "Maximum snippets to use, 1 to 25.",
                },
                "domain_include": {
                    "Type": "array",
                    "Items": {"Type": "string"},
                    "Description": "Restrict evidence to these domains.",
                },
                "domain_exclude": {
                    "Type": "array",
                    "Items": {"Type": "string"},
                    "Description": "Exclude evidence from these domains.",
                },
            },
        },
    }
]


class GroundGateStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, *, environment: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)
        self.groundgate_environment = environment
        prefix = f"groundgate-{environment}"

        # --- Two environment CMKs (R-025; OD-6, OD-23) ---
        # One symmetric data CMK per environment (not per tenant); one asymmetric
        # signing CMK (ECC) that can only Sign/Verify - never Encrypt.
        data_key = kms.Key(
            self,
            "DataCmk",
            alias=f"alias/groundgate-data-{environment}",
            enable_key_rotation=True,
            description=f"GroundGate {environment} data encryption CMK (one per environment, OD-6)",
        )
        sign_key = kms.Key(
            self,
            "SignCmk",
            alias=f"alias/groundgate-sign-{environment}",
            key_spec=kms.KeySpec.ECC_NIST_P256,
            key_usage=kms.KeyUsage.SIGN_VERIFY,
            description=f"GroundGate {environment} receipt signing CMK (asymmetric, OD-23)",
        )

        # --- Minimal store: exact cache tier only (vector store deferred to M2) ---
        exact_cache = dynamodb.Table(
            self,
            "ExactCacheTable",
            table_name=f"{prefix}-exact-cache",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            encryption=dynamodb.TableEncryption.CUSTOMER_MANAGED,
            encryption_key=data_key,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )

        # --- Broker Lambda ---
        broker = lambda_.Function(
            self,
            "BrokerFunction",
            function_name=f"{prefix}-broker",
            runtime=lambda_.Runtime.PYTHON_3_13,
            handler="src.broker.lambda_handler.lambda_handler",
            code=lambda_.Code.from_asset("build/lambda_bundle"),
            timeout=cdk.Duration.seconds(60),
            memory_size=512,
            environment={
                "GROUNDGATE_ENV": environment,
                "EXACT_CACHE_TABLE": exact_cache.table_name,
                "GROUNDGATE_DATA_KEY_ID": data_key.key_id,
                "GROUNDGATE_SIGN_KEY_ID": sign_key.key_id,
            },
        )
        broker.add_to_role_policy(
            iam.PolicyStatement(
                actions=["bedrock-agentcore:InvokeWebSearch"],
                resources=["*"],
            )
        )
        exact_cache.grant_read_write_data(broker)
        data_key.grant_encrypt_decrypt(broker)
        sign_key.grant(broker, "kms:Sign", "kms:Verify", "kms:GetPublicKey")

        # --- Harness execution role (least-privilege, R-023) + admin role split ---
        harness_role = build_harness_execution_role(
            self, environment, broker_function=broker, exact_cache=exact_cache
        )
        admin_role = build_admin_role(self, environment)

        # --- Gateway service role: may invoke exactly the broker Lambda ---
        gateway_role = iam.Role(
            self,
            "GatewayServiceRole",
            role_name=f"{prefix}-gateway",
            assumed_by=iam.ServicePrincipal("bedrock-agentcore.amazonaws.com"),
        )
        broker.grant_invoke(gateway_role)

        gateway = cdk.CfnResource(
            self,
            "Gateway",
            type="AWS::BedrockAgentCore::Gateway",
            properties={
                "Name": f"groundgate-{environment}",
                "ProtocolType": "MCP",
                "AuthorizerType": "AWS_IAM",
                "RoleArn": gateway_role.role_arn,
                "Description": "GroundGate governed grounding gateway (walking skeleton)",
                "ExceptionLevel": "DEBUG",
            },
        )

        target = cdk.CfnResource(
            self,
            "GatewayBrokerTarget",
            type="AWS::BedrockAgentCore::GatewayTarget",
            properties={
                "GatewayIdentifier": gateway.get_att("GatewayIdentifier").to_string(),
                "Name": "groundgate-broker",
                "CredentialProviderConfigurations": [
                    {"CredentialProviderType": "GATEWAY_IAM_ROLE"}
                ],
                "TargetConfiguration": {
                    "Mcp": {
                        "Lambda": {
                            "LambdaArn": broker.function_arn,
                            "ToolSchema": {"InlinePayload": GROUND_TOOL_SCHEMA},
                        }
                    }
                },
            },
        )
        target.add_dependency(gateway)

        broker.add_permission(
            "InvokeByGateway",
            principal=iam.ServicePrincipal("bedrock-agentcore.amazonaws.com"),
            action="lambda:InvokeFunction",
            source_arn=gateway.get_att("GatewayArn").to_string(),
        )

        cdk.CfnOutput(self, "GroundGateEnvironment", value=environment)
        cdk.CfnOutput(self, "GatewayUrl", value=gateway.get_att("GatewayUrl").to_string())
        cdk.CfnOutput(self, "GatewayIdentifier", value=gateway.get_att("GatewayIdentifier").to_string())
        cdk.CfnOutput(self, "BrokerFunctionName", value=broker.function_name)
        cdk.CfnOutput(self, "HarnessRoleArn", value=harness_role.role_arn)
        cdk.CfnOutput(self, "AdminRoleArn", value=admin_role.role_arn)
        cdk.CfnOutput(self, "ExactCacheTableName", value=exact_cache.table_name)
        cdk.CfnOutput(self, "DataKeyId", value=data_key.key_id)
        cdk.CfnOutput(self, "SignKeyId", value=sign_key.key_id)
