"""One private VR01 subprocess per caller. Reuse topology only, never solved data."""
import contextlib, hashlib, json, os, selectors, struct, subprocess, threading, time
import numpy as np
import pandas as pd
import volt_pypsa as api
from volt_common import BINARY, _parse

MAX = 64 << 20
UNITS = b"VR01|line-to-line kV|MW|Mvar|MVA|ohm|S|pu|v=.95:1.05|100MVA"
TABLES = ("buses","lines","generators","storage_units","loads")

def fingerprint(n):
    h=hashlib.sha256(UNITS)
    for tab in TABLES:
        t=getattr(n,tab)
        if not t.index.is_unique:raise ValueError(tab+" duplicate ID")
        h.update(repr((tab,tuple(t.columns),tuple(map(str,t.dtypes)),tuple(t.index))).encode())
        # Read the immutable, model-defining columns. Overrides are read again
        # for every snapshot. Float hex preserves subnormal and signed-zero changes.
        for col in t.columns:
            a=t[col].to_numpy()
            h.update(a.tobytes() if a.dtype.kind in "biuf" else repr(tuple(a)).encode())
    for tab in ("links","transformers","stores","shunt_impedances","processes"):
        if len(getattr(n,tab,())): raise ValueError("unsupported "+tab)
    if not n.snapshots.is_unique or isinstance(n.snapshots,pd.MultiIndex) or getattr(n,"has_scenarios",False):
        raise ValueError("expected unique deterministic snapshots")
    return h.hexdigest()

class Replay:
    def __init__(self,binary=BINARY,*,command=None,timeout=180,max_bytes=MAX):
        self.command=command or [str(binary),"replay-stream"]
        self.timeout=timeout
        self.cap=min(max_bytes,MAX)
        self.proc=None
        self.stats=[]
        self.cache={}
        self.lock=threading.RLock()
    def __enter__(self):self.start();return self
    def __exit__(self,*args):self.close()
    def close(self):
        with self.lock:
            p,self.proc=self.proc,None
            if p is not None:
                p.stdin.close()
                try:p.wait(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.wait()
                p.stdout.close()
    def exchange(self,frame):
        p=self.proc
        if p is None or p.poll() is not None: raise BrokenPipeError("reconnect VOLT")
        deadline=time.monotonic()+self.timeout
        out=bytearray()
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout,selectors.EVENT_READ)
            pending=memoryview(frame)
            if pending:sel.register(p.stdin,selectors.EVENT_WRITE)
            while True:
                events=sel.select(max(0,deadline-time.monotonic()))
                if not events or time.monotonic()>=deadline:raise TimeoutError("VOLT stream deadline")
                for key,_ in events:
                    if key.fileobj is p.stdin:
                        wrote=os.write(key.fd,pending[:65536])
                        if not wrote:raise BrokenPipeError("VOLT write")
                        pending=pending[wrote:]
                        if not pending:sel.unregister(p.stdin)
                    else:
                        data=os.read(key.fd,65536)
                        if not data:raise BrokenPipeError("truncated VOLT reply")
                        out.extend(data)
                        if len(out)>MAX*2:raise ValueError("reply size")
                        if b'\n' in data:
                            if pending or not out.endswith(b'\n') or out.count(10)!=1:raise ValueError("bad reply frame")
                            return bytes(out[:-1])
    def start(self):
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:return
            self.close()
            self.proc=subprocess.Popen(self.command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0)
            try:
                for f in (self.proc.stdin,self.proc.stdout):os.set_blocking(f.fileno(),False)
                if self.exchange(b"")!=b"VR01":raise RuntimeError("VOLT protocol")
            except BaseException:self.close();raise
    def run(self,n,audit=False):
        with self.lock:
            start=time.perf_counter()
            key=fingerprint(n)
            hit=key in self.cache
            if not hit:
                g,u=api.from_pypsa(n,n.snapshots[0],schedule=True,voltage_limits=(.95,1.05))
                for row in g["bus"]:row[4]=0.
                self.cache={key:(g,u,json.dumps(g,separators=(',',':'),allow_nan=False).encode())}
            template=self.cache[key]
            stride=8*(5*len(n.buses)+len(n.lines))
            batch=min(65536,(self.cap-16-len(template[2])-8*len(n.lines))//stride)
            if audit:batch=min(batch,max(1,MAX//(2048+128*len(n.buses)+256*len(n.lines))))
            if batch<1:raise ValueError("network exceeds single-frame capacity")
            ans=[];seconds=0.;sent=received=count=0
            for i in range(0,len(n.snapshots),batch):
                times=n.snapshots[i:i+batch]
                b=_pack(n,times,template,audit)
                if len(b)>self.cap:raise ValueError("frame size")
                t=time.perf_counter()
                try:
                    raw=self.exchange(struct.pack("<I",len(b))+b)
                    r=_parse(raw)
                except BaseException:self.close();raise
                seconds+=time.perf_counter()-t;count+=1;sent+=len(b);received+=len(raw)
                if isinstance(r,dict):
                    bus=r.get("bus",0); k=r.get("step")
                    raise ArithmeticError((times[k] if k is not None else "network",n.buses.index[bus-1] if 0<bus<=len(n.buses) else None,r))
                if len(r)!=len(times):raise ArithmeticError("snapshot count")
                ans.extend(r)
            if audit:result=ans
            else:
                names=n.lines.index.tolist()
                vm,loading,safe,events=zip(*ans)
                if any(not 1<=i<=len(names) for group in events for i in group):raise ArithmeticError("line index")
                ids=['|'.join(sorted(names[k-1] for k in group)) for group in events]
                result=pd.DataFrame(dict(min_vm=vm,max_loading=loading,limit_pass=safe,line_ids=ids),index=n.snapshots)
            self.stats.append(dict(grid=key,reused=hit,frames=count,bytes_in=sent,bytes_out=received,
                                   roundtrip_s=seconds,total_s=time.perf_counter()-start))
            return result

def _pack(n,times,template,audit):
    nt,nb,nl=len(times),len(n.buses),len(n.lines)
    if not (nt and nb and nl):raise ValueError("empty replay")
    grid,units,raw=template
    frame=np.zeros((nt,5*nb+nl),dtype='<f8')
    bus=frame[:,:5*nb].reshape(nt,nb,5)
    lookup={name:j for j,name in enumerate(n.buses.index)}
    g=n.lines.g.to_numpy()
    if np.any(g):
        base_kv=n.buses.v_nom.to_numpy()[[lookup[i] for i in n.lines.bus0]]
        g=(g*base_kv*base_kv)/grid['baseMVA']
    if not np.isfinite(g).all(): raise ValueError('线路电导超出数值范围')
    if not all(isinstance(x,str) and x and '|' not in x for x in n.lines.index):
        raise ValueError("线路编号需要非空字符串，分隔符为 |")
    # Read one matrix per attribute. Use static entries only for columns
    # without overrides, never for missing values in time series.
    def attr(tab,col,required=False):
        table=getattr(n,tab)
        vec=getattr(n,tab+'_t').get(col)
        if not len(table): return np.empty((nt,0))
        if vec is None or not len(vec.columns):
            if required: raise ValueError(f'{tab}.{col} 需要各设备调度结果')
            vals=table[col].to_numpy(dtype=float)
            v=np.broadcast_to(vals,(nt,len(table)))
        else:
            if not vec.columns.is_unique or not vec.index.is_unique:
                raise ValueError(f'{tab}.{col} 重复时间或设备')
            idx=vec.columns.get_indexer(table.index)
            if required and (idx<0).any(): raise ValueError(f'{tab}.{col} 缺少设备 {table.index[idx<0][0]}')
            arr=(vec if vec.index.equals(times) else vec.reindex(times)).to_numpy(dtype=float,na_value=np.nan)
            if (idx<0).any() and required: raise ValueError(tab+' incomplete dispatch')
            if vec.columns.equals(table.index): v=arr
            elif (idx>=0).all(): v=arr[:,idx]
            else:
                v=np.broadcast_to(table[col].to_numpy(dtype=float),(nt,len(table))).copy()
                v[:,idx>=0]=arr[:,idx[idx>=0]]
        if not np.isfinite(v).all():
            i,j=np.argwhere(~np.isfinite(v))[0]
            raise ValueError(f'{times[i]} {tab}[{table.index[j]}].{col} 非有限数值')
        return v
    bus[:,:,4]=attr('buses','v_mag_pu_set')
    if (bus[:,:,4]<=0).any(): raise ValueError('v_mag_pu_set 必须为正')
    for tab,sign in [('loads',1),('storage_units',-1),('generators',-1)]:
        table=getattr(n,tab)
        if not len(table):continue
        p=attr(tab,'p_set' if tab=='loads' else 'p',tab!='loads')
        q=attr(tab,'q_set')
        regulated=set(units) if tab=='generators' else set()
        for j,(key,name) in enumerate(zip(table.index,table.bus)):
            k=lookup[name]
            if key in regulated:
                bus[:,k,2]+=p[:,j]/grid['baseMVA']
                bus[:,k,3]+=q[:,j]/grid['baseMVA']
            else:
                bus[:,k,0]+=sign*p[:,j]
                bus[:,k,1]+=sign*q[:,j]
    # Match the baseline's scheduled generator bound and cost validation,
    # even though costs do not enter the power-flow equations.
    active=n.generators.index.isin(units)
    lo=attr('generators','p_min_pu')*n.generators.p_nom.to_numpy()
    hi=attr('generators','p_max_pu')*n.generators.p_nom.to_numpy()
    if not (np.isfinite(hi).all() and np.isfinite(lo).all()) or (hi[:,active]<lo[:,active]).any():
        raise ValueError('发电机上下界无效')
    attr('generators','marginal_cost')
    attr('generators','marginal_cost_quadratic')
    ratings=frame[:,5*nb:]
    ratings[:]=attr('lines','s_max_pu')*n.lines.s_nom.to_numpy()
    if (ratings<=0).any():
        i,j=np.argwhere(ratings<=0)[0]
        raise ValueError(f'{times[i]} lines[{n.lines.index[j]}] 额定容量须为正')
    if not np.isfinite(frame).all():raise ValueError('回放矩阵超出数值范围')
    return struct.pack('<4sIII',b'VR01',len(raw),nt,int(audit))+raw+np.asarray(g,dtype='<f8').tobytes()+frame.tobytes()
