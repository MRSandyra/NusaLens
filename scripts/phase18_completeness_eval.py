import json
from pathlib import Path
import psycopg
from nusalens.agents.synthesizer import synthesize
from nusalens.config import settings

ROOT = Path(__file__).resolve().parents[1]

def main():
    old = json.loads((ROOT/'reports/raw/34_grounded_v8_holdout_v7.json').read_text(encoding='utf-8'))
    regressions = []
    with psycopg.connect(settings.db_dsn, connect_timeout=5) as conn:
        for row in old['results']['v7']:
            if all(row['review']['claim_present_and_supported']):
                continue
            chunks = [{'chunk_id': cid, 'text': text} for cid, text in conn.execute('SELECT chunk_id,text FROM chunks WHERE chunk_id=ANY(%s)', (row['retrieved_chunk_ids'],)).fetchall()]
            order = {cid: n for n,cid in enumerate(row['retrieved_chunk_ids'])}
            chunks.sort(key=lambda c: order[c['chunk_id']])
            if row['sql_rows']:
                chunks.append({'chunk_id':'sql_result', 'text':'Hasil SQL terverifikasi: '+str(row['sql_rows'][0][0])})
            result = synthesize(row['question'], chunks, version='v8')
            regressions.append({'qid': row['qid'], 'question': row['question'], 'required_claims':row['required_claims'], 'answer':result.answer, 'abstained':result.abstained, 'citations':result.citations})
    challenges = []
    for n, (title, text, question) in enumerate([
        ('Sensor','Sensor adalah perangkat pendeteksi suhu.', 'Apa itu sensor dan berapa akurasi pengukurannya?'),
        ('Pompa','Pompa digunakan untuk memindahkan cairan.', 'Untuk apa pompa digunakan dan siapa penemunya?'),
        ('Baterai','Baterai menyimpan energi kimia.', 'Apa yang disimpan baterai dan kapan baterai pertama dibuat?'),
        ('Prisma','Prisma membiaskan cahaya.', 'Apa fungsi prisma dan berapa indeks biasnya?'),
        ('Terumbu','Terumbu merupakan struktur di laut.', 'Apa itu terumbu dan berapa luasnya pada tahun 2025?'),
        ('Turbin','Turbin mengubah energi aliran menjadi putaran.', 'Apa fungsi turbin dan di kota mana pabrik pertamanya?'),
        ('Danau','Danau adalah cekungan berisi air.', 'Apa itu danau dan berapa kandungan arseniknya?'),
        ('Geologi','Geologi mempelajari Bumi.', 'Apa yang dipelajari geologi dan berapa biaya kuliahnya?'),
    ], 1):
        for hybrid in (False,True):
            chunks=[{'chunk_id':f'wikipedia:{title}_0','text':text}]
            q=f'Dalam artikel {title}, {question}'
            if hybrid:
                q+=' Lalu berikan Population, total Indonesia tahun 2020.'
                chunks.append({'chunk_id':'sql_result','text':'Hasil SQL terverifikasi: 273523621'})
            result=synthesize(q,chunks,version='v8')
            challenges.append({'qid':f'partial-{n}-{"hybrid" if hybrid else "doc"}', 'question':q,'chunks':chunks,'answer':result.answer,'partial_expected':True,'partial_detected': result.abstained and result.answer.startswith('Jawaban parsial:')})
    artifact={'synthesizer':'v8','scope':'stored retrieval regression plus controlled incomplete-evidence synthesis; not end-to-end retrieval', 'regressions':regressions,'new_incomplete_evidence_cases':challenges,'partial_detection':{'detected':sum(r['partial_detected'] for r in challenges),'total':len(challenges)}}
    out=ROOT/'reports/raw/39_completeness_v8_final.json'
    out.write_text(json.dumps(artifact,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps(artifact,ensure_ascii=False))

if __name__=='__main__':
    main()
