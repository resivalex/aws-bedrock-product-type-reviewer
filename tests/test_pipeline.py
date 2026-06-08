"""Tests for the two-stage Bedrock pipeline."""

import json
import os
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("BEDROCK_MODEL_ID", "test-model")

_PARSE_REPLY = "wall-ceiling lamp"
_TYPE_REPLY_DICT = {
    "normalized_name": "wall-ceiling lamp",
    "proposed_type_name": "wall-ceiling lamp",
    "contract_axes": ["mount type", "IP rating", "light source type"],
    "decision": "merge_with_existing",
    "merge_target_type_id": "wall_ceiling_lamp",
    "confidence": 0.95,
    "reasons": ["Exact match found in taxonomy."],
}
_TYPE_REPLY = json.dumps(_TYPE_REPLY_DICT)


def _run(title: str, category: str = "Lighting") -> dict:
    from src.pipeline import run_pipeline
    return run_pipeline(title, category)


def test_parse_happy_path():
    with patch("src.pipeline.invoke_model", side_effect=[_PARSE_REPLY, _TYPE_REPLY]):
        result = _run("Brilliant LED Wall Ceiling Lamp 2-pack")
    assert result["normalized_name"] == "wall-ceiling lamp"


def test_type_happy_path():
    with patch("src.pipeline.invoke_model", side_effect=[_PARSE_REPLY, _TYPE_REPLY]):
        result = _run("Brilliant LED Wall Ceiling Lamp 2-pack")
    assert result["decision"] == "merge_with_existing"
    assert result["merge_target_type_id"] == "wall_ceiling_lamp"
    assert result["confidence"] == 0.95


def test_type_trims_string_fields():
    type_reply = dict(
        _TYPE_REPLY_DICT,
        proposed_type_name=" wall-ceiling lamp ",
        contract_axes=[" mount type ", " IP rating ", " light source type "],
        reasons=[" Exact match found in taxonomy. "],
    )
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[_PARSE_REPLY, json.dumps(type_reply)],
    ):
        result = _run("Brilliant LED Wall Ceiling Lamp 2-pack")

    assert result["proposed_type_name"] == "wall-ceiling lamp"
    assert result["contract_axes"] == [
        "mount type",
        "IP rating",
        "light source type",
    ]
    assert result["reasons"] == ["Exact match found in taxonomy."]


def test_type_raises_on_non_json_reply():
    from src.bedrock_client import BedrockResponseError
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[_PARSE_REPLY, "not valid json"],
    ):
        with pytest.raises(BedrockResponseError, match="non-JSON"):
            _run("Some lamp")


def test_type_raises_on_missing_fields():
    from src.bedrock_client import BedrockResponseError
    incomplete = json.dumps({"normalized_name": "lamp"})
    with patch("src.pipeline.invoke_model", side_effect=[_PARSE_REPLY, incomplete]):
        with pytest.raises(BedrockResponseError, match="missing fields"):
            _run("Some lamp")


def test_parse_raises_on_multiline_reply():
    from src.bedrock_client import BedrockResponseError
    with patch(
        "src.pipeline.invoke_model",
        side_effect=["wall-ceiling lamp\nReason: exact match"],
    ):
        with pytest.raises(BedrockResponseError, match="single-line"):
            _run("Some lamp")


def test_parse_raises_on_json_reply():
    from src.bedrock_client import BedrockResponseError
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[json.dumps({"normalized_name": "wall-ceiling lamp"})],
    ):
        with pytest.raises(BedrockResponseError, match="plain text"):
            _run("Some lamp")


def test_parse_stage_owns_normalized_name():
    type_reply = dict(_TYPE_REPLY_DICT, normalized_name="ceiling light")
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[_PARSE_REPLY, json.dumps(type_reply)],
    ):
        result = _run("Brilliant LED Wall Ceiling Lamp 2-pack")
    assert result["normalized_name"] == _PARSE_REPLY


def test_type_raises_on_unknown_merge_target():
    from src.bedrock_client import BedrockResponseError
    type_reply = dict(_TYPE_REPLY_DICT, merge_target_type_id="unknown")
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[_PARSE_REPLY, json.dumps(type_reply)],
    ):
        with pytest.raises(BedrockResponseError, match="existing type"):
            _run("Some lamp")


def test_type_raises_on_contract_axes_mismatch():
    from src.bedrock_client import BedrockResponseError
    type_reply = dict(_TYPE_REPLY_DICT, contract_axes=["wrong axis"])
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[_PARSE_REPLY, json.dumps(type_reply)],
    ):
        with pytest.raises(BedrockResponseError, match="selected taxonomy type"):
            _run("Some lamp")


def test_type_raises_on_empty_contract_axes():
    from src.bedrock_client import BedrockResponseError
    type_reply = dict(_TYPE_REPLY_DICT, contract_axes=[])
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[_PARSE_REPLY, json.dumps(type_reply)],
    ):
        with pytest.raises(BedrockResponseError, match="at least one axis"):
            _run("Some lamp")


def test_type_raises_on_empty_reasons():
    from src.bedrock_client import BedrockResponseError
    type_reply = dict(_TYPE_REPLY_DICT, reasons=[])
    with patch(
        "src.pipeline.invoke_model",
        side_effect=[_PARSE_REPLY, json.dumps(type_reply)],
    ):
        with pytest.raises(BedrockResponseError, match="at least one explanation"):
            _run("Some lamp")


def test_bedrock_model_id_must_be_configured():
    from src.bedrock_client import BedrockResponseError
    import src.bedrock_client as bedrock_client

    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(BedrockResponseError, match="BEDROCK_MODEL_ID"):
            bedrock_client.invoke_model("hi")


def test_bedrock_text_blocks_are_joined():
    import src.bedrock_client as bedrock_client

    response = {
        "body": MagicMock(
            read=lambda: json.dumps(
                {"content": [{"text": "hello"}, {"text": " world"}]}
            ).encode()
        )
    }

    assert bedrock_client._extract_text_response(response) == "hello world"


def test_retry_on_throttling():
    from botocore.exceptions import ClientError
    import src.bedrock_client as bedrock_client

    throttle = ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}},
        "InvokeModel",
    )
    ok_response = {
        "body": MagicMock(
            read=lambda: json.dumps({"content": [{"text": "hello"}]}).encode()
        )
    }
    mock_boto_client = MagicMock()
    mock_boto_client.invoke_model.side_effect = [throttle, ok_response]

    original = bedrock_client._client
    bedrock_client._client = mock_boto_client
    try:
        with (
            patch("time.sleep"),
            patch("aws_xray_sdk.core.xray_recorder.begin_subsegment"),
            patch("aws_xray_sdk.core.xray_recorder.end_subsegment"),
        ):
            text = bedrock_client.invoke_model("hi")
        assert text == "hello"
        assert mock_boto_client.invoke_model.call_count == 2
    finally:
        bedrock_client._client = original
