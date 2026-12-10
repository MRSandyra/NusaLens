import json
from pathlib import Path
from nusalens.agents.query_parts import anchor_document_question
from nusalens.agents.synthesizer import synthesize

ROOT=Path(__file__).resolve().parents[1]
report=json.loads((ROOT/'reports/raw/42_public_v1_v9.json').read_text(encoding='utf-8'))
dataset={r['qid']:r for r in map(json.loads,(ROOT/'eval/public_v1_holdout.jsonl').read_text(encoding='utf-8').splitlines())}
rows=[]
for row in report['results']['v9']:
    item=dataset[row['qid']]
    if item['type'] not in {'DOC','HYBRID'}:
        continue
    q=anchor_document_question(row['question'],[item['topic']])
    result=synthesize(q,row['synthesis_input_chunks'],version='v10')
    rows.append({'qid':row['qid'],'question':row['question'],'answer':result.answer,'abstained':result.abstained,
                 'citations':result.citations,'source_chunks':row['synthesis_input_chunks']})
out=ROOT/'reports/raw/43_public_v1_development_replay_v10.json'
out.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
print('development replay:',len(rows),'partial:',sum(r['abstained'] for r in rows))
for row in rows:
    if row['abstained']:
        print(row['qid'],row['answer'].split('Periksa kutipan')[0])
