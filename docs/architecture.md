# GroundGate architecture

```
caller (MCP client)
   |
   v
AgentCore Gateway (MCP, AWS_IAM)  -- exactly one tool: ground
   |
   v
broker Lambda - W1 pipeline (in order):
   normalize -> volatility classify -> intent gate (R1-R4)
   -> egress gate (STRICT_BLOCK / SAFE_SCRUB) -> domain/TTL/budget policy
   -> two-tier cache lookup -> global rate limiter -> provider router
   -> inbound quarantine -> trust-tiered cache write
   -> contract validate + one-shot repair -> synchronous receipt signing
   |
   +--> DynamoDB stores (tenant exact cache, shared semantic cache [SHARED partition,
   |    no tenant/query columns], budget/cost/audit ledgers, receipts, rate limit state)
   +--> KMS: data CMK (symmetric, per-environment) + sign CMK (asymmetric ECC)
   +--> OTel spans per boundary decision + CloudWatch metrics
   +--> AgentCore Web Search (InvokeWebSearch) - the sole live P0 provider
```
