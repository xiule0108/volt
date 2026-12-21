"""Assemble a minimal private-runner bundle, with no kernel sources or customer inputs."""
from pathlib import Path
import hashlib,shutil,sys
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
dest=Path(sys.argv[1])
dest.mkdir(exist_ok=False,parents=True)
binary=Path(sys.argv[2] if len(sys.argv)>2 else 'out/volt-rc5')
assert sha(binary)=='f20032f8df62d22066e80f1a64b80352046d3ae6909320028246c74b911d3760'
mapping={'evidence/volt':'pkg/volt',str(binary):'pkg/volt5','evidence/actions.json':'pkg/actions.json',
         'validation/fixtures/rc5_actions.json':'pkg/actions5.json',
         'validation/fixtures/rc5_distribution.py':'rc5_distribution.py',
         'validation/native/workflow.yml':'.github/workflows/measure.yml'}
for f in ['volt_pandapower.py','volt_common.py','volt_distribution.py','volt_feeders.py','volt_study.m','volt_min_change.m','volt_check_dispatch.m']:
    mapping['adapters/'+f]='pkg/'+f
for f in ['ledger_cases.py','pp_pairs.py','feeders.py','markets.m','ties.m','scale_control.m','tolerance.py']:
    mapping['validation/'+f]=f
for f in ['docker/requirements.lock','tests/cases/git-blobs.json','tests/fetch_cases.py']:
    mapping[f]=f
for f in ['host.sh','measure.sh','Dockerfile']:
    mapping['validation/native/'+f]='benchmarks/native/'+f
if '--tail' in sys.argv:
    mapping={k:v for k,v in mapping.items() if not v.endswith('.m') and v not in
             ('pp_pairs.py','tolerance.py','tests/cases/git-blobs.json','tests/fetch_cases.py') and not v.startswith('benchmarks/native/')}
    mapping.update({'validation/native/Dockerfile.tail':'benchmarks/native/Dockerfile',
                    'validation/native/tail.sh':'benchmarks/native/measure.sh',
                    'validation/native/tail-host.sh':'benchmarks/native/host.sh','validation/latency.py':'latency.py'})
for src,out in mapping.items():
    p=dest/out
    p.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,p)
    if out in ('pkg/volt','pkg/volt5'):p.chmod(0o755)
(dest/'INPUTS.sha256').write_text(''.join(sha(dest/p)+'  '+p+'\n' for p in sorted(mapping.values())))
