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

## Deploy

Prerequisites: AWS CLI configured, SAM CLI installed, Bedrock model access enabled in your account.

```bash
sam build && sam deploy
```

Default parameters are in `samconfig.toml`. To override the Anthropic Claude model:

```bash
sam deploy --parameter-overrides BedrockModelId=anthropic.claude-3-haiku-20240307-v1:0
```

The stack creates a Lambda Function URL (auth: `AWS_IAM`), a CloudWatch Log Group (30-day retention), and two CloudWatch Alarms (errors and duration).

## Local Tests

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```
