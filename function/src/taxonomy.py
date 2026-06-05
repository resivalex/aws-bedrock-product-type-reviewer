"""Load and cache the bundled product-type taxonomy."""

import json
import os

_TAXONOMY_PATH = os.path.join(os.path.dirname(__file__), "..", "taxonomy", "types.json")

_cache: list | None = None


def load_taxonomy() -> list:
    """Return the taxonomy as a list of type dicts (loaded once per cold-start)."""
    global _cache
    if _cache is None:
        with open(_TAXONOMY_PATH, encoding="utf-8") as f:
            _cache = json.load(f)
    return _cache
