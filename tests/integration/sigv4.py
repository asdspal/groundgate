"""Minimal SigV4 POST signer for the AgentCore Gateway (service bedrock-agentcore)."""

import json
import os
import urllib.request

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest


def signed_post(url: str, payload: dict, region: str | None = None) -> dict:
    if region is None:
        region = url.split(".")[3] if ".amazonaws.com" in url else "us-west-2"
    body = json.dumps(payload).encode()
    session = boto3.session.Session()
    credentials = session.get_credentials().get_frozen_credentials()
    request = AWSRequest(
        method="POST",
        url=url,
        data=body,
        headers={"content-type": "application/json", "host": url.split("/")[2]},
    )
    SigV4Auth(credentials, "bedrock-agentcore", region).add_auth(request)
    req = urllib.request.Request(url, data=body, headers=dict(request.headers), method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def gateway_url_from_outputs(environment: str = "dev") -> str | None:
    path = os.path.join(os.path.dirname(__file__), "..", "..", "build", f"groundgate-{environment}-outputs.json")
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        outputs = json.load(fh)
    return outputs.get(f"groundgate-{environment}", {}).get("GatewayUrl")
