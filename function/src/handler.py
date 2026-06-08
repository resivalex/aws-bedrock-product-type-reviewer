import json
import logging
import os
import time
from typing import Any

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

_JSON_HEADERS = {"Content-Type": "application/json"}


def lambda_handler(event, context):
    request_id = _request_id(event, context)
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


def _handle(event: dict[str, Any], request_id: str) -> dict[str, Any]:
    if not isinstance(event, dict):
        return _error(
            400,
            "invalid_event",
            "Lambda event must be a JSON object.",
            request_id,
        )

    if event.get("isBase64Encoded"):
        return _error(
            400,
            "unsupported_encoding",
            "Base64-encoded request bodies are not supported.",
            request_id,
        )

    raw_body = event.get("body") or "{}"
    if not isinstance(raw_body, str):
        return _error(
            400,
            "invalid_body",
            "Request body must be a JSON string.",
            request_id,
        )

    if len(raw_body.encode("utf-8")) > _MAX_REQUEST_BODY_BYTES:
        return _error(
            413,
            "payload_too_large",
            "Request body is too large.",
            request_id,
        )

    try:
        body = json.loads(raw_body)
    except json.JSONDecodeError:
        return _error(
            400,
            "invalid_json",
            "Request body is not valid JSON.",
            request_id,
        )

    if not isinstance(body, dict):
        return _error(
            400,
            "invalid_body",
            "Request body must be a JSON object.",
            request_id,
        )

    product_title = body.get("product_title")
    if not product_title or not isinstance(product_title, str):
        return _error(
            400,
            "missing_product_title",
            "Missing required field: product_title",
            request_id,
        )
    product_title = product_title.strip()
    if not product_title:
        return _error(
            400,
            "missing_product_title",
            "Missing required field: product_title",
            request_id,
        )
    if len(product_title) > _MAX_PRODUCT_TITLE_CHARS:
        return _error(
            413,
            "product_title_too_long",
            "Field is too long: product_title",
            request_id,
        )

    category = body.get("category", "")
    if not isinstance(category, str):
        return _error(
            400,
            "invalid_category",
            "Field must be a string: category",
            request_id,
        )
    category = category.strip()
    if len(category) > _MAX_CATEGORY_CHARS:
        return _error(
            413,
            "category_too_long",
            "Field is too long: category",
            request_id,
        )

    try:
        result = run_pipeline(product_title, category, request_id=request_id)
    except BedrockResponseError as e:
        logger.warning(json.dumps({
            "event": "bedrock_response_error",
            "request_id": request_id,
            "message": str(e),
        }))
        return _error(502, "bedrock_response_error", str(e), request_id)

    return _response(200, {
        "status": "ok",
        "request_id": request_id,
        "input": {
            "product_title": product_title,
            "category": category,
        },
        "result": result,
    })


def _response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": _JSON_HEADERS,
        "body": json.dumps(payload, ensure_ascii=False),
    }


def _error(
    status_code: int,
    code: str,
    message: str,
    request_id: str,
) -> dict[str, Any]:
    return _response(status_code, {
        "status": "error",
        "request_id": request_id,
        "error": {
            "code": code,
            "message": message,
        },
    })


def _request_id(event: Any, context: Any) -> str:
    aws_request_id = getattr(context, "aws_request_id", "")
    if aws_request_id:
        return aws_request_id

    if not isinstance(event, dict):
        return ""

    request_context = event.get("requestContext")
    if not isinstance(request_context, dict):
        return ""

    request_id = request_context.get("requestId")
    if isinstance(request_id, str):
        return request_id
    return ""
