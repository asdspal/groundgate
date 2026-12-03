#!/usr/bin/env python3
"""CDK application entry point for the GroundGate stack."""

import os

import aws_cdk as cdk
from groundgate_stack import GroundGateStack

app = cdk.App()

environment = app.node.try_get_context("environment") or os.environ.get(
    "GROUNDGATE_ENV", "dev"
)

GroundGateStack(
    app,
    f"groundgate-{environment}",
    environment=environment,
    env=cdk.Environment(
        account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
        region=os.environ.get("CDK_DEFAULT_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1")),
    ),
)

app.synth()
