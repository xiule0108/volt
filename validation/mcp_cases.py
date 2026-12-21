"""Private throw-away catalog and a blinded select / correct / restore test."""
import asyncio,os,json,random,secrets,sys,shutil,hashlib,traceback
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
root=Path('out/mcp-fixtures').resolve()
out=Path('evidence/mcp');out.mkdir(exist_ok=True)
root.mkdir(exist_ok=True)
server=Path('adapters/volt_mcp.py').resolve()
binary=str(Path(os.getenv('VOLT_STUDY','validation/mac-kernel.sh')).resolve())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def create():
    for p in Path('study/examples').glob('*.json'):shutil.copy(p,root/p.name)
    for i in range(1,5):
        d=json.loads((root/'market.json').read_text())
        rng=random.Random(secrets.randbits(128))
        nodes=rng.sample(range(210,390),5);lines=rng.sample(range(430,600),5);loads=rng.sample(range(700,912),5)
        j=rng.randrange(5)
        d['nodes']=[d['nodes'][0]]+[[n,110,.95,1.05,31.5] for n in nodes]
        d['generators']=[[11,101,1,115,0,1,0,200,-100,100,0,200,0]]
        d['lines']=[[i,101,n,8,.04,.35,0,.16 if k==j else .38,1,1] for k,(i,n) in enumerate(zip(lines,nodes))]
        d['loads']=[[i,n,36 if k==j else 18,1] for k,(i,n) in enumerate(zip(loads,nodes))]
        rng.shuffle(d['lines']);rng.shuffle(d['loads'])
        (root/f'case{i}.json').write_text(json.dumps(d))
        (root.parent/f'holdout{i}.json').write_text(json.dumps([lines[j],loads[j]]))
    q=json.loads((root/'market.json').read_text())
    q['lines'][0][7]=0
    (root/'missing.json').write_text(json.dumps(q))
    shutil.copy(root/'market.json',root/'stale.json')
    if not (root/'link.json').is_symlink():(root/'link.json').symlink_to(root/'market.json')
def write(name,r):
    (out/(name+'.json')).write_text(json.dumps(r,ensure_ascii=False,indent=1,allow_nan=False))
async def main(mode):
    if mode=='script':create()
    params=StdioServerParameters(command=sys.executable,args=['-B',str(server)],env={'VOLT_CASES':str(root),'VOLT_STUDY':binary,'PATH':os.environ['PATH'],'HOME':os.environ['HOME']})
    async with stdio_client(params) as (read,send):
        async with ClientSession(read,send) as client:
            await client.initialize()
            log=[]
            async def call(tool,expected='',**kwargs):
                r=await client.call_tool(tool,kwargs)
                txt=r.content[0].text
                if expected:
                    assert r.isError and expected in txt,(tool,txt[:200])
                    log.append([tool,expected])
                    return
                if r.isError:raise AssertionError((tool,txt[:400]))
                log.append([tool,'ok'])
                return r.structuredContent if r.structuredContent is not None else json.loads(txt)
            if mode=='script':
                tools=sorted(t.name for t in (await client.list_tools()).tools)
                for path in ['../market.json','/tmp/grid.json','link.json','other.json']:
                    await call('open_scenario','CASE_OUTSIDE_CATALOG',case=path)
                def make(s,version=0):return dict(scenario=s['scenario'],version=version)
                base=await call('open_scenario',case='market.json')
                x=make(base)
                for args,err in [([41,'MW',1.],'UNIT_REQUIRED'),([999,'kA',.25],'UNKNOWN_DEVICE'),([41,'kA',-1.],'VALUE_RANGE')]:
                    await call('edit_device',err,**x,table='lines',device_id=args[0],field='limit_ka',value=args[2],unit=args[1])
                a=await call('run_scenario',**x)
                y=await call('run_scenario',**x,operation='series',load_factors=[.5 if i%2 else 1 for i in range(8760)],count=3)
                assert y['steps']==8760 and y['violations']>0 and y['failures']==0
                await call('edit_device',**x,table='lines',device_id=41,field='limit_ka',value=.32,unit='kA')
                await call('run_scenario','STALE_MODEL',**x)
                b=await call('run_scenario',**make(base,1));assert b['violations']<a['violations']
                await call('undo_edit',**make(base,1))
                c=await call('run_scenario',**make(base,2));assert c['events']==a['events']
                gen=await call('edit_device',**make(base,2),table='generators',device_id=22,field='max_mw',value=90,unit='MW')
                price=await call('run_scenario',**make(base,3),operation='dcopf')
                assert abs(price['report']['cost_per_hour']-18000)<.001
                await call('close_scenario',scenario=x['scenario'])
                await call('run_scenario','UNKNOWN_SCENARIO',**x)
                stale=await call('open_scenario',case='stale.json')
                with (root/'stale.json').open('ab') as f:f.write(b' ')
                await call('run_scenario','STALE_MODEL',**make(stale))
                missing=await call('open_scenario',case='missing.json')
                report=await call('run_scenario',**make(missing));assert report['limit_status']=='INCOMPLETE'
                station=await call('open_scenario',case='substation.json')
                await call('edit_device',**make(station),table='switches',device_id=61,field='closed',value=0,unit='bool')
                island=await call('run_scenario',**make(station,1));assert island['failures']==1
                await call('undo_edit',**make(station,1))
                await call('edit_device',**make(station,2),table='trafo',device_id=41,field='sn_mva',value=11,unit='MVA')
                transformer=await call('run_scenario',**make(station,3));assert not transformer['failures']
                write('script',dict(tools=tools,calls=log,year=y,base=a,changed=b,restored=c,missing=report,island=island,gen=gen,trafo=transformer))
                print(len(log),len(tools),y['violations'],flush=True)
                return
            choices=json.loads(sys.argv[2]) if mode=='verify' else []
            rows=[]
            for i in range(1,5):
                case=f'case{i}.json';before=sha(root/case)
                token=(await call('open_scenario',case=case))['scenario']
                arg=dict(scenario=token,version=0)
                obs=await call('run_scenario',**arg)
                if mode=='observe':
                    lines=(await call('device_rows',**arg,table='lines'))['rows']
                    loads=(await call('device_rows',**arg,table='loads'))['rows']
                    a=dict(case=case,hash=before,events=obs['events'],lines=[[r['id'],r['buses'][1]] for r in lines],
                           loads=[[r['id'],r['buses'][0],r['p_mw']] for r in loads])
                    print(json.dumps(a));rows.append(a)
                else:
                    old=json.loads((out/'observe.json').read_text())[i-1]
                    assert before==old['hash'] and old['events']==obs['events']
                    line,load,mw=choices[i-1]
                    edit=await call('edit_device',**arg,table='loads',device_id=load,field='p_mw',unit='MW',value=mw)
                    after=await call('run_scenario',scenario=token,version=1)
                    await call('undo_edit',scenario=token,version=1)
                    restore=await call('run_scenario',scenario=token,version=2)
                    truth=json.loads((root.parent/f'holdout{i}.json').read_text())
                    ok=truth==[line,load] and edit['old']*.75<=mw<=edit['old'] and after['limit_status']=='PASS'
                    restored=restore['events']==obs['events'] and before==sha(root/case)
                    print(i,ok,restored);rows.append(dict(case=case,choice=[line,load,mw],oracle=truth,edit=edit,correct=ok,restored=restored,after=after))
                    shutil.copy(root/case,out/case)
                await call('close_scenario',scenario=token)
            write(mode,rows)
asyncio.run(main(sys.argv[1]))
