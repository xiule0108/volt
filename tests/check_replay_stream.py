"""Check that proof and regular builds process complete, corrupt and partial frames identically."""
import subprocess,sys,struct,json,hashlib,math
from pathlib import Path
def pack(apparent=40.,nu=24,audit=False,g=0.0):
    grid={'baseMVA':100.,'bus':[[1,3,0,0,0,0,1,1,0,110,1,1.05,.95],
        [2,1,35,2,0,0,1,1,0,110,1,1.05,.95]],
        'branch':[[1,2,1/121,10/121,0,apparent,0,0,0,0,1,-360,360]],
        'gen':[[1,35,0,100,-100,1.,100,1,100,0]]}
    raw=json.dumps(grid,allow_nan=False).encode()
    header=struct.pack('<4sIII',b'VR01',len(raw),nu,audit)
    rows=b''.join(struct.pack('<11d',0,0,.35,0,1,35+10*math.sin(i*.35),2,0,0,1,apparent) for i in range(nu))
    return header+raw+struct.pack('<d',g)+rows
def frame(b):return struct.pack('<I',len(b))+b
def run(exe,payload):
    x=subprocess.run([exe,'replay-stream'],input=payload,capture_output=True,timeout=90)
    return x.returncode,x.stdout,x.stderr
def compare(data,code=0):
    x=run(sys.argv[1],data)
    y=run(sys.argv[2],data)
    assert x==y and x[0]==code and not x[2],(x[0],y[0],x[2][:120])
    lines=x[1].splitlines()
    assert lines[0]==b'VR01'
    print(json.dumps(dict(code=code,requests=len(lines)-1,bytes=len(x[1]),sha256=hashlib.sha256(x[1]).hexdigest())))
    return [json.loads(r) for r in lines[1:]]
if __name__=='__main__':
    assert __debug__
    data=[pack(),pack(g=.000121),pack(g=.000121,audit=True),pack(apparent=60),pack(nu=8760),
          pack()[:-1],pack(nu=0),pack()[:-8]+struct.pack('<d',math.nan),pack()]
    rows=compare(b''.join(map(frame,data)))
    assert len(rows)==9 and rows[0]==rows[8] and rows[0]!=rows[1]
    for x,r in zip(rows[1],rows[2],strict=True):
        assert x==[r['min_vm'],r['max_loading'],r['safe'],[v['id'] for v in r['violations'] if v['code']=='THERMAL_MVA']]
        assert r['converged'] and len(r['voltage'])==2
    assert len(rows[4])==8760 and any(x[3] for x in rows[0]) and not any(x[3] for x in rows[3])
    assert [r['error'] for r in rows[5:8]]==['REPLAY_SHAPE','REPLAY_HEADER','REPLAY_NONFINITE']
    for tail in [struct.pack('<I',0),struct.pack('<I',67108865),frame(pack())[:-2]]:
        assert compare(frame(pack())+tail,2)==[rows[0]]
