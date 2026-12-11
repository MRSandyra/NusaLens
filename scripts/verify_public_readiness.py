"""Recompute public release evidence; missing staging evidence keeps the gate closed."""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def normalized(value):
    return re.sub(r'\s+',' ',value).casefold().strip()


def summarize(version='v11'):
    if version == 'v12':
        import runpy
        return runpy.run_path(str(ROOT/'scripts/verify_v12_readiness.py'))['summarize']()
    dataset_path=ROOT/'eval/public_v2_holdout.jsonl'
    meta=json.loads((ROOT/'eval/public_v2_holdout.meta.json').read_text(encoding='utf-8'))
    if hashlib.sha256(dataset_path.read_bytes()).hexdigest()!=meta['dataset_sha256']:
        raise ValueError('Final dataset differs from frozen hash')
    dataset={row['qid']:row for row in map(json.loads,dataset_path.read_text(encoding='utf-8').splitlines())}
    raw_path=ROOT/('reports/raw/50_public_v2_v11_full.json' if version=='v11' else 'reports/raw/45_public_v2_v10.json')
    raw=json.loads(raw_path.read_text(encoding='utf-8'))
    rows=raw['results'][version]
    if len(rows)!=len(dataset) or {r['qid'] for r in rows}!=set(dataset):
        raise ValueError(f'Final benchmark incomplete: {len(rows)}/{len(dataset)}')
    reviewed=[]
    for row in rows:
        item=dataset[row['qid']]
        # These source-linked phrase checks are a lower-bound coverage metric,
        # not an independent semantic judge or proof of factual correctness.
        actual_source=normalized(' '.join(c['text'] for c in row.get('synthesis_input_chunks',[])))
        answer=normalized(row['answer'])
        flags=[]
        for pattern in item.get('reference_patterns',[]):
            alternatives=[normalized(value) for value in pattern.split('|')]
            flags.append(any(part in answer and part in actual_source for part in alternatives))
        if item.get('sql_result'):
            flags.append(row['sql_result_correct'] is True and item['sql_result']['value'] in row['answer'])
        reviewed.append({'qid':row['qid'],'type':item['type'],'checks':flags,
                         'complete_reference_coverage':all(flags) if flags else None,
                         'abstained':row['abstained'],'route_correct':row['route_correct'],
                         'gold_retrieved':row['gold_chunk_retrieved'],
                         'expected_topic_cited':bool(set(item['evidence_chunk_ids']) & set(row.get('synthesis_evidence_chunk_ids',[]))),
                         'sql_correct':row['sql_result_correct']})
    factual=[r for r in reviewed if r['checks']]
    docs=[r for r in reviewed if r['type'] in {'DOC','HYBRID'}]
    complete_docs=[r for r in docs if r['complete_reference_coverage']]
    sql=[r for r in reviewed if r['sql_correct'] is not None]
    abstain=[r for r in reviewed if r['type']=='ABSTAIN']
    phrase_total=sum(len(r['checks']) for r in factual)
    phrase_supported=sum(sum(r['checks']) for r in factual)
    false_flags=sum(r['abstained'] for r in complete_docs)
    silent=sum(not r['complete_reference_coverage'] and not r['abstained'] for r in docs)
    partial=json.loads((ROOT/('reports/raw/51_public_completeness_v11.json' if version=='v11' else 'reports/raw/44_public_completeness_v10.json')).read_text(encoding='utf-8'))
    detected=sum(r['correct'] is True for r in partial['controlled'])
    criteria={
        'expected_document_topic_cited_100_percent':all(r['expected_topic_cited'] for r in docs),
        'reference_phrase_coverage_at_least_80_percent':phrase_supported/phrase_total>=0.8,
        'routing_at_least_95_percent':sum(r['route_correct'] for r in reviewed)/len(reviewed)>=0.95,
        'false_partial_rate_at_most_10_percent':false_flags/max(1,len(complete_docs))<=0.1,
        'no_silent_reference_omissions':silent==0,
        'sql_accuracy_100_percent':all(r['sql_correct'] for r in sql),
        'out_of_scope_recall_100_percent':all(r['abstained'] and r['route_correct'] for r in abstain),
        'controlled_missing_evidence_disclosed':detected==len(partial['controlled']),
        'old_false_flags_resolved':not any(r['false_partial'] for r in partial['old_false_flags']),
    }
    result={
        'candidate':version,'raw_run':str(raw_path.relative_to(ROOT)), 'dataset':str(dataset_path.relative_to(ROOT)), 'dataset_sha256':meta['dataset_sha256'],
        'questions':len(rows),'topics':meta['topics'],'sql_countries':meta['sql_countries'],'sql_years':meta['sql_years'],
        'reference_phrase_coverage':{'supported':phrase_supported,'total':phrase_total,'rate':phrase_supported/phrase_total},
        'route_correct':sum(r['route_correct'] for r in reviewed),
        'document_gold_recall':{'correct':sum(r['gold_retrieved'] for r in docs),'total':len(docs)},
        'sql_correct':{'correct':sum(r['sql_correct'] for r in sql),'total':len(sql)},
        'complete_reference_answers':len(complete_docs),'document_answers':len(docs),
        'false_partial_flags':false_flags,'false_partial_rate':false_flags/max(1,len(complete_docs)),
        'silent_reference_omissions':silent,
        'out_of_scope':{'correct':sum(r['abstained'] and r['route_correct'] for r in abstain),'total':len(abstain)},
        'controlled_partial_detection':{'correct':detected,'total':len(partial['controlled'])},
        'measured_criteria':criteria,'measured_gate':'PASS' if all(criteria.values()) else 'NOT_MET',
        'public_production_gate':'NOT_MET',
        'pending_public_evidence':['staging domain and HTTPS/external access verification',
                                   'target-host load/soak and dependency recovery',
                                   'backup restore, rollback and monitoring verification',
                                   'representative actual-user validation and semantic completeness review'],
        'metric_limits':meta['origin']+' Phrase checks do not establish semantic correctness or absence of all unsupported claims.',
        'per_item':reviewed,
    }
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-public-ready',action='store_true')
    parser.add_argument('--out',type=Path)
    parser.add_argument('--version',choices=['v10','v11','v12'],default='v12')
    args=parser.parse_args()
    result=summarize(args.version)
    if args.out:
        args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='per_item'},ensure_ascii=False,indent=2))
    return 1 if args.require_public_ready and result['public_production_gate']!='PASS' else 0


if __name__=='__main__':
    raise SystemExit(main())
