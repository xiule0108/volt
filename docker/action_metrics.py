"""Project the proof timings from Bazel's concatenated execution-log JSON."""
import hashlib
import json
from pathlib import Path
import sys

data = Path(sys.argv[1]).read_bytes()
text = data.decode()
dec = json.JSONDecoder()
i = 0
actions = []
while i < len(text):
    if text[i].isspace():
        i += 1
        continue
    item, i = dec.raw_decode(text, i)
    if item['mnemonic'] not in ('RattleTheorem','RattleVerdict','RattlePublish'):
        continue
    row = {k:item[k] for k in ('mnemonic','targetLabel','cacheHit','exitCode','runner')}
    row['metrics'] = {k:item['metrics'].get(k) for k in (
        'startTime','executionWallTime','measuredMemoryPeakBytes')}
    row['outputs'] = [{k:o.get(k) for k in ('path','digest')} for o in item['actualOutputs']
                      if not o['path'].endswith(('.o','.antt','.rt')) and (o['path'].endswith(('.theorem','.verdict')) or item['mnemonic']=='RattlePublish')]
    actions.append(row)
print(json.dumps(dict(log_sha256=hashlib.sha256(data).hexdigest(), actions=actions), indent=2))
