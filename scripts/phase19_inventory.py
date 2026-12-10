import json
from pathlib import Path
import psycopg
from nusalens.config import settings
from nusalens.agents.synthesizer import _split_sentences

ROOT = Path(__file__).resolve().parents[1]
used = set()
for path in (ROOT/'eval').glob('*.jsonl'):
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            used.update(json.loads(line).get('evidence_chunk_ids', []))
with psycopg.connect(settings.db_dsn) as conn:
    titles = ['Akuntansi','Ekonomi','Ekonomi makro','Ekonomi mikro','Inflasi','Deflasi','Pengangguran', 'Kemiskinan', 'Urbanisasi','Demografi','Ekspor','Impor','Pajak','Investasi','Perdagangan','Pasar','Uang','Bank','Kredit','Asuransi','Koperasi','Obligasi','Saham','Anggaran','Devisa','Energi','Energi terbarukan','Energi surya','Panel surya','Turbin angin','Listrik','Tegangan listrik','Arus listrik','Hidrologi','Erosi','Sedimentasi','Abrasi','Evaporasi','Kondensasi','Presipitasi','Siklus air','Air tanah','Sungai','Estuari','Lahan basah','Mangrove','Sabana','Stepa','Taiga','Tundra','Biosfer','Atmosfer','Troposfer','Stratosfer','Litosfer','Hidrosfer']
    records=[]
    for title in titles:
        cid='wikipedia:'+title.replace(' ','_')+'_0'
        row=conn.execute('SELECT text FROM chunks WHERE chunk_id=%s',(cid,)).fetchone()
        if row and cid not in used:
            records.append({'title':title,'chunk_id':cid,'text':row[0]})
    (ROOT/'reports/raw/41_phase19_source_inventory.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    for row in records:
        print(json.dumps({'title':row['title'],'lead':' '.join(_split_sentences(row['text'])[:3])},ensure_ascii=False))
    print('query_log rows:',conn.execute('SELECT count(*) FROM query_log').fetchone()[0])
