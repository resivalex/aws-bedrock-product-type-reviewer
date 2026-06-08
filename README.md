# AWS Bedrock Product Type Reviewer

A serverless product-data service that reviews raw commerce product titles and
classifies them against a product-type taxonomy with Amazon Bedrock. It is
designed for catalog teams that need consistent type decisions, traceable
taxonomy merges, and clear signals when a new product type should be created.

The service is built around a simple but useful product-data contract: a product
type is defined by the comparison axes customers use when choosing between
products of that type. Two products belong to the same type when their comparison
contract matches.

## Core Capabilities

- Lambda Function URL protected with `AWS_IAM`
- Amazon Bedrock invocation through a configurable inference profile
- A two-stage model pipeline: title parsing, then taxonomy classification
- Stable JSON response envelopes with request IDs and structured error codes
- Request-size guardrails, field validation, X-Ray tracing, logs, and alarms
- A signed CLI invoker for operational checks and repeatable evaluations

## Architecture

```text
Client
  -> Lambda Function URL (AWS_IAM)
  -> Lambda handler
  -> Parse title with Bedrock
  -> Classify normalized name against bundled taxonomy
  -> JSON response
```

The bundled taxonomy lives in `function/taxonomy/types.json`. Each entry defines
a type name, a stable `type_id`, representative examples, and the contract axes
that make the type distinct.

```json
{
  "type_id": "wall_ceiling_lamp",
  "name": "wall-ceiling lamp",
  "contract_axes": ["mount type", "IP rating", "light source type"],
  "examples": ["round LED wall-ceiling lamp", "bathroom wall-ceiling lamp"]
}
```

## API Contract

Send a JSON object with a required `product_title` and an optional `category`.

```json
{
  "product_title": "LED wall-ceiling lamp 18W white round",
  "category": "Lighting > Wall & Ceiling Lights"
}
```

Successful responses use a consistent envelope:

```json
{
  "status": "ok",
  "request_id": "c1f0f403-4b8e-41cb-96df-6d6e1f32a2e4",
  "input": {
    "product_title": "LED wall-ceiling lamp 18W white round",
    "category": "Lighting > Wall & Ceiling Lights"
  },
  "result": {
    "normalized_name": "wall-ceiling lamp",
    "proposed_type_name": "wall-ceiling lamp",
    "contract_axes": ["mount type", "IP rating", "light source type"],
    "decision": "merge_with_existing",
    "merge_target_type_id": "wall_ceiling_lamp",
    "confidence": 0.88,
    "reasons": [
      "Title explicitly names wall-ceiling lamp as the main product.",
      "Contract axes match the existing type exactly."
    ]
  }
}
```

Error responses follow the same shape:

```json
{
  "status": "error",
  "request_id": "c1f0f403-4b8e-41cb-96df-6d6e1f32a2e4",
  "error": {
    "code": "missing_product_title",
    "message": "Missing required field: product_title"
  }
}
```

Request guardrails default to a 4 KB JSON body, 300 characters for
`product_title`, and 200 characters for `category`. Override
`MaxRequestBodyBytes`, `MaxProductTitleChars`, and `MaxCategoryChars` during
deployment if needed.

## Local Development

Create a virtual environment and install the test dependencies:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

Run the unit tests:

```bash
.venv/bin/python -m pytest -q
```

The tests mock Bedrock, so they are safe to run without AWS credentials or model
access.

## Deploy

The default deployment target is `eu-west-3` (Paris). The SAM parameters use the
EU inference profile by default:

```text
eu.anthropic.claude-sonnet-4-6
```

The matching foundation model ID used for IAM scoping is:

```text
anthropic.claude-sonnet-4-6
```

For a fresh AWS account:

1. Secure the account with MFA.
2. Use an IAM Identity Center or admin deployment identity instead of root keys.
3. Install AWS CLI v2 and AWS SAM CLI.
4. Configure SSO and confirm the caller identity.
5. Enable access to the configured Anthropic Claude model in Amazon Bedrock.
6. Build and deploy with SAM.

```bash
aws configure sso --profile bedrock-reviewer
aws sts get-caller-identity --profile bedrock-reviewer
sam build
sam deploy --profile bedrock-reviewer
```

Default deployment values are in `samconfig.toml`. To override the model/profile
pair:

```bash
sam deploy --profile bedrock-reviewer \
  --parameter-overrides \
  BedrockInferenceProfileId=eu.anthropic.claude-sonnet-4-6 \
  BedrockFoundationModelId=anthropic.claude-sonnet-4-6
```

The stack creates:

- Lambda function and IAM-protected Function URL
- IAM role for signed Function URL invocation
- Bedrock invoke permissions scoped to the configured profile/model
- CloudWatch log group with 30-day retention
- CloudWatch alarms for errors and high p99 duration

By default, the Function URL invoker role can be assumed by principals in the
deploying AWS account that have `sts:AssumeRole` permission. To restrict access,
pass a specific principal ARN:

```bash
sam deploy --profile bedrock-reviewer \
  --parameter-overrides \
  FunctionUrlInvokerPrincipalArn=arn:aws:iam::123456789012:role/MyCallerRole
```

## Invoke The Live Function

Because the Function URL uses `AWS_IAM`, plain `curl` will fail unless the
request is signed with AWS SigV4 by a principal with `lambda:InvokeFunctionUrl`
and `lambda:InvokeFunction` permission.

After deployment, copy the `FunctionUrl` stack output and run:

```bash
python3 scripts/invoke_function_url.py \
  https://example.lambda-url.eu-west-3.on.aws/ \
  --profile bedrock-reviewer
```

To send a custom body:

```bash
python3 scripts/invoke_function_url.py \
  https://example.lambda-url.eu-west-3.on.aws/ \
  --profile bedrock-reviewer \
  --payload-file request.json
```

The helper prints the signed request payload and the formatted JSON response.
Expected success is an HTTP `200` response with `status: ok`,
`result.normalized_name`, `result.decision`, `result.confidence`, and
`result.contract_axes`.

If the first Bedrock call returns `AccessDeniedException`, confirm model access
and inference-profile access in the Bedrock console, wait a few minutes, and
retry.

## Make Targets

Common local and AWS commands are available through `make`:

```bash
make help
make install-dev
make test
make validate
make build
make deploy
make outputs
make function-url
make invoker-role
make invoke
```

Defaults are `PROFILE=bedrock-reviewer`, `REGION=eu-west-3`, and
`STACK=bedrock-product-type-reviewer`. Override them when needed:

```bash
make invoke PROFILE=bedrock-reviewer REGION=eu-west-3
make invoke URL=https://example.lambda-url.eu-west-3.on.aws/
make invoke ARGS="--product-title 'desk lamp' --category 'Lighting > Table Lamps'"
```
