function s = volt_min_change(c,opt)
%VOLT_MIN_CHANGE Independent MATPOWER oracle for equal linear DC bids.
% Re-solve from original PG. Keep the numerical objective and duals of the
% quadratic selection problem separate from the common physical energy bid.
% Scope is a standard, connected MATPOWER DC case without extension blocks.
  if nargin<2, opt=mpoption('verbose',0,'out.all',0,'opf.dc.solver','MIPS',...
       'mips.feastol',1e-10,'mips.gradtol',1e-10,'mips.comptol',1e-10,'mips.costtol',1e-10); end
  live=c.gen(:,8)>0;
  assert(size(c.gencost,1)==size(c.gen,1) && any(live));
  bids=c.gencost(live,:);
  assert(all(bids(:,1)==2) && all(bids(:,4)==size(bids,2)-4));
  assert((size(bids,2)==7 && all(bids(:,5)==0)) || size(bids,2)==6);
  slope=bids(1,end-1);
  assert(all(bids(:,end-1)==slope) && isfinite(slope));
  for k={'A','N','userfcn','dcline','reserves','softlims'}
    assert(~isfield(c,k{1}) || isempty(c.(k{1})));
  end
  n=size(c.gen,1);
  t=c;
  % A positive rescaling preserves the exact minimizer. Retry only when
  % the host rejects convergence. All attempts use the caller's tolerances.
  factors=[1 .1 10 .01 100 .001 1000];
  for i=1:numel(factors)
    w=factors(i)/c.baseMVA^2;
    t.gencost=[repmat([2 0 0 3 .5*w],n,1) -w*c.gen(:,2) zeros(n,1)];
    r=rundcopf(t,opt);
    if r.success, break; end
  end
  if ~r.success, error('volt:reference','MATPOWER quadratic selection failed to converge'); end
  assert(isequal(r.gen(:,1),c.gen(:,1)) && isequal(r.bus(:,1),c.bus(:,1)));
  s.pg=r.gen(:,2);
  s.flow=r.branch(:,14);
  s.change_mw2=sum((s.pg(live)-c.gen(live,2)).^2);
  s.primary_cost=sum(slope*s.pg(live)+bids(:,end));
  s.common_bid=slope;
  s.attempts=i;
  s.factor=factors(i);
end
