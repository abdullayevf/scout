import json
from pathlib import Path
from unittest.mock import MagicMock

from apps.shared.enrichment.classify import CLASSIFY_SCHEMA, classify_listing

FACTS = json.loads(Path("tests/fixtures/gemini_classify_owner.json").read_text())


def _llm():
    llm = MagicMock()
    llm.generate_json.return_value = FACTS
    return llm


def test_russian_listing_asks_for_facts_only():
    llm = _llm()
    assert classify_listing(title="т", description="о", translate=False, llm=llm) == FACTS
    assert llm.generate_json.call_args.kwargs["schema"] == CLASSIFY_SCHEMA


def test_translation_comes_from_the_same_request():
    llm = _llm()
    classify_listing(title="t", description="Ikki xonali", translate=True, llm=llm)
    llm.generate_json.assert_called_once()
    schema = llm.generate_json.call_args.kwargs["schema"]
    assert "description_ru" in schema["required"]
    assert "description_ru" not in CLASSIFY_SCHEMA["properties"]
