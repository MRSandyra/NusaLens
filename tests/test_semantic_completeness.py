import json

import pytest

from nusalens.agents import completeness
from nusalens.agents.synthesizer import synthesize

TEXT = "Sensor adalah alat pendeteksi suhu."


@pytest.mark.parametrize("body", ["not json", '{"supported":"true","quote":"Sensor adalah alat pendeteksi suhu."}',
    '{"supported":true,"quote":"Sensor berakurasi 99 persen."}',
    '{"supported":true,"quote":"Sensor"}'])
def test_malformed_or_fabricated_verifier_quotes_cannot_clear_partial_warning(monkeypatch, body):
    monkeypatch.setattr(completeness, "generate", lambda *a, **k: body)
    assert not completeness.aspect_supported("Apa itu sensor?", TEXT, TEXT)


def test_valid_supported_quote_and_failure_closed(monkeypatch):
    monkeypatch.setattr(completeness, "generate", lambda *a, **k: json.dumps({"supported": True, "quote": TEXT}))
    assert completeness.aspect_supported("Apa itu sensor?", TEXT, TEXT)
    assert not completeness.aspect_supported("Berapa biaya sensor di desa saya?", TEXT, TEXT)
    def fail(*a, **k):
        raise RuntimeError("model unavailable")
    monkeypatch.setattr(completeness, "generate", fail)
    assert not completeness.aspect_supported("Apa itu sensor?", TEXT, TEXT)


def test_verifier_limits_timeout_and_disables_long_retry_loops(monkeypatch):
    seen = {}
    def generate(*args, **kwargs):
        seen.update(kwargs)
        return json.dumps({"supported": True, "quote": TEXT})
    monkeypatch.setattr(completeness, "generate", generate)
    assert completeness.aspect_supported("Apa itu sensor?", TEXT, TEXT)
    assert seen["timeout_s"] == 10.0
    assert seen["max_attempts"] == 1
    assert seen["output_format"] == "json"
    assert seen["think"] is False


@pytest.mark.parametrize("question,answer", [
    ("Berapa akurasi pengukurannya?", "Sensor dibuat tahun 2020."),
    ("Berapa luasnya?", "Artikel ini ditulis tahun 2025."),
    ("Siapa penemunya?", "Pompa digunakan untuk memindahkan cairan."),
    ("Kapan baterai pertama dibuat?", "Baterai menyimpan energi kimia."),
    ("Di kota mana pabrik pertamanya?", "Turbin mengubah energi aliran menjadi putaran."),
])
def test_verifier_cannot_approve_a_typed_fact_without_the_requested_kind_of_value(monkeypatch, question, answer):
    def should_not_call(*a, **k):
        pytest.fail("Missing required value must be rejected before inference")
    monkeypatch.setattr(completeness, "generate", should_not_call)
    assert not completeness.aspect_supported(question, answer, answer)


def test_related_topic_without_the_requested_entity_cannot_be_marked_complete(monkeypatch):
    monkeypatch.setattr(completeness, "generate", lambda *a, **k: pytest.fail("Unrelated context must fail before inference"))
    assert not completeness.aspect_supported("Apa peran enzim dalam reaksi kimia?",
        "Reaksi kimia menghasilkan perubahan senyawa.", "Reaksi kimia menghasilkan perubahan senyawa.")


def test_v12_never_adds_verifier_output_to_the_answer(monkeypatch):
    monkeypatch.setattr(completeness, "generate", lambda *a, **k: json.dumps({"supported": True, "quote": TEXT,
        "answer": "Akurasi sensor 99 persen."}))
    result = synthesize("Dalam artikel Sensor, Apa itu sensor?", [{"chunk_id": "wikipedia:Sensor_0", "text": TEXT}], version="v12")
    assert not result.abstained
    assert "99" not in result.answer


def test_requested_examples_after_the_introductory_sentences_are_preserved(monkeypatch):
    first = "Magnet adalah benda yang menghasilkan medan magnet."
    monkeypatch.setattr(completeness, "generate", lambda *a, **k: json.dumps({"supported": True, "quote": first}))
    text = (first + " Magnet menarik beberapa bahan. Magnet dapat dibuat manusia. "
            "Magnet juga dapat ditemukan di alam. Kemagnetan memiliki arah. "
            "Contoh bahan yang ditarik kuat oleh magnet adalah besi dan baja.")
    result = synthesize("Dalam artikel Magnet, Bahan apa yang ditarik kuat oleh magnet?", [
        {"chunk_id": "upload:magnet_0", "title": "Magnet", "text": text}], version="v12")
    assert "besi dan baja" in result.answer


def test_material_composition_is_not_lost_after_introductory_context(monkeypatch):
    first = "Komet adalah benda langit yang mengelilingi Matahari."
    monkeypatch.setattr(completeness, "generate", lambda *a, **k: json.dumps({"supported": True, "quote": first}))
    text = (first + " Komet memiliki orbit. Komet tampak berekor. Nama komet memiliki sejarah. "
            "Ekor komet dapat terlihat dari Bumi. Ekor ion terbentuk dari proses ionisasi gas. "
            "Ekor debu terdiri dari partikel debu. Komet terbentuk dari es dan debu. "
            "Komet terdiri dari kumpulan debu dan gas yang membeku.")
    result = synthesize("Dalam artikel Komet, Komet terbuat dari apa?", [
        {"chunk_id": "upload:comet_0", "title": "Komet", "text": text}], version="v12")
    assert "es dan debu" in result.answer
    assert "gas yang membeku" in result.answer


def test_hybrid_verifier_sees_added_document_facts_without_the_sql_number(monkeypatch):
    seen = []
    def check(question, answer, evidence):
        seen.append(answer)
        assert "es dan debu" in answer
        assert "273523621" not in answer
        return "Komet terbentuk dari es dan debu."
    monkeypatch.setattr(completeness, "supported_quote", check)
    text = ("Komet adalah benda langit. Komet memiliki orbit. Komet tampak berekor. "
            "Nama komet memiliki sejarah. Ekor komet terlihat. Komet terbentuk dari es dan debu.")
    result = synthesize("Dalam artikel Komet, Komet terbuat dari apa? Lalu berikan Population, total Indonesia tahun 2020.", [
        {"chunk_id": "upload:comet_0", "title": "Komet", "text": text},
        {"chunk_id": "sql_result", "text": "Hasil SQL terverifikasi: 273523621"},
    ], version="v12")
    assert seen and not result.abstained
    assert result.answer.index("es dan debu") < result.answer.index("273523621")
