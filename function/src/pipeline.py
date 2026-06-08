"""
Two-stage Bedrock pipeline.

Stage 1 – Parse:  raw title  →  normalized product name
Stage 2 – Type:   normalized name + taxonomy  →  classification decision
"""

import json
import logging
import time

from .bedrock_client import BedrockResponseError, invoke_model
from .taxonomy import load_taxonomy

logger = logging.getLogger(__name__)

_REQUIRED_TYPE_FIELDS = {
    "proposed_type_name",
    "contract_axes",
    "decision",
    "merge_target_type_id",
    "confidence",
    "reasons",
}

_VALID_DECISIONS = {"merge_with_existing", "create_new_type"}
_MAX_NORMALIZED_NAME_LENGTH = 120
_MAX_TYPE_NAME_LENGTH = 120


def run_pipeline(product_title: str, category: str, request_id: str = "") -> dict:
    taxonomy = load_taxonomy()

    t0 = time.time()
    normalized_name = _parse(product_title, category)
    logger.info(json.dumps({
        "stage": "parse",
        "request_id": request_id,
        "latency_ms": int((time.time() - t0) * 1000),
    }))

    t1 = time.time()
    decision = _type(normalized_name, category, taxonomy)
    logger.info(json.dumps({
        "stage": "type",
        "request_id": request_id,
        "latency_ms": int((time.time() - t1) * 1000),
    }))

    return {**decision, "normalized_name": normalized_name}


def _parse(product_title: str, category: str) -> str:
    """Stage 1: normalise the raw title into an unambiguous product name."""
    prompt = (
        f"Category: {category}\n"
        f"Raw product title: {product_title}\n\n"
        "Extract the core product name from the raw title. "
        "Remove brand names, packaging quantities (e.g. '2-pack', 'set of 3'), "
        "accessories, and sale-unit phrases. "
        "Return only the normalised product name as a single short phrase. "
        "No explanation, no punctuation at the end."
    )
    normalized_name = invoke_model(prompt).strip()
    _validate_normalized_name(normalized_name)
    return normalized_name


def _type(normalized_name: str, category: str, taxonomy: list) -> dict:
    """Stage 2: match the normalized name against the taxonomy."""
    taxonomy_json = json.dumps(taxonomy, ensure_ascii=False, indent=2)
    prompt = (
        f"Category: {category}\n"
        f"Normalized product name: {normalized_name}\n\n"
        f"Taxonomy:\n{taxonomy_json}\n\n"
        "Classify the product against the taxonomy above. "
        'Reply with valid JSON only — no markdown, no explanation. '
        "Do not rewrite or reinterpret the normalized product name; only decide its type.\n"
        "Schema:\n"
        "{\n"
        '  "proposed_type_name": "<string>",\n'
        '  "contract_axes": ["<axis>", ...],\n'
        '  "decision": "merge_with_existing" | "create_new_type",\n'
        '  "merge_target_type_id": "<type_id or null>",\n'
        '  "confidence": <float 0.0–1.0>,\n'
        '  "reasons": ["<string>", ...]\n'
        "}"
    )
    raw = invoke_model(prompt).strip()
    try:
        result = json.loads(raw)
    except json.JSONDecodeError as e:
        raise BedrockResponseError(f"Model returned non-JSON: {e}") from e

    if not isinstance(result, dict):
        raise BedrockResponseError("Model response must be a JSON object.")

    result.pop("normalized_name", None)
    result = _clean_type_result(result)
    missing = _REQUIRED_TYPE_FIELDS - result.keys()
    if missing:
        raise BedrockResponseError(f"Model response missing fields: {missing}")

    _validate_type_result(result, taxonomy)
    return result


def _validate_type_result(result: dict, taxonomy: list) -> None:
    decision = result["decision"]
    if decision not in _VALID_DECISIONS:
        raise BedrockResponseError(f"Invalid decision: {decision}")

    if not _is_non_empty_string(result["proposed_type_name"]):
        raise BedrockResponseError("proposed_type_name must be a non-empty string.")
    if len(result["proposed_type_name"]) > _MAX_TYPE_NAME_LENGTH:
        raise BedrockResponseError("proposed_type_name is too long.")

    if not _is_string_list(result["contract_axes"]):
        raise BedrockResponseError("contract_axes must be a list of strings.")
    if not result["contract_axes"]:
        raise BedrockResponseError("contract_axes must contain at least one axis.")

    confidence = result["confidence"]
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise BedrockResponseError("confidence must be a number.")
    if not 0 <= confidence <= 1:
        raise BedrockResponseError("confidence must be between 0.0 and 1.0.")

    if not _is_string_list(result["reasons"]):
        raise BedrockResponseError("reasons must be a list of strings.")
    if not result["reasons"]:
        raise BedrockResponseError("reasons must contain at least one explanation.")

    merge_target = result["merge_target_type_id"]
    taxonomy_by_id = {
        item.get("type_id"): item
        for item in taxonomy
        if isinstance(item, dict) and isinstance(item.get("type_id"), str)
    }

    if decision == "merge_with_existing":
        if not isinstance(merge_target, str) or merge_target not in taxonomy_by_id:
            raise BedrockResponseError(
                "merge_target_type_id must name an existing type."
            )
        expected_axes = taxonomy_by_id[merge_target].get("contract_axes")
        if result["contract_axes"] != expected_axes:
            raise BedrockResponseError(
                "contract_axes must match the selected taxonomy type."
            )
        return

    if merge_target is not None:
        raise BedrockResponseError(
            "merge_target_type_id must be null when creating a new type."
        )


def _clean_type_result(result: dict) -> dict:
    cleaned = dict(result)

    if isinstance(cleaned.get("proposed_type_name"), str):
        cleaned["proposed_type_name"] = cleaned["proposed_type_name"].strip()

    for field in ("contract_axes", "reasons"):
        if isinstance(cleaned.get(field), list):
            cleaned[field] = [
                item.strip() if isinstance(item, str) else item
                for item in cleaned[field]
            ]

    return cleaned


def _is_non_empty_string(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_string_list(value) -> bool:
    return isinstance(value, list) and all(
        _is_non_empty_string(item) for item in value
    )


def _validate_normalized_name(value: str) -> None:
    if not _is_non_empty_string(value):
        raise BedrockResponseError("Parse stage returned an empty product name.")

    if "\n" in value or "\r" in value:
        raise BedrockResponseError(
            "Parse stage must return a single-line product name."
        )

    if len(value) > _MAX_NORMALIZED_NAME_LENGTH:
        raise BedrockResponseError(
            "Parse stage returned an overly long product name."
        )

    if _looks_like_json(value):
        raise BedrockResponseError("Parse stage must return plain text, not JSON.")


def _looks_like_json(value: str) -> bool:
    try:
        json.loads(value)
    except json.JSONDecodeError:
        return False
    return True
