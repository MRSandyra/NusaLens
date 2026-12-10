import json
from pathlib import Path
import psycopg
from nusalens.config import settings

root = Path(__file__).resolve().parents[1]
used = set()
for path in (root / 'eval').glob('*.jsonl'):
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            row = json.loads(line)
            used.update(row.get('evidence_chunk_ids', []))
titles = ['Danau', 'Gravitasi', 'Enzim', 'Antibodi', 'Kromosom', 'Galaksi', 'Asteroid',
          'Satelit', 'Konduktor', 'Isolator', 'Kapasitor', 'Resistor', 'Transformator',
          'Demokrasi', 'Republik', 'Monarki', 'Antropologi', 'Arkeologi', 'Psikologi', 'Geologi']
with psycopg.connect(settings.db_dsn, connect_timeout=5) as conn:
    for title in titles:
        cid = 'wikipedia:' + title.replace(' ', '_') + '_0'
        row = conn.execute('SELECT text FROM chunks WHERE chunk_id = %s', (cid,)).fetchone()
        if row and cid not in used:
            print(json.dumps({'title': title, 'chunk_id': cid, 'text': row[0]}, ensure_ascii=False))
