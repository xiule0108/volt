"""Holdout DC validation with an independent dense angle elimination and SLSQP."""
import json
import copy
import numpy as np
from scipy.optimize import minimize, LinearConstraint
from volt_common import invoke_many

def sample(k):
    rng=np.random.default_rng(89103+k)
    n=3+k%5
    edges=[(i,(i+1)%n) for i in range(n)]+[(0,2),(2,1)]
    m=len(edges)
    C=np.zeros((m,n))
    for h,(i,j) in enumerate(edges):
        C[h,i]=1
        C[h,j]=-1
    x=rng.uniform(.04,.17,m)
    tap=rng.uniform(.96,1.03,m)
    shift=rng.uniform(-.8,.8,m)
    base=100.
    F=(base/x/tap)[:,None]*C
    offset=-np.deg2rad(shift)*base/(x*tap)
    # Two generators share the first bus, with different anchors and bounds.
    at=np.r_[np.arange(n),0]
    G=np.eye(n)[:,at]
    witness=rng.uniform(8,35,n+1)
    shunt=rng.uniform(0,.9,n)
    load=rng.uniform(10,40,n)
    load*=(witness.sum()-sum(shunt))/load.sum()
    inv=np.zeros((n,n))
    inv[1:,1:]=np.linalg.inv((C.T@F)[1:,1:])
    A=F@inv@G
    b=offset-F@inv@(load+shunt+C.T@offset)
    cap=np.abs(A@witness+b)+rng.uniform(1,5,m)
    anchor=rng.uniform(-12,85,n+1)
    hi=witness+rng.uniform(4,45,n+1)
    lo=witness*rng.uniform(.05,.9,n+1)
    if k%7==0:
        lo[-1]=hi[-1]=witness[-1]
    slope=[-17.,0.,1.,84.12][k%4]
    const=rng.uniform(-20,100,n+1)
    ids=(100+8*np.arange(n)).tolist()
    d=dict(version='2',baseMVA=base,
       bus=[[ids[i],3 if i==0 else 1,load[i],0,shunt[i],0,1,1,.4,110,1,1.1,.9] for i in range(n)],
       branch=[[ids[i],ids[j],.01,x[h],0,cap[h],0,0,tap[h],shift[h],1,-360,360] for h,(i,j) in enumerate(edges)],
       gen=[[ids[i],anchor[j],0,80,-80,1,100,1,hi[j],lo[j]] for j,i in enumerate(at)],
       gencost=[[2,0,0,3,0,slope,v] for v in const])
    c=[LinearConstraint(np.ones((1,n+1)),witness.sum(),witness.sum()),LinearConstraint(A,-cap-b,cap-b)]
    def objective(p):
        return np.sum(((p-anchor)/10)**2)/2
    sol=minimize(objective,witness,method='SLSQP',jac=lambda p:(p-anchor)/100,
                 bounds=list(zip(lo,hi)),constraints=c,options={'ftol':1e-13,'maxiter':500})
    assert sol.success,(k,sol.message)
    return d,sol.x,A,b,cap,anchor,slope*sum(witness)+sum(const)


def run():
    samples=[sample(i) for i in range(128)]
    cases=[]
    for i,(d,*_) in enumerate(samples):
        cases.append((2*i,d))
        alt=copy.deepcopy(d)
        for key in ('gen','branch','gencost'):
            alt[key].reverse()
        cases.append((2*i+1,alt))
    ref=None
    for idx,v in invoke_many(cases,'dcopf'):
        k=idx//2
        d,sol,A,b,cap,anchor,cost=samples[k]
        assert v.get('converged') and v['allocation']=='MIN_SQUARED_PG_CHANGE',(idx,v.get('status'))
        x=np.array([p['mw'] for p in v['generators']])
        f=np.array([p['from_mw'] for p in v['branches']])
        if idx%2:
            x=x[::-1]
            f=f[::-1]
        else:ref=x
        e=dict(mw=max(abs(x-sol)),reordered_mw=max(abs(x-ref)),flow=max(abs(A@x+b-f)),
               overload=max(0.,max(abs(f)-cap)),cost=abs(cost-v['cost_per_hour']),
               price=max(abs(np.array(v['prices_per_mwh'])[:,1]-d['gencost'][0][-2])),
               change_mw2=abs(v['change_mw2']-sum((x-anchor)**2)),kkt=v['tie_residual_scaled'])
        passed=bool(e['mw']<.01 and e['reordered_mw']<1e-5 and e['flow']<1e-6 and e['overload']<1e-6
                    and e['cost']<1e-3 and e['price']<1e-3 and e['change_mw2']<1e-6 and e['kkt']<1e-10)
        print(json.dumps(dict(index=idx,solver=v['tie_solver'],passed=passed,**e),allow_nan=False),flush=True)
        assert passed,(idx,e)
    # Moving one bid by a small but nonzero amount must leave the uniform path.
    cases=[]
    for i,delta in enumerate([.01,1e-6,1e-9,1e-12]):
        d=copy.deepcopy(samples[2][0])
        d['gencost'][0][-2]+=delta
        cases.append((i,d))
    for i,v in invoke_many(cases,'dcopf'):
        assert v.get('method')=='INTERIOR_POINT' and v['converged'] and 'allocation' not in v,v.get('status')
        print(json.dumps(dict(index=i,method=v['method'],bid=cases[i][1]['gencost'][0][-2],passed=True)))
if __name__=='__main__':
    if not __debug__:raise SystemExit('assertions required')
    run()
