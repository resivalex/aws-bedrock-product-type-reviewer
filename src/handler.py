import json
import logging
import time

from .bedrock_client import BedrockResponseError
from .pipeline import run_pipeline

logger = logging.getLogger(__name__)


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
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _error(400, "Request body is not valid JSON.")

    if not isinstance(body, dict):
        return _error(400, "Request body must be a JSON object.")

    product_title = body.get("product_title")
    if not product_title or not isinstance(product_title, str):
        return _error(400, "Missing required field: product_title")

    category = body.get("category", "")
    if not isinstance(category, str):
        return _error(400, "Field must be a string: category")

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
