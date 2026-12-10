import pytest
from nusalens.agents.synthesizer import synthesize
from nusalens.agents.query_parts import anchor_document_question, document_question, sql_question


@pytest.mark.parametrize('title,question,text', [
    ('Transformator','Apa itu transformator dan apa saja jenis transformator?',
     'Transformator adalah peralatan pengubah energi listrik. Jenis transformator meliputi penaik tegangan, penurun tegangan, pengukuran dan elektronik.'),
    ('Monarki','Apa arti monos dan archein dalam asal kata monarki dan apa itu monarki?',
     'Monarki berasal dari monos yang berarti satu dan archein yang berarti raja. Monarki merupakan pemerintahan oleh penguasa monarki.'),
])
def test_complete_forms_no_longer_raise_false_partial(title,question,text):
    result=synthesize(f'Dalam artikel {title}, {question}',[{'chunk_id':f'wikipedia:{title}_0','text':text}],version='v10')
    assert not result.abstained
    assert not result.answer.startswith('Jawaban parsial:')


@pytest.mark.parametrize('text',[
    'Sensor adalah alat pengukur suhu. Akurasi pengukuran tidak diketahui.',
    'Sensor adalah alat pengukur suhu. Akurasi pengukuran belum diketahui. Sensor dibuat tahun 2020.',
])
def test_repeating_requested_words_without_an_answer_is_not_complete(text):
    result=synthesize('Dalam artikel Sensor, Berapa akurasi pengukuran sensor?',[
        {'chunk_id':'wikipedia:Sensor_0','text':text}],version='v10')
    assert result.abstained


def test_natural_topic_and_hybrid_tail_are_split_consistently():
    q='Tolong jelaskan apa itu inflasi? Sekalian berikan Population, total Indonesia tahun 2020.'
    assert sql_question(q,hybrid=True).startswith('Berikan Population')
    doc=document_question(q,hybrid=True)
    assert 'Population' not in doc
    assert anchor_document_question(doc,['inflasi']).startswith('Dalam artikel inflasi,')


@pytest.mark.parametrize('question',[
    'Menurut artikel Bank, apa fungsi bank dan dari bahasa apa kata bank berasal?',
    'Bisa jelasin apa fungsi bank dan dari bahasa apa kata bank berasal?',
])
def test_topic_wins_over_incidental_word_bahasa(question):
    anchored=anchor_document_question(question,['bahasa','bank'])
    assert anchored.startswith('Dalam artikel bank,')
    assert 'Menurut artikel' not in anchored
