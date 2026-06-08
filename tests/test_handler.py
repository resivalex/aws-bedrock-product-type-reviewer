"""Tests for the Lambda handler."""

import json
from unittest.mock import patch

import pytest

_SAMPLE_RESULT = {
    "normalized_name": "wall-ceiling lamp",
    "proposed_type_name": "wall-ceiling lamp",
    "contract_axes": ["mount type", "IP rating", "light source type"],
    "decision": "merge_with_existing",
    "merge_target_type_id": "wall_ceiling_lamp",
    "confidence": 0.88,
    "reasons": ["Title explicitly names wall-ceiling lamp as the main product."],
}


@pytest.fixture(autouse=True)
def _mock_pipeline():
    """Replace run_pipeline so handler tests never hit Bedrock."""
    with patch("src.handler.run_pipeline", return_value=_SAMPLE_RESULT):
        yield


def _invoke(body: dict) -> dict:
    from src.handler import lambda_handler
    return lambda_handler(
        {
            "body": json.dumps(body),
            "requestContext": {"requestId": "local-test-request"},
        },
        {},
    )


def _payload(response: dict) -> dict:
    return json.loads(response["body"])


def test_valid_request_returns_200():
    response = _invoke(
        {"product_title": "LED wall-ceiling lamp 18W", "category": "Lighting"}
    )
    assert response["statusCode"] == 200
    payload = _payload(response)
    assert payload["status"] == "ok"
    assert payload["request_id"] == "local-test-request"
    assert payload["input"]["product_title"] == "LED wall-ceiling lamp 18W"
    assert payload["result"]["decision"] == "merge_with_existing"


def test_missing_product_title_returns_400():
    response = _invoke({"category": "Lighting"})
    assert response["statusCode"] == 400
    assert _payload(response)["error"]["code"] == "missing_product_title"


def test_blank_product_title_returns_400():
    response = _invoke({"product_title": "   ", "category": "Lighting"})
    assert response["statusCode"] == 400
    assert _payload(response)["status"] == "error"


def test_too_long_product_title_returns_413():
    response = _invoke({"product_title": "x" * 301, "category": "Lighting"})
    assert response["statusCode"] == 413
    assert _payload(response)["error"]["code"] == "product_title_too_long"


def test_too_long_category_returns_413():
    response = _invoke({"product_title": "LED lamp", "category": "x" * 201})
    assert response["statusCode"] == 413
    assert _payload(response)["error"]["code"] == "category_too_long"


def test_oversized_body_returns_413():
    from src.handler import lambda_handler

    body = json.dumps({"product_title": "LED lamp", "category": "x" * 5000})
    response = lambda_handler({"body": body}, {})
    assert response["statusCode"] == 413
    assert _payload(response)["error"]["code"] == "payload_too_large"


def test_invalid_json_body_returns_400():
    from src.handler import lambda_handler
    response = lambda_handler({"body": "not json"}, {})
    assert response["statusCode"] == 400
    assert _payload(response)["error"]["code"] == "invalid_json"


def test_non_object_json_body_returns_400():
    from src.handler import lambda_handler
    response = lambda_handler({"body": "[]"}, {})
    assert response["statusCode"] == 400
    assert _payload(response)["error"]["code"] == "invalid_body"


def test_non_string_category_returns_400():
    response = _invoke({"product_title": "LED wall-ceiling lamp", "category": []})
    assert response["statusCode"] == 400
    assert _payload(response)["error"]["code"] == "invalid_category"


def test_bedrock_response_error_returns_502():
    from src.bedrock_client import BedrockResponseError
    from src.handler import lambda_handler

    with patch(
        "src.handler.run_pipeline",
        side_effect=BedrockResponseError("bad JSON"),
    ):
        response = lambda_handler(
            {"body": json.dumps({"product_title": "LED lamp"})},
            {},
        )

    assert response["statusCode"] == 502
    assert _payload(response)["error"]["code"] == "bedrock_response_error"
