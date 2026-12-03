# Marketplace packaging path (descriptive - no listing exists)

## Shape
GroundGate packages as a **VPC appliance**: the buyer deploys the CDK stack into
their own VPC (the broker Lambda, the DynamoDB state stores, the two environment
CMKs and the AgentCore Gateway). The buyer's agents call the metered MCP endpoint
of their own Gateway instance; nothing tenant-private ever crosses an account
boundary because the shared semantic cache carries no tenant column and no query
text by construction.

## Target category
AWS Marketplace category: **Machine Learning > ML Solutions** (agent tooling /
governance). The listing would be a CloudFormation/CDK-based appliance product
with an AMI-free, serverless delivery - no pricing claim is made here because no
first-party pricing source has been retrieved for Marketplace appliance metering
of this shape.

## Buyer flow
1. Buyer subscribes in the AWS Marketplace console.
2. Buyer deploys the appliance stack into a chosen VPC with their own KMS and
   networking constraints.
3. Buyer's agents call the Gateway MCP endpoint with IAM SigV4 credentials.
4. Usage is metered per the metering dimension (open question, below).

## Open question Q-001 (deliberately undecided)
The metering dimension - **per query or per seat** - remains OPEN. This document
does not decide it; it is recorded as `Q-001` in the implementation handoff and
requires live Marketplace metering evidence that is out of scope for the hackathon
build.

## Out of scope (deliberately)
- No actual Marketplace listing is created or implied.
- No cross-account shared cache replication.
- No buyer-side admin console beyond the four console routes already built.
