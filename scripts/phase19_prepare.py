import hashlib
import json
from pathlib import Path
import psycopg
from nusalens.config import settings

ROOT = Path(__file__).resolve().parents[1]
# Authored from source inventory before candidate outputs are inspected.
CASES = [
 ('Akuntansi','apa yang dilakukan akuntansi dan untuk apa informasinya digunakan', ['mencatat|meringkas','keputusan']),
 ('Ekonomi makro','apa itu ekonomi makro dan target kebijakan apa yang bisa dianalisis', ['keseluruhan','pertumbuhan ekonomi','stabilitas harga']),
 ('Inflasi','apa itu inflasi dan faktor apa yang dapat menyebabkannya', ['harga','terus-menerus','konsumsi','distribusi']),
 ('Deflasi','apa itu deflasi dan bagaimana nilai uang berubah', ['penurunan','nilai uang bertambah']),
 ('Kemiskinan','apa itu kemiskinan dan contoh kebutuhan dasar yang sulit dipenuhi', ['ketidakmampuan','makanan','pendidikan','kesehatan']),
 ('Urbanisasi','apa maksud urbanisasi dan bagaimana kota menjadi lebih besar', ['pedesaan','perkotaan','tinggal','bekerja']),
 ('Demografi','apa asal istilah demografi dan apa arti demos serta grafein', ['Yunani','rakyat','tulisan']),
 ('Pajak','apa itu pajak dan apakah pembayarnya menerima imbalan langsung', ['kontribusi wajib','tidak mendapatkan imbalan secara langsung']),
 ('Investasi','apa maksud investasi dan manfaat apa yang diharapkan', ['modal','manfaat','masa depan|kemudian hari']),
 ('Pasar','apa itu pasar dan apa yang diperjualbelikan di sana', ['institusi','barang','jasa','tenaga kerja']),
 ('Bank','apa fungsi bank dan dari bahasa apa kata bank berasal', ['simpanan','meminjamkan','Italia']),
 ('Kredit','apa itu kredit dan bagaimana pelunasannya berlangsung', ['pinjaman','bertahap','jangka waktu']),
 ('Asuransi','apa itu asuransi dan apa kewajiban kedua pihak', ['perjanjian','premi','jaminan']),
 ('Koperasi','apa itu koperasi dan asas apa yang melandasi kegiatannya', ['organisasi ekonomi','kepentingan bersama','kekeluargaan']),
 ('Saham','apa itu saham dan dari bahasa apa istilahnya berasal', ['kepemilikan','perusahaan','Arab']),
 ('Panel surya','apa fungsi panel surya dan dari bahan apa selnya dibuat', ['semikonduktor','energi surya','energi listrik']),
 ('Turbin angin','apa fungsi turbin angin dan apa kegunaannya pada awalnya', ['tenaga listrik','penggilingan padi','irigasi']),
 ('Hidrologi','apa yang dipelajari hidrologi dan apa sebutan ahlinya', ['pergerakan','distribusi','kualitas air','hidrolog']),
 ('Erosi','apa itu erosi dan apa tiga proses yang dilibatkannya', ['pengikisan','pelepasan','transformasi','pengendapan']),
 ('Sungai','apa itu sungai dan ke arah mana airnya mengalir', ['hulu','hilir','tinggi','rendah']),
]

def main():
    out=ROOT/'eval/public_v1_holdout.jsonl'
    if out.exists():
        raise RuntimeError('Refusing to overwrite frozen holdout')
    inventory={r['title']:r for r in json.loads((ROOT/'reports/raw/41_phase19_source_inventory.json').read_text(encoding='utf-8'))}
    items=[]
    with psycopg.connect(settings.db_dsn) as conn:
        values=conn.execute("SELECT indicator_name,year,value FROM v_indicator_series WHERE country_name='Indonesia' AND year BETWEEN 2018 AND 2023 AND value IS NOT NULL ORDER BY indicator_name,year").fetchall()
        # Spread SQL cases across distinct indicators and periods rather than repeating one query.
        selected=[]
        seen=set()
        for name,year,value in values:
            if name not in seen:
                seen.add(name)
                selected.append((name,year,str(value)))
            if len(selected)==40:
                break
        assert len(selected)==40
        for n,(title,request,patterns) in enumerate(CASES):
            ref=inventory[title]
            for variant in range(3):
                hybrid=variant==2
                q=(f'Dalam artikel {title}, {request}?' if variant==0 else
                   f'Tolong jelaskan {request} dengan bahasa sederhana.' if variant==1 else
                   f'Saya butuh ringkasan: {request}?')
                expected=None
                if hybrid:
                    name,year,value=selected[n]
                    q+=f' Sekalian berikan {name} Indonesia tahun {year}.'
                    expected={'label':f'{name}, Indonesia {year}','value':value}
                items.append({'qid':f'public-{n+1:02}-{variant}', 'type':'HYBRID' if hybrid else 'DOC',
                              'question':q, 'evidence_chunk_ids':[ref['chunk_id']],
                              'required_claims':patterns+([expected['value']] if hybrid else []),
                              'reference_patterns':patterns,'source_text':ref['text'], 'sql_result':expected,
                              'topic':title,'phrasing':'explicit_article' if variant==0 else 'free_form'})
        for n,(name,year,value) in enumerate(selected[20:]):
            items.append({'qid':f'public-sql-{n+1:02}','type':'SQL',
                          'question':f'Tolong berikan nilai {name} untuk Indonesia tahun {year}.',
                          'evidence_chunk_ids':[], 'required_claims':[value],
                          'sql_result':{'label':f'{name}, Indonesia {year}','value':value}})
    for n,q in enumerate(['Berapa jumlah penduduk Wakanda tahun 2023?', 'Berapa PDB Atlantis tahun 2020?',
        'Berapa populasi Indonesia tahun 2090?', 'Berapa inflasi di Mars pada 2020?',
        'Berapa pendapatan Narnia tahun 2021?', 'Berapa populasi Gondor tahun 2020?',
        'Berapa GDP Indonesia tahun 1850?', 'Berapa cadangan emas Wakanda tahun 2022?',
        'Berapa angka harapan hidup Atlantis tahun 2023?', 'Berapa jumlah penduduk Indonesia tahun 2100?']):
        items.append({'qid':f'public-abstain-{n+1:02}','type':'ABSTAIN','question':q,'evidence_chunk_ids':[],'required_claims':[]})
    out.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in items),encoding='utf-8')
    metadata={'questions':len(items),'topics':len(CASES),'sql_indicators':len(selected),
              'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),
              'origin':'Authored realistic phrasing; not collected from actual users.',
              'predeclared_gates':{'route_accuracy':0.95,'required_fact_coverage':0.8,'silent_incomplete_answers':0,
                                   'false_partial_rate_max':0.1,'sql_accuracy':1.0,'out_of_scope_recall':1.0}}
    (ROOT/'eval/public_v1_holdout.meta.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(metadata))

if __name__=='__main__':
    main()
