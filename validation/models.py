"""Network constructors copied verbatim from the saved test scripts."""
import pypsa, pandas as pd, numpy as np
def network(nh,store):
    n=pypsa.Network()
    n.set_snapshots(pd.date_range("2025-01-01",periods=nh,freq="h"))
    n.add("Carrier","AC")
    n.add("Bus","source",v_nom=110,carrier="AC")
    n.add("Bus","load",v_nom=110,carrier="AC")
    n.add("Line","crossing",bus0="source",bus1="load",x=10,r=1,s_nom=40)
    n.add("Generator","cheap",bus="source",p_nom=100,marginal_cost=200,control="Slack")
    n.add("Generator","local",bus="load",p_nom=100,marginal_cost=500,control="PV")
    h=np.arange(nh)
    series=45+15*np.cos(2*np.pi*h/24)+1.5*np.sin(2*np.pi*h/(24*365))
    n.add("Load","city",bus="load",p_set=series)
    if store:
        n.add("StorageUnit","battery",bus="load",p_nom=10,max_hours=2,state_of_charge_initial=10,
              efficiency_store=.95,efficiency_dispatch=.95,cyclic_state_of_charge=False)
    return n

def grid(hours,storage=False):
    n=pypsa.Network()
    n.set_snapshots(pd.date_range("2025-06-01",periods=hours,freq="h"))
    n.add("Carrier","AC")
    nodes=["b%d"%i for i in range(100)]
    n.add("Bus",nodes,carrier="AC",v_nom=110)
    n.add("Line",["l%d"%i for i in range(1,100)],bus0=nodes[0],bus1=nodes[1:],
          r=1.,x=10.,s_nom=40.)
    n.add("Generator","plant",bus=nodes[0],p_nom=6000.,control="Slack",marginal_cost=200.)
    n.add("Generator",["g%d"%i for i in range(1,100)],bus=nodes[1:],control="PV",
          p_nom=80.,marginal_cost=np.arange(99)*.2+460.)
    h=np.arange(hours)[:,None]
    idx=np.arange(99)[None,:]
    loads=47.217+13.2*np.cos(2*np.pi*(h+.07*idx)/24)+.041*idx
    n.add("Load",["d%d"%i for i in range(1,100)],bus=nodes[1:],p_set=loads)
    wind=.48+.35*np.sin(.27*h+.2*idx[:,:15])
    n.add("Generator",["w%d"%i for i in range(1,16)],bus=nodes[1:16],control="PQ",
          p_nom=15.,p_max_pu=wind,marginal_cost=0.)
    if storage:
        n.add("StorageUnit",["s%d"%i for i in range(1,11)],bus=nodes[1:11],
              p_nom=8.,max_hours=2,state_of_charge_initial=8.,efficiency_store=.94,
              efficiency_dispatch=.94,cyclic_state_of_charge=False)
    return n
