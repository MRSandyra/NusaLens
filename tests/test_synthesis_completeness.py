import pytest

from nusalens.agents.synthesizer import synthesize


def test_definition_keeps_following_explanation():
    result = synthesize('Dalam artikel Sensor, Apa itu sensor dan apa kegunaannya?', [{
        'chunk_id': 'wikipedia:Sensor_0',
        'text': 'Sensor adalah alat pendeteksi. Sensor digunakan untuk mengukur suhu.',
    }], version='v8')
    assert 'mengukur suhu' in result.answer
    assert result.citations == ['wikipedia:Sensor_0']


@pytest.mark.parametrize('hybrid', [False, True])
def test_missing_fact_is_disclosed_even_when_numeric_half_is_available(hybrid):
    question = 'Dalam artikel Sensor, Apa itu sensor dan berapa akurasi pengukurannya?'
    chunks = [{'chunk_id': 'wikipedia:Sensor_0', 'text': 'Sensor adalah alat pendeteksi suhu.'}]
    if hybrid:
        question += ' Lalu berikan Population, total Indonesia tahun 2020.'
        chunks.append({'chunk_id': 'sql_result', 'text': 'Hasil SQL terverifikasi: 100'})
    result = synthesize(question, chunks, version='v8')
    assert result.abstained
    assert result.answer.startswith('Jawaban parsial:')
    assert 'akurasi' in result.answer
    if hybrid:
        assert '100' in result.answer


def test_hybrid_missing_sql_is_disclosed():
    result = synthesize('Dalam artikel Sensor, Apa itu sensor? Lalu berikan Population, total Indonesia tahun 2020.', [
        {'chunk_id': 'wikipedia:Sensor_0', 'text': 'Sensor adalah alat pendeteksi suhu.'},
    ], version='v8')
    assert result.abstained
    assert 'hasil indikator yang diminta' in result.answer


def test_unrelated_article_cannot_fill_requested_definition():
    result = synthesize('Dalam artikel Sensor, Apa itu sensor?', [
        {'chunk_id': 'wikipedia:Pompa_0', 'text': 'Pompa adalah mesin pemindah cairan.'},
    ], version='v8')
    assert result.abstained
    assert 'pemindah cairan' not in result.answer


def test_truncated_lead_tail_is_not_presented_as_complete_sentence():
    result = synthesize('Dalam artikel Sensor, Apa itu sensor?', [
        {'chunk_id': 'wikipedia:Sensor_0', 'text': 'Sensor adalah alat pendeteksi suhu. Akurasi alat bergantung pada'},
    ], version='v8')
    assert 'bergantung pada' not in result.answer
