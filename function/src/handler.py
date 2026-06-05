import json
import logging
import os
import time

from .bedrock_client import BedrockResponseError
from .pipeline import run_pipeline

logger = logging.getLogger(__name__)

_DEFAULT_MAX_REQUEST_BODY_BYTES = 4096
_DEFAULT_MAX_PRODUCT_TITLE_CHARS = 300
_DEFAULT_MAX_CATEGORY_CHARS = 200

_MAX_REQUEST_BODY_BYTES = int(
    os.environ.get("MAX_REQUEST_BODY_BYTES", _DEFAULT_MAX_REQUEST_BODY_BYTES)
)
_MAX_PRODUCT_TITLE_CHARS = int(
    os.environ.get("MAX_PRODUCT_TITLE_CHARS", _DEFAULT_MAX_PRODUCT_TITLE_CHARS)
)
_MAX_CATEGORY_CHARS = int(
    os.environ.get("MAX_CATEGORY_CHARS", _DEFAULT_MAX_CATEGORY_CHARS)
)


def lambda_handler(event, context):
    request_id = getattr(context, "aws_request_id", "")
    t0 = time.time()
    logger.info(json.dumps({"event": "request_start", "request_id": request_id}))

    response = _handle(event, request_id)

    logger.info(json.dumps({
        "event": "request_end",
        "request_id": request_id,
        "status_code": response["statusCode"],
        "total_latency_ms": int((time.time() - t0) * 1000),
    }))

    return response


def _handle(event: dict, request_id: str) -> dict:
    if event.get("isBase64Encoded"):
        return _error(400, "Base64-encoded request bodies are not supported.")

    raw_body = event.get("body") or "{}"
    if not isinstance(raw_body, str):
        return _error(400, "Request body must be a JSON string.")

    if len(raw_body.encode("utf-8")) > _MAX_REQUEST_BODY_BYTES:
        return _error(413, "Request body is too large.")

    try:
        body = json.loads(raw_body)
    except json.JSONDecodeError:
        return _error(400, "Request body is not valid JSON.")

    if not isinstance(body, dict):
        return _error(400, "Request body must be a JSON object.")

    product_title = body.get("product_title")
    if not product_title or not isinstance(product_title, str):
        return _error(400, "Missing required field: product_title")
    product_title = product_title.strip()
    if not product_title:
        return _error(400, "Missing required field: product_title")
    if len(product_title) > _MAX_PRODUCT_TITLE_CHARS:
        return _error(413, "Field is too long: product_title")

    category = body.get("category", "")
    if not isinstance(category, str):
        return _error(400, "Field must be a string: category")
    category = category.strip()
    if len(category) > _MAX_CATEGORY_CHARS:
        return _error(413, "Field is too long: category")

    try:
        result = run_pipeline(product_title, category, request_id=request_id)
    except BedrockResponseError as e:
        return {
            "statusCode": 502,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"bedrock_error": str(e)}),
        }

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(result),
    }


def _error(status_code: int, message: str) -> dict:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"error": message}),
    }
