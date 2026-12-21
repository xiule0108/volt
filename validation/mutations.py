"""Compile real negative controls in a separate package. Keep production sources read-only."""
from pathlib import Path
import json,shutil,subprocess,tempfile,sys,re,os
out=Path('evidence/mutations');out.mkdir(exist_ok=True)
ledger=json.loads(Path('study/examples/substation.json').read_text())
wire=(json.dumps(ledger)+'\nload_p,load_q,source_p\n1,1,1\n.9,.9,1\n').encode()
base=subprocess.run(['evidence/volt','inspect-series','-'],input=wire,capture_output=True,check=True).stdout
cases=[
('equality','main.rt','p.abs() < tolerance','p.abs() <= tolerance','proof'),
('duplicate','verified.rt','next+=1;','next+=0;','proof'),
('scale','verified.rt','MaybeNan::new(x)*MaybeNan::new(factor)','MaybeNan::new(x)+MaybeNan::new(factor)','proof'),
('missing','cli.rt','ids.push(index);','if index!=0 { ids.push(index); }','SCENARIO_ORDER'),
('repeat','cli.rt','ids.push(index);','ids.push(0);','SCENARIO_ORDER'),
('orientation','ledger.rt','&[f,t,z.re,z.im','&[t,f,z.re,z.im','DEVICE_ORIENTATION'),
('wrong_index','verified.rt','let j=g.lines.to[k];','let j=g.lines.from[k];','proof'),
('wrong_row','verified.rt','let j=g.lines.to[k];','let j=g.lines.to[0];','proof'),
('empty','verified.rt','Some((i,j))','None','proof'),
('swapped','verified.rt','Some((i,j))','Some((j,i))','proof'),
('bypass','cli.rt','let (i,j)=crate::verified::terminals(g,k).ok_or("DEVICE_ENDPOINTS")?;', 'let (i,_j)=crate::verified::terminals(g,k).ok_or("DEVICE_ENDPOINTS")?; let j=i;', 'DEVICE_ENDPOINTS'),
('wrong_output','cli.rt',',kf,kt,mf,mt).unwrap();',',kf,kf,mf,mt).unwrap();','external')]
for name,file,old,new,expect in cases:
    if len(sys.argv)>1 and name not in sys.argv[1:]:continue
    with tempfile.TemporaryDirectory(dir='.',prefix='neg_') as folder:
        d=Path(folder)
        for sub in ('src','proofs','specs'):shutil.copytree(sub,d/sub)
        shutil.copy('BUILD.bazel',d/'BUILD.bazel')
        p=d/'src'/file;s=p.read_text();assert s.count(old)==1,(name,s.count(old))
        p.write_text(s.replace(old,new))
        proc=subprocess.run(['bazel','build','//'+d.name+':volt_proved'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        log=proc.stdout.decode(errors='replace')
        (out/(name+'.log')).write_text(log)
        r=dict(name=name,old=old,new=new,expect=expect,build=proc.returncode)
        if proc.returncode:
            r['goals']=[s[:180] for s in log.splitlines() if ('goal' in s.lower() or '-returns' in s or 'invariant' in s.lower()) and len(s)<500][:8]
            r['passed']=expect=='proof' and bool(r['goals'])
        else:
            x=subprocess.run(['bazel-bin/'+d.name+'/volt_proved','inspect-series','-'],input=wire,capture_output=True)
            r['runtime']=x.returncode
            if x.returncode:
                r['detail']=x.stderr.decode().strip()
                r['passed']=expect in r['detail']
            else:
                a=json.loads(x.stdout);b=json.loads(base)
                r['delta_ka']=max(abs(q['to_ka']-z['to_ka']) for y,v in zip(a,b) for q,z in zip(y['equipment'],v['equipment']))
                r['passed']=expect=='external' and r['delta_ka']>1e-6
        print(json.dumps(r),flush=True)
