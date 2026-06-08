# AWS Bedrock Product Type Reviewer

A serverless demo that takes a raw product title and classifies it into a product-type taxonomy using Amazon Bedrock.

The core idea is the **contract**: a product type is defined by the set of comparison axes users apply when choosing between products of that type. Two products belong to the same type if and only if their contracts match.

## How It Works

```
Client → Lambda Function URL → Lambda Handler → [Parse → Type via Bedrock] → JSON Response
```

The Lambda runs a two-stage Bedrock pipeline:

1. **Parse** — normalizes the raw title into an unambiguous product name (strips brand, accessories, sale units).
2. **Type** — matches the normalized name against a bundled taxonomy and returns a decision.

## Input / Output

**Request:**

```json
{
  "product_title": "LED wall-ceiling lamp 18W white round",
  "category": "Lighting > Wall & Ceiling Lights"
}
```

**Response:**

```json
{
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
```

`contract_axes` shows the comparison dimensions that define the type, making the decision traceable.

## Taxonomy Store

A static JSON file bundled with the Lambda:

```json
{
  "type_id": "wall_ceiling_lamp",
  "name": "wall-ceiling lamp",
  "contract_axes": ["mount type", "IP rating", "light source type"],
  "examples": ["round LED wall-ceiling lamp", "bathroom wall-ceiling lamp"]
}
```

## Fresh AWS Account Quickstart

Target region: `eu-west-3` (Paris).

1. Secure the AWS account with MFA and use an IAM Identity Center/admin deployment identity instead of root access keys.
2. Install AWS CLI v2 and AWS SAM CLI.
3. Configure a deployment profile for `eu-west-3`:

```bash
aws configure sso --profile bedrock-reviewer
aws sts get-caller-identity --profile bedrock-reviewer
```

4. In the Bedrock Console, enable Anthropic Claude Sonnet 4.6 model access. The default deployment invokes it from `eu-west-3` through the EU inference profile.
5. Deploy with SAM:

```bash
sam build
sam deploy --profile bedrock-reviewer
```

Default parameters are in `samconfig.toml`. The default Bedrock runtime model is the EU inference profile:

```text
eu.anthropic.claude-sonnet-4-6
```

The matching foundation model ID used for IAM scoping is:

```text
anthropic.claude-sonnet-4-6
```

To override the Bedrock model/profile pair:

```bash
sam deploy --profile bedrock-reviewer \
  --parameter-overrides \
  BedrockInferenceProfileId=eu.anthropic.claude-sonnet-4-6 \
  BedrockFoundationModelId=anthropic.claude-sonnet-4-6
```

The stack creates a Lambda Function URL (auth: `AWS_IAM`), an IAM role that can invoke the Function URL, a CloudWatch Log Group (30-day retention), and two CloudWatch Alarms (errors and duration).

By default, the Function URL invoker role can be assumed by principals in the deploying AWS account that have `sts:AssumeRole` permission. To restrict who can assume it, pass a specific principal ARN:

```bash
sam deploy --profile bedrock-reviewer \
  --parameter-overrides FunctionUrlInvokerPrincipalArn=arn:aws:iam::123456789012:role/MyCallerRole
```

Request guardrails default to a 4 KB JSON body, 300 characters for `product_title`, and 200 characters for `category`. Override `MaxRequestBodyBytes`, `MaxProductTitleChars`, and `MaxCategoryChars` during deployment if needed.

## Invoke The Live Function

Because the Function URL uses `AWS_IAM`, plain `curl` will fail unless the request is signed with AWS SigV4 by a principal with `lambda:InvokeFunctionUrl` and `lambda:InvokeFunction` permission. After deployment, copy the `FunctionUrl` output and run:

```bash
python3 scripts/invoke_function_url.py \
  https://example.lambda-url.eu-west-3.on.aws/ \
  --profile bedrock-reviewer
```

To send your own request body:

```bash
python3 scripts/invoke_function_url.py \
  https://example.lambda-url.eu-west-3.on.aws/ \
  --profile bedrock-reviewer \
  --payload-file request.json
```

Expected success is an HTTP `200` response with `normalized_name`, `decision`, `confidence`, and `contract_axes`. If the first Bedrock call returns `AccessDeniedException`, confirm Claude Sonnet 4.6 model access and inference-profile access in Bedrock, wait a few minutes, and retry.

## Make Commands

Common local and AWS commands are available through `make`:

```bash
make sso-login
make whoami
make test
make validate
make build
make deploy
make outputs
make function-url
make invoke
```

The defaults are `PROFILE=bedrock-reviewer`, `REGION=eu-west-3`, and `STACK=bedrock-product-type-reviewer`. Override them when needed:

```bash
make invoke PROFILE=bedrock-reviewer REGION=eu-west-3
make invoke URL=https://example.lambda-url.eu-west-3.on.aws/
make invoke ARGS="--product-title 'desk lamp' --category 'Lighting > Table Lamps'"
```

## Local Tests

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```
