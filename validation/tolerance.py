"""Reproduce the four-bus .92 load perturbation at independent stopping thresholds."""
from ledger_cases import native, compare
from volt_pandapower import pandapower_study
import volt_feeders
import pandapower.networks as nw
import json
n=nw.simple_four_bus_system()
n.load['scaling']*=.84+.01*8
n.line.loc[n.line.index[0],'length_km']*=1+.0001*8
pipe=volt_feeders._pipe
for ptol in (1e-9,1e-10,1e-12):
    native(n,ptol)
    for vtol in (1e-9,1e-10,1e-12):
        def hooked(args,data):
            args[args.index('--tol')+1]=str(vtol)
            return pipe(args,data)
        volt_feeders._pipe=hooked
        try:
            v=pandapower_study(n)
        finally:
            volt_feeders._pipe=pipe
        assert v['mode']=='DIRECT_FEEDER_VOLT_PF'
        print(json.dumps(dict(pp_mva=ptol,volt_pu=vtol,pp_iterations=int(n._ppc['iterations']),
            residual=v['max_mismatch_pu'],**compare(n)),allow_nan=False),flush=True)
