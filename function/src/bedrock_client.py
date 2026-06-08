"""Thin wrapper around the Amazon Bedrock Runtime API."""

import json
import os
import time

import boto3
from aws_xray_sdk.core import xray_recorder
from botocore.exceptions import ClientError

_client = None

_RETRYABLE_ERRORS = (
    "ModelNotReadyException",
    "ServiceUnavailableException",
    "ThrottlingException",
)


class BedrockResponseError(Exception):
    """Raised when Bedrock invocation or response parsing fails."""


def _get_client():
    global _client
    if _client is None:
        _client = boto3.client(
            "bedrock-runtime",
            region_name=os.environ.get("AWS_REGION", "us-east-1"),
        )
    return _client


def invoke_model(prompt: str) -> str:
    """Send a prompt to the configured Bedrock model and return the text reply.

    Returns the concatenated text content from the model response.
    Retries up to 4 times with exponential back-off on throttling errors.
    """
    model_id = os.environ.get("BEDROCK_MODEL_ID")
    if not model_id:
        raise BedrockResponseError(
            "BEDROCK_MODEL_ID environment variable is not configured."
        )

    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": prompt}],
    })

    xray_recorder.begin_subsegment("bedrock_invoke_model")
    try:
        for attempt in range(5):
            try:
                response = _get_client().invoke_model(
                    modelId=model_id,
                    contentType="application/json",
                    accept="application/json",
                    body=body,
                )
                return _extract_text_response(response)
            except ClientError as e:
                error_code = e.response.get("Error", {}).get("Code", "Unknown")
                if error_code in _RETRYABLE_ERRORS and attempt < 4:
                    time.sleep(2 ** attempt)
                    continue
                raise BedrockResponseError(
                    f"Bedrock invoke_model failed: {error_code}"
                ) from e
    finally:
        xray_recorder.end_subsegment()


def _extract_text_response(response: dict) -> str:
    try:
        result = json.loads(response["body"].read())
        content = result["content"]
        if not isinstance(content, list) or not content:
            raise KeyError("content")
        text_parts = [
            block["text"]
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        ]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise BedrockResponseError(
            "Bedrock returned an unexpected response shape."
        ) from e

    if not text_parts:
        raise BedrockResponseError("Bedrock response did not include text content.")
    return "".join(text_parts)
