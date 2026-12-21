"""Stage public synthetic test inputs and a checked kernel in a fresh directory."""
import hashlib,json,shutil,sys
from pathlib import Path
base=Path(__file__).resolve().parent
root=base.parents[1]
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def manifest():
    files={k:base/k for k in ('native_pairs.py','pypsa.txt')}
    files.update({'benchmarks/native/'+k:base/k for k in ('Dockerfile','host.sh','measure.sh')})
    files.update({k:root/'validation'/k for k in ('models.py','storage_cases.py','mcp_cases.py')})
    files.update({'adapters/'+k:root/'adapters'/k for k in ('volt_common.py','volt_pypsa.py','volt_replay.py','volt_storage.py','volt_mcp.py')})
    files.update({'study/examples/'+k:root/'study/examples'/k for k in ('market.json','substation.json')})
    files['actions.json']=root/'evidence/actions.json'
    files['.github/workflows/measure.yml']=root/'validation/native/workflow.yml'
    return files
def published():
    return next(t['outputs'][0]['digest']['hash'] for t in json.loads((root/'evidence/actions.json').read_text())['actions'] if t['targetLabel']=='//:volt_proved' and t['mnemonic']=='RattlePublish' and t['exitCode']==0)
if __name__=='__main__':
    dest,kernel=map(Path,sys.argv[1:])
    if sha(kernel)!=published():raise SystemExit('Proof build digest mismatch')
    dest.mkdir(parents=True,exist_ok=False)
    files=manifest()
    files['adapters/volt']=kernel
    for name,src in files.items():
        p=dest/name
        p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,p)
    (dest/'adapters/volt').chmod(0o755)
    (dest/'INPUTS.sha256').write_text(''.join(sha(files[name])+'  '+name+'\n' for name in sorted(files)))
