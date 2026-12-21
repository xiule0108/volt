function ties()
  more off;
  cd(getenv('MP_ROOT')); install_matpower(1,0,0); addpath(getenv('VOLT_PACKAGE'));
  assert(strcmp(mpver(),'8.1'));
  opt=mpoption('verbose',0,'out.all',0,'opf.dc.solver','MIPS','mips.feastol',1e-10,...
    'mips.gradtol',1e-10,'mips.comptol',1e-10,'mips.costtol',1e-10,'mips.max_it',150,'opf.violation',1e-8);
  old=fullfile(getenv('VOLT_PACKAGE'),'volt5');
  c=loadcase(fullfile(getenv('CASES'),'case1354pegase.m'));
  assert(all(c.gen(:,8)>0) && all(c.gencost(:,5)==0) && all(c.gencost(:,6)==1));
  % A balanced Latin square for raw MIPS, old VOLT, common-rule MIPS, new VOLT.
  order=[1 2 4 3; 2 3 1 4; 3 4 2 1; 4 1 3 2];
  for j=-1:11
    which_order=order(mod(j,4)+1,:);
    ns=zeros(1,4);
    for op=which_order
      t=tic();
      switch op
        case 1, a=rundcopf(c,opt);
        case 2, [vo,o]=volt_study(c,'dcopf',old);
        case 3, q=volt_min_change(c,opt);
        case 4, [v,b]=volt_study(c,'dcopf');
      end
      ns(op)=round(toc(t)*1e9);
    end
    assert(a.success && vo.converged && v.converged);
    assert(isequal(a.gen(:,1),c.gen(:,1)) && isequal(b.gen(:,1),a.gen(:,1)));
    s=struct('task','pair','index',j,'order',which_order,'ns',ns);
    s.original_gap_mw=max(abs(a.gen(:,2)-o.gen(:,2)));
    [s.raw_gap_mw,k]=max(abs(a.gen(:,2)-b.gen(:,2)));
    s.worst=[k,c.gen(k,1),a.gen(k,2),o.gen(k,2),b.gen(k,2),q.pg(k)];
    s.policy_gap_mw=max(abs(q.pg-b.gen(:,2)));
    s.policy_flow_mw=max(abs(q.flow-b.branch(:,14)));
    s.cost_error=max(abs([q.primary_cost-a.f,b.f-a.f,o.f-a.f]));
    s.price_error=max(abs(a.bus(:,14)-b.bus(:,14)));
    s.move2=[sum((a.gen(:,2)-c.gen(:,2)).^2),sum((o.gen(:,2)-c.gen(:,2)).^2),q.change_mw2,v.change_mw2];
    s.kkt=[v.primal_pu v.stationarity_scaled v.complementarity_scaled v.tie_residual_scaled];
    s.method=v.tie_solver;s.factor=q.factor;s.attempts=q.attempts;
    s.passed=s.policy_gap_mw<.01 && s.policy_flow_mw<.01 && s.cost_error<.001 && s.price_error<.001 && max(s.kkt)<1e-10;
    if j==0
      s.pg=[c.gen(:,1) c.gen(:,2) a.gen(:,2) o.gen(:,2) q.pg b.gen(:,2) c.gen(:,10) c.gen(:,9)];
      s.flow=[c.branch(:,1:2) q.flow b.branch(:,14) c.branch(:,6)];
      s.price=[a.bus(:,1) a.bus(:,14) b.bus(:,14)];
      ref=a; orig=b;
    end
    emit(s);
  end
  % Distinguish changes to the solver path from changes to the physics.
  for tol=[1e-6 1e-8 1e-9 1e-10]
    try
      alt=mpoption(opt,'mips.feastol',tol,'mips.gradtol',tol,'mips.comptol',tol,'mips.costtol',tol);
      a=rundcopf(c,alt);
      r=struct('task','sensitivity','tol',tol,'success',logical(a.success));
      if a.success
        r.cost_error=abs(a.f-ref.f);r.gap_mw=max(abs(ref.gen(:,2)-a.gen(:,2)));
        r.iterations=a.raw.output.iterations;
        r.bus4231=a.gen(a.gen(:,1)==4231,2);
      end
      emit(r);
    catch err
      emit(struct('task','sensitivity','tol',tol,'success',false,'detail',err.message));
    end
  end
  % Preservation check on a supplied feasible dispatch. Never timed as a new solve.
  d=c;d.gen(:,2)=ref.gen(:,2);[v,b]=volt_study(d,'dcopf');
  emit(struct('task','issued_plan','mw',max(abs(b.gen(:,2)-ref.gen(:,2))),...
       'cost',abs(b.f-ref.f),'price',max(abs(b.bus(:,14)-ref.bus(:,14))),'balance',v.balance_check_pu));
  [check,clean]=volt_check_dispatch(d);
  assert(check.accepted && max(abs(clean.gen(:,2)-d.gen(:,2)))<1e-6);
  check.task='audit'; check.test='as_issued';emit(check);
  % Change one unit, then make an equal-total but out-of-range swap.
  for scenario=1:2
    x=d;
    if scenario==1
      x.gen(1,2)=x.gen(1,2)+1;
      tag='extra_mw';
    else
      [~,k]=min(x.gen(:,9)-x.gen(:,2));assert(k~=1);
      inc=x.gen(k,9)+10-x.gen(k,2);
      x.gen(k,2)=x.gen(k,2)+inc;
      x.gen(1,2)=x.gen(1,2)-inc;
      tag='same_total_bounds';
    end
    before=x.gen;
    [check,fix]=volt_check_dispatch(x);
    assert(~check.accepted && isequal(x.gen,before));
    if scenario==1, assert(abs(check.net_imbalance_mw-1)<1e-6); end
    if scenario==2, assert(any(check.violating_rows==k) && abs(check.net_imbalance_mw)<1e-6); end
    check.task='audit';check.test=tag;
    check.net_change=sum(x.gen(:,2)-d.gen(:,2));
    check.projected_balance=fix.volt.balance_check_pu;
    emit(check);
  end
  for label={'reverse','low','high','anchor','case2869pegase','case9241pegase'}
    name=label{1};
    try
      d=c;
      switch name
        case 'reverse', d.gen=flipud(c.gen);d.gencost=flipud(c.gencost);
        case 'low', d.bus(:,3)=c.bus(:,3)*.99;
        case 'high', d.bus(:,3)=c.bus(:,3)*1.01;
        case 'anchor',d.gen(:,2)=.5*(c.gen(:,9)+c.gen(:,10));
        otherwise, d=loadcase(fullfile(getenv('CASES'),[name '.m']));
      end
      t=tic();q=volt_min_change(d,opt);mp_ns=round(toc(t)*1e9);
      t=tic();[v,b]=volt_study(d,'dcopf');v_ns=round(toc(t)*1e9);
      assert(v.converged);
      r=struct('task','holdout','name',name,'generators',size(d.gen,1),'mp_ns',mp_ns,'volt_ns',v_ns);
      r.mw=max(abs(b.gen(:,2)-q.pg));r.flow=max(abs(b.branch(:,14)-q.flow));
      r.cost=abs(b.f-q.primary_cost);r.price=max(abs(b.bus(:,14)-q.common_bid));r.tie_solver=v.tie_solver;r.factor=q.factor;r.attempts=q.attempts;
      r.balance=v.balance_check_pu;r.tie_residual=v.tie_residual_scaled;
      r.passed=r.mw<.01 && r.flow<.01 && r.cost<.001 && r.price<.001 && r.balance<1e-8 && r.tie_residual<1e-10;
      if strcmp(name,'reverse')
        r.order_mw=max(abs(flipud(b.gen(:,2))-orig.gen(:,2)));
        r.passed=r.passed && r.order_mw<1e-6;
      end
      emit(r);
    catch err
      emit(struct('task','holdout','name',name,'passed',false,'detail',err.message(1:min(240,end))));
    end
  end
  emit(struct('task','complete'));
end
function emit(s)
  fprintf('ROW %s\n',jsonencode(s)); fflush(stdout);
end
