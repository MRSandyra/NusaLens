import hashlib
import json
from pathlib import Path
import psycopg
from nusalens.config import settings
from phase19_prepare import CASES

ROOT=Path(__file__).resolve().parents[1]
out=ROOT/'eval/public_v2_holdout.jsonl'
if out.exists():
    raise RuntimeError('Final holdout is frozen; refusing overwrite')
inventory={r['title']:r for r in json.loads((ROOT/'reports/raw/41_phase19_source_inventory.json').read_text(encoding='utf-8'))}
items=[]
with psycopg.connect(settings.db_dsn) as conn:
    data=conn.execute("SELECT country_name,indicator_name,year,value FROM v_indicator_series WHERE country_name IN ('Indonesia','Vietnam','Thailand','Malaysia','Filipina') AND year BETWEEN 2019 AND 2023 AND value IS NOT NULL ORDER BY indicator_name,country_name,year").fetchall()
    grouped={}
    for country,indicator,year,value in data:
        grouped.setdefault(indicator,[]).append((country,indicator,year,str(value)))
    selected=[values[n % len(values)] for n,(_,values) in enumerate(sorted(grouped.items()))][:40]
    assert len(selected)==40
    for n,(title,request,patterns) in enumerate(CASES):
        for variant in range(3):
            q=(f'Menurut artikel {title}, {request}?' if variant==0 else
               f'Bisa jelasin {request} secara singkat?' if variant==1 else
               f'Mohon jelaskan {request}?')
            expected=None
            if variant==2:
                country,name,year,value=selected[n]
                q+=f' Kemudian cantumkan {name} untuk {country} tahun {year}.'
                expected={'label':f'{name}, {country} {year}','value':value}
            items.append({'qid':f'final-{n+1:02}-{variant}','type':'HYBRID' if variant==2 else 'DOC',
                          'question':q,'evidence_chunk_ids':[inventory[title]['chunk_id']],
                          'required_claims':patterns+([expected['value']] if expected else []),
                          'reference_patterns':patterns,'source_text':inventory[title]['text'],
                          'sql_result':expected,'topic':title})
    for n,(country,name,year,value) in enumerate(selected[20:]):
        items.append({'qid':f'final-sql-{n+1:02}','type':'SQL',
                      'question':f'Saya perlu nilai {name} {country} untuk tahun {year}.',
                      'evidence_chunk_ids':[],'required_claims':[value],
                      'sql_result':{'label':f'{name}, {country} {year}','value':value}})
for n,item in enumerate(map(json.loads,(ROOT/'eval/public_v1_holdout.jsonl').read_text(encoding='utf-8').splitlines())):
    if item['type']=='ABSTAIN':
        item['qid']='final-'+item['qid']
        items.append(item)
out.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in items),encoding='utf-8')
meta={'questions':len(items),'topics':len(CASES),'unique_sql_indicators':len(selected),
      'sql_countries':sorted({r[0] for r in selected}),'sql_years':sorted({r[2] for r in selected}),
      'dataset_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),
      'origin':'New authored phrasings on development topics, not user-collected and not topic-disjoint. Out-of-scope cases are reused safety regressions.',
      'criteria':{'fact_coverage_min':0.8,'route_accuracy_min':0.95,'false_partial_rate_max':0.1,
                  'silent_incomplete_max':0,'sql_accuracy':1.0,'abstain_recall':1.0}}
(ROOT/'eval/public_v2_holdout.meta.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf-8')
print(json.dumps(meta))
