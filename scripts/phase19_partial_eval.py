import json
import sys
from pathlib import Path
from nusalens.agents.synthesizer import synthesize

ROOT=Path(__file__).resolve().parents[1]
VERSION=sys.argv[1] if len(sys.argv)>1 else 'v10'
old=json.loads((ROOT/'reports/raw/38_grounded_v10_holdout_v8.json').read_text(encoding='utf-8'))
old_flags=[]
for row in old['results']['v8']:
    if not row['abstained']:
        continue
    # Old fully reviewed answers are supplied verbatim as evidence for the
    # completeness regression. This is synthesis-only, not fresh retrieval.
    title=row['synthesis_evidence_chunk_ids'][0]
    body=row['answer'].split('Periksa kutipan berikut sebelum memakai jawaban. ',1)[-1]
    body=body.split('Hasil SQL terverifikasi',1)[0]
    chunks=[{'chunk_id':title,'text':body}]
    if row['sql_rows']:
        chunks.append({'chunk_id':'sql_result','text':'Hasil SQL terverifikasi: '+str(row['sql_rows'][0][0])})
    result=synthesize(row['question'],chunks,version=VERSION)
    old_flags.append({'qid':row['qid'],'question':row['question'],'answer':result.answer,'false_partial':result.abstained})
controlled=[]
inventory=json.loads((ROOT/'reports/raw/41_phase19_source_inventory.json').read_text(encoding='utf-8'))[:20]
missing=[
 'berapa nilainya kemarin di kecamatan tempat saya tinggal',
 'siapa petugas yang bertanggung jawab di kantor saya',
 'berapa biaya layanan pada bulan depan di desa saya',
 'berapa nomor registrasi layanan daerah saya tahun 2025',
 'kapan jadwal kunjungan petugas ke rumah saya',
]
for n,source in enumerate(inventory):
    for hybrid in (False,True):
        question=f"Dalam artikel {source['title']}, Apa pengertiannya dan {missing[n%len(missing)]}?"
        chunks=[{'chunk_id':source['chunk_id'],'text':source['text']}]
        if hybrid:
            question+=' Kemudian cantumkan Population, total Indonesia tahun 2020.'
            chunks.append({'chunk_id':'sql_result','text':'Hasil SQL terverifikasi: 274814866.0'})
        result=synthesize(question,chunks,version=VERSION)
        controlled.append({'qid':f'controlled-{n}-{hybrid}','question':question,'chunks':chunks,
                           'answer':result.answer,'abstained':result.abstained,
                           'expected_partial':True,'correct':result.abstained and result.answer.startswith('Jawaban parsial:')})
report={'version':VERSION,'scope':'synthesis only; supplied complete source chunks and deliberately unavailable local/personal facts',
        'old_false_flags':old_flags,'controlled':controlled,
        'summary':{'old_false_flags_remaining':sum(r['false_partial'] for r in old_flags),
                   'old_false_flags_total':len(old_flags),'partial_detected':sum(r['correct'] for r in controlled),
                   'partial_total':len(controlled)}}
(ROOT/('reports/raw/44_public_completeness_v10.json' if VERSION=='v10' else 'reports/raw/51_public_completeness_v11.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report['summary']))
