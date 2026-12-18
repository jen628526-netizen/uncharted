from uncharted.archive.provenance import (
    Provenance, ProvenanceBuilder, canonical_json, sha256_text,
)


def test_sha256_determinism():
    assert sha256_text("hello") == sha256_text("hello")
    assert sha256_text("hello") != sha256_text("hello ")


def test_canonical_json_stable():
    a = canonical_json({"b": 2, "a": 1, "c": [3, 2, 1]})
    b = canonical_json({"a": 1, "b": 2, "c": [3, 2, 1]})
    assert a == b


def test_builder_records_prompt_hash():
    pb = ProvenanceBuilder().prompt("skeptic.v1", "Is this plausible?")
    p = pb.build()
    assert p.prompt_id == "skeptic.v1"
    assert p.prompt_hash == sha256_text("Is this plausible?")


def test_builder_tool_call_hashes_args_and_result():
    pb = ProvenanceBuilder().tool_call("search", {"q": "x"}, {"n": 0})
    p = pb.build()
    assert len(p.tool_calls) == 1
    assert p.tool_calls[0].args_hash == sha256_text(canonical_json({"q": "x"}))
    assert p.tool_calls[0].result_hash == sha256_text(canonical_json({"n": 0}))


def test_fingerprint_is_stable():
    p1 = ProvenanceBuilder().note("x").build()
    p2 = ProvenanceBuilder().note("x").build()
    assert p1.fingerprint() == p2.fingerprint()


def test_provenance_is_serializable():
    p = Provenance(model="m", model_version="1", adapter="null")
    round_trip = Provenance.model_validate_json(p.model_dump_json())
    assert round_trip == p
