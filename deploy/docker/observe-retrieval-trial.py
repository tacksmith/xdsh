"""Read-only, bounded summary for the explicitly scoped September 16 trial."""
import json
import sqlite3
import sys
from pathlib import Path

turn_id = sys.argv[1] if len(sys.argv) > 1 else 'ecc1616d'
db = sqlite3.connect('file:/state/telegram/delivery/ledger.sqlite3?mode=ro', uri=True)
status, started, updated = db.execute(
    'select status,started_at,updated_at from turns where id=?', (turn_id,),
).fetchone()
ended = updated if status != 'running' else float('inf')
path = Path(next((arg.removeprefix('--log=') for arg in sys.argv if arg.startswith('--log=')),
                 '/state/dsh-home/sessions/--workspace--/'
                 'telegram-chat-5862909965--xdsh-reset-11/session.jsonl'))
assert path.is_relative_to('/state/dsh-home/sessions') and path.name == 'session.jsonl'
rows = [row for line in path.read_text().splitlines()
        if started * 1000 <= (row := json.loads(line)).get('time', 0) <= ended * 1000]
calls = {}
repeated_results = 0
first_text = None
for row in rows:
    data = row.get('data', {})
    if row.get('type') == 'assistant/chunk':
        chunk = data.get('chunk', {})
        if chunk.get('type') == 'text-delta' and chunk.get('text') and first_text is None:
            first_text = row.get('time')
    if row.get('type') == 'tool/call':
        calls.setdefault(data['callId'], dict(name=data['name'], arguments=data.get('arguments'),
                                              start=row['time']))
    if row.get('type') == 'tool/result':
        for block in data.get('message', {}).get('content', []):
            call = calls.get(block.get('toolCallId'))
            if call is not None:
                if 'end' in call:
                    repeated_results += 1
                    continue
                text = '\n'.join(item.get('text', '') for item in block.get('content', [])
                                 if isinstance(item, dict))
                call.update(end=row['time'], seconds=(row['time']-call['start'])/1000,
                            error=block.get('isError'), chars=len(text), preview=text[:240])
brief = '--brief' in sys.argv
call_rows = list(calls.values())
turn_rows = db.execute('select status,started_at,updated_at,partial_text '
                       'from turns where id=?', (turn_id,)).fetchall()
if brief:
    turn_rows = [(*row[:3], row[3][-1800:]) for row in turn_rows]
print(json.dumps({'first_text_ms': first_text, 'call_count': len(call_rows),
                  'repeated_result_records': repeated_results,
                  'error_count': sum(bool(row.get('error')) for row in call_rows),
                  'calls': call_rows[-3:] if brief else call_rows,
                  'turn': turn_rows,
                  'delivery': db.execute('select kind,status,created_at,updated_at '
                                         'from outbox where turn_id=? order by position',
                                         (turn_id,)).fetchall()}, ensure_ascii=False))
