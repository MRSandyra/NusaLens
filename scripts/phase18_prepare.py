import hashlib
import json
import sys
from pathlib import Path
import psycopg
from nusalens.config import settings

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ('Danau', 'Apa itu danau dan dari sumber apa airnya berasal?', ['Danau adalah cekungan besar yang digenangi air tawar atau asin dan dikelilingi daratan.', 'Air danau berasal dari mata air, air tanah, air sungai, dan air hujan.']),
    ('Gravitasi', 'Apa yang saling tarik-menarik karena gravitasi dan bagaimana efeknya jika jarak objek semakin jauh?', ['Hal yang memiliki massa atau energi saling tarik-menarik.', 'Efek gravitasi semakin melemah ketika jarak objek semakin jauh.']),
    ('Kromosom', 'Apa itu kromosom dan apa nama protein pengemas pada eukariota?', ['Kromosom adalah molekul DNA panjang yang mengandung sebagian atau seluruh materi genetik organisme.', 'Protein pengemas pada kebanyakan kromosom eukariota disebut histon.']),
    ('Kapasitor', 'Untuk apa kapasitor digunakan dan bagaimana bahan penyusunnya?', ['Kapasitor menyimpan muatan listrik.', 'Kapasitor terdiri dari dua penghantar yang dipisahkan isolator dielektrik.']),
    ('Arkeologi', 'Apa yang dipelajari arkeologi dan apa teknik penelitian khasnya?', ['Arkeologi mempelajari kebudayaan manusia masa lalu melalui data bendawi.', 'Teknik khas arkeologi adalah penggalian atau ekskavasi.']),
    ('Psikologi', 'Apa yang dipelajari psikologi dan apa sebutan orang yang melakukan praktiknya?', ['Psikologi mempelajari perilaku, fungsi mental, dan proses mental manusia melalui prosedur ilmiah.', 'Praktisi psikologi disebut psikolog.']),
    ('Geologi', 'Apa yang dipelajari geologi dan apa sebutan orang yang mempelajarinya?', ['Geologi mempelajari Bumi dan segala isinya.', 'Orang yang mempelajari geologi disebut geolog.']),
]

def main():
    final = '--final' in sys.argv
    cases = [
        ('Resistor', 'Untuk apa resistor dirancang dan apa karakteristik utamanya?', ['Resistor mengatur tegangan dan arus listrik.', 'Karakteristik utama resistor adalah resistansi dan daya listrik yang dapat dihantarkan.']),
        ('Transformator', 'Apa itu transformator dan apa saja jenis transformator?', ['Transformator mengubah energi listrik menjadi bentuk energi listrik lainnya.', 'Jenisnya meliputi penaik tegangan, penurun tegangan, pengukuran, dan elektronik.']),
        ('Republik', 'Dari mana pemerintahan republik berasal dan dari bahasa apa istilah republik berasal?', ['Pemerintahan republik berasal dari rakyat, bukan keturunan bangsawan.', 'Istilah republik berasal dari bahasa Latin res publica.']),
        ('Monarki', 'Apa arti monos dan archein dalam asal kata monarki dan apa itu monarki?', ['Monos berarti satu dan archein berarti raja.', 'Monarki adalah pemerintahan yang dipimpin penguasa monarki.']),
        ('Antropologi', 'Apa yang dipelajari antropologi dan apa dua konsep penting dalam kajiannya?', ['Antropologi mempelajari manusia.', 'Dua konsep pentingnya adalah Holistik dan Komparatif.']),
    ] if final else CASES
    out = ROOT / ('eval/grounded_v10_holdout.jsonl' if final else 'eval/grounded_v9_holdout.jsonl')
    if out.exists():
        raise RuntimeError('Holdout already frozen; refusing to overwrite')
    used = set()
    for path in (ROOT / 'eval').glob('*.jsonl'):
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.strip():
                used.update(json.loads(line).get('evidence_chunk_ids', []))
    items = []
    with psycopg.connect(settings.db_dsn, connect_timeout=5) as conn:
        value = str(conn.execute("SELECT value FROM v_indicator_series WHERE country_name='Indonesia' AND indicator_name='Population, total' AND year=2020 LIMIT 1").fetchone()[0])
        for n, (title, question, claims) in enumerate(cases, 1):
            cid = 'wikipedia:' + title.replace(' ', '_') + '_0'
            assert cid not in used
            assert conn.execute('SELECT 1 FROM chunks WHERE chunk_id=%s', (cid,)).fetchone()
            for hybrid in (False, True):
                row = {'qid': f'{"v10" if final else "v9"}-{"hybrid" if hybrid else "doc"}-{n:03}', 'type': 'HYBRID' if hybrid else 'DOC', 'question': f'Dalam artikel {title}, {question}', 'evidence_chunk_ids': [cid], 'required_claims': list(claims)}
                if hybrid:
                    row['question'] += ' Lalu berikan Population, total Indonesia tahun 2020.'
                    row['required_claims'].append('Nilai Population, total Indonesia 2020 adalah ' + value + '.')
                    row['sql_result'] = {'label': 'Population, total, Indonesia 2020', 'value': value}
                items.append(row)
    out.write_text(''.join(json.dumps(x, ensure_ascii=False)+'\n' for x in items), encoding='utf-8')
    print(json.dumps({'frozen_questions': len(items), 'claims': sum(len(x['required_claims']) for x in items), 'sha256': hashlib.sha256(out.read_bytes()).hexdigest()}))

if __name__ == '__main__':
    main()
