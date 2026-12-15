import pytest
from pydantic import ValidationError
from app.schemas.extraction import FieldSchema
from app.services.extraction.service import ExtractionService, validate_schema
from app.services.extraction.llm_provider import OllamaProvider

class Stub:
    model = "stub"
    def __init__(self, value): self.value = value
    def generate_json(self, system, prompt): return self.value

def schema(fields): return {"schema_version": 1, "fields": fields}

def field(fid, typ="string", **kw):
    return {"field_id": fid, "display_name": fid, "data_type": typ, **kw}

def test_dynamic_schema_nested_and_repeating():
    value = schema([field("locations", "list", items=field("location", "object", fields=[field("place")])),
                    field("reference", "string", required=True)])
    assert validate_schema(value)["fields"][0]["items"]["fields"][0]["field_id"] == "place"
    with pytest.raises(ValidationError):
        validate_schema(schema([field("same"), field("same", "integer")]))

def test_repeated_object_fields_receive_stable_instance_identifiers():
    value = schema([field("people", "list", required=True, items=field("person", "object", fields=[
        field("name", required=True), field("age", "integer")]))])
    source = [{"source_id": "line-1", "document_id": "d", "page_id": "p", "page_number": 1,
               "text": "Ana, 42; Leo, 38"}]
    stub = Stub({"records": [{"fields": {"people": {"raw_value": [{"name": "Ana", "age": 42},
        {"name": "Leo", "age": 38}], "normalized_value": [{"name": "Ana", "age": 42},
        {"name": "Leo", "age": 38}], "evidence": [{"source_id": "line-1", "quote": "Ana, 42; Leo, 38"}],
        "status": "supported"}}}]})
    fields = ExtractionService(stub).extract(value, source)["records"][0]["fields"]
    assert fields["people[0].name"]["raw_value"] == "Ana"
    assert fields["people[1].name"]["raw_value"] == "Leo"
    assert fields["people[0].name"]["evidence"][0]["source_id"] == "line-1"

def test_deterministic_labeled_number_and_missing_are_never_fabricated():
    value = schema([field("amount", "integer", required=True, constraints={"labels": ["Total"]}),
                    field("unknown", required=True)])
    out = ExtractionService(Stub({"records": []})).extract(value, [{"source_id": "r1", "document_id": "d",
        "page_id": "p", "page_number": 1, "text": "Total: 42"}])
    fields = out["records"][0]["fields"]
    assert fields["amount"]["raw_value"] == "42" and fields["amount"]["normalized_value"] == 42
    assert fields["amount"]["evidence"][0]["source_id"] == "r1"
    assert fields["unknown"]["raw_value"] is None and fields["unknown"]["human_verified"] is False

def test_invalid_evidence_is_rejected_and_model_failure_is_reviewable():
    value = schema([field("name")])
    stub = Stub({"records": [{"fields": {"name": {"raw_value": "Invented", "normalized_value": "Invented",
             "evidence": [{"source_id": "elsewhere", "quote": "Invented"}], "status": "supported"}}}]})
    source = [{"source_id": "r1", "document_id": "d", "page_id": "p", "page_number": 1, "text": "Actual"}]
    field_value = ExtractionService(stub).extract(value, source)["records"][0]["fields"]["name"]
    assert field_value["status"] == "unsupported" and field_value["normalized_value"] is None
    assert "unsupported_evidence" in field_value["issues"]

def test_malformed_model_shape_fails_closed():
    out = ExtractionService(Stub({"oops": True})).extract(schema([field("a")]),
        [{"source_id": "r", "document_id": "d", "page_id": "p", "page_number": 1, "text": "text"}])
    assert out["records"][0]["fields"]["a"]["raw_value"] is None

def test_ambiguous_historical_date_is_not_normalized():
    value = schema([field("date", "date")])
    stub = Stub({"records": [{"fields": {"date": {"raw_value": "03/04/1890", "normalized_value": "1890-04-03",
             "evidence": [{"source_id": "r", "quote": "03/04/1890"}], "status": "supported"}}}]})
    source = [{"source_id": "r", "document_id": "d", "page_id": "p", "page_number": 1, "text": "03/04/1890"}]
    value = ExtractionService(stub).extract(value, source)["records"][0]["fields"]["date"]
    assert value["raw_value"] == "03/04/1890"
    assert value["normalized_value"] is None and value["status"] == "ambiguous"
    assert "ambiguous_historical_date" in value["issues"]

def test_nested_required_values_are_validated():
    nested = field("details", "object", required=True, fields=[field("code", required=True)])
    value = schema([nested])
    stub = Stub({"records": [{"fields": {"details": {"raw_value": {"other": "x"},
             "normalized_value": {"other": "x"}, "evidence": [{"source_id": "r", "quote": "Other: x"}],
             "status": "supported"}}}]})
    source = [{"source_id": "r", "document_id": "d", "page_id": "p", "page_number": 1, "text": "Other: x"}]
    result = ExtractionService(stub).extract(value, source)["records"][0]["fields"]["details"]
    assert result["status"] == "unsupported" and result["normalized_value"] is None

def test_numeric_text_is_safely_normalized_and_label_can_omit_colon():
    value = schema([field("number", "integer", required=True, constraints={"labels": ["Núm."]}),
                    field("year", "integer")])
    source = [{"source_id": "r", "document_id": "d", "page_id": "p", "page_number": 1,
               "text": "Núm. 28.\nA seven-page text says 1571."}]
    out = ExtractionService(Stub({"records": []})).extract(value, source)["records"][0]["fields"]
    assert out["number"]["raw_value"] == "28" and out["number"]["normalized_value"] == 28

def test_same_region_recognition_disagreement_is_preserved_as_conflict():
    value = schema([field("name")])
    stub = Stub({"records": [{"fields": {"name": {"raw_value": "María", "normalized_value": "María",
        "evidence": [{"source_id": "line-a", "quote": "María"}], "status": "supported"}}}]})
    sources = [
        {"source_id": "line-a", "document_id": "d", "page_id": "p", "page_number": 1,
         "text": "María", "geometry": [1, 2, 3, 4], "granularity": "line"},
        {"source_id": "line-b", "document_id": "d", "page_id": "p", "page_number": 1,
         "text": "Maria", "geometry": [1, 2, 3, 4], "granularity": "line"},
    ]
    result = ExtractionService(stub).extract(value, sources)["records"][0]["fields"]["name"]
    assert result["status"] == "conflicting"
    assert any(x["raw_value"] == "Maria" for x in result["candidates"])

def test_multiple_records_and_multi_span_evidence_are_preserved():
    value = schema([field("description", required=True)])
    sources = [{"source_id": "a", "document_id": "d", "page_id": "p1", "page_number": 1, "text": "Jean arrived"},
               {"source_id": "b", "document_id": "d", "page_id": "p2", "page_number": 2, "text": "at the station"}]
    stub = Stub({"records": [
        {"fields": {"description": {"raw_value": "Jean arrived at the station", "normalized_value": "Jean arrived at the station",
         "evidence": [{"source_id": "a", "quote": "Jean arrived"}, {"source_id": "b", "quote": "at the station"}], "status": "supported"}}},
        {"fields": {"description": {"raw_value": "No second event", "normalized_value": "No second event",
         "evidence": [{"source_id": "a", "quote": "Jean arrived"}], "status": "supported"}}},
    ]})
    out = ExtractionService(stub).extract(value, sources)
    assert len(out["records"]) == 2
    assert len(out["records"][0]["fields"]["description"]["evidence"]) == 2
    assert out["records"][0]["fields"]["description"]["status"] == "supported"
    assert out["records"][1]["fields"]["description"]["status"] == "unsupported"

def test_ollama_adapter_rejects_nonlocal_endpoint():
    with pytest.raises(ValueError, match="loopback"):
        OllamaProvider(base_url="https://example.com")
