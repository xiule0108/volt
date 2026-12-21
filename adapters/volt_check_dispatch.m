function [check, candidate] = volt_check_dispatch(c)
%VOLT_CHECK_DISPATCH Check a supplied schedule in gen(:,2), original row order.
% For connected, lossless DC grids with uniform linear bids. Candidate is a
% separate closest feasible schedule. The supplied case remains unchanged.
  assert(isstruct(c) && isfinite(c.baseMVA) && c.baseMVA>0);
  for field={'A','N','userfcn','dcline','reserves','softlims'}
    assert(~isfield(c,field{1}) || isempty(c.(field{1})));
  end
  on=c.gen(:,8)>0;
  assert(any(on) && all(isfinite(c.gen(:,2))) && size(c.gencost,1)==size(c.gen,1));
  bids=c.gencost(on,:);
  assert(all(bids(:,1)==2) && all(bids(:,4)==size(bids,2)-4));
  assert((size(bids,2)==7 && all(bids(:,5)==0)) || size(bids,2)==6);
  assert(all(bids(:,end-1)==bids(1,end-1)));
  [v,candidate]=volt_study(c,'dcopf');
  if ~v.converged || ~strcmp(v.allocation,'MIN_SQUARED_PG_CHANGE')
    error('volt:dispatch','A verified feasible projection is required');
  end
  pg=c.gen(:,2);
  change=candidate.gen(:,2)-pg;
  change(~on)=-pg(~on);
  [delta,k]=max(abs(change));
  check=struct('maximum_change_mw',delta,'row',k,'bus',c.gen(k,1),'proposed_change_mw',change(k));
  check.net_imbalance_mw=sum(pg(on))-sum(c.bus(:,3)+c.bus(:,5));
  check.violating_rows=find((on & (pg>c.gen(:,9)+1e-6 | pg<c.gen(:,10)-1e-6)) | (~on & abs(pg)>1e-6));
  check.violating_buses=c.gen(check.violating_rows,1);
  check.generator_violation_mw=max([0;pg(on)-c.gen(on,9);c.gen(on,10)-pg(on);abs(pg(~on))]);
  [ok,g]=ismember(c.gen(on,1),c.bus(:,1));assert(all(ok));
  [ok,i]=ismember(c.branch(:,1),c.bus(:,1));assert(all(ok));
  [ok,j]=ismember(c.branch(:,2),c.bus(:,1));assert(all(ok));
  n=size(c.bus,1);
  r=c.bus(:,3)+c.bus(:,5)-accumarray(g,pg(on),[n,1]);
  f=candidate.branch(:,14);
  r=r+accumarray(i,f,[n,1])-accumarray(j,f,[n,1]);
  check.supplied_balance_pu=max(abs(r))/c.baseMVA;
  check.supplied_cost=sum(bids(:,end-1).*pg(on)+bids(:,end));
  check.projected_cost=candidate.f;
  check.accepted=delta<1e-6 && abs(check.net_imbalance_mw)<1e-6 && check.generator_violation_mw<1e-6 && check.supplied_balance_pu<1e-8;
  candidate.gen(~on,2)=0;
end
