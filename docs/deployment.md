# GroundGate deployment checklist (dev)

## Pre-deploy
1. AWS credentials present: `aws sts get-caller-identity` exits zero.
2. Bedrock model access enabled in the account/Region:
   `aws bedrock list-foundation-models --region us-east-1` returns a non-empty list.
3. Toolchain pins installed: `bash scripts/toolchain_probe.sh` exits zero.
4. No secrets in the tree: `.env` files are git-ignored and never bundled.

## Deploy
```
bash scripts/deploy.sh dev
```
The script bundles the broker Lambda (`build/lambda_bundle`), synthesises the
CDK app and deploys the `groundgate-dev` stack with `--require-approval never`.
Outputs land in `build/groundgate-dev-outputs.json`.

## Post-deploy checklist
1. `aws cloudformation describe-stacks --stack-name groundgate-dev` shows
   `CREATE_COMPLETE` or `UPDATE_COMPLETE`.
2. The stack outputs carry `GatewayUrl`, `BrokerFunctionName`,
   `HarnessRoleArn` and `ExactCacheTableName`.
3. The harness execution role has no shell-action permissions:
   `aws iam get-role --role-name groundgate-dev-harness`.
4. The end-to-end integration test passes against the deployed Gateway:
   `GROUNDGATE_GATEWAY_URL=<GatewayUrl> .venv/bin/python -m pytest tests/integration -q`.
5. The public surface is the Gateway only; the broker Lambda has no Function
   URL in the deployed configuration.

## Teardown
```
npx cdk destroy --app '.venv/bin/python infra/app.py' --context environment=dev groundgate-dev
```
