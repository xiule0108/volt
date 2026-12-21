function markets()
  more off;
  pkgdir=getenv('VOLT_PACKAGE');
  cd(getenv('MP_ROOT')); install_matpower(1,0,0); addpath(pkgdir);
  assert(strcmp(which('volt_study'),fullfile(pkgdir,'volt_study.m')));
  emit(struct('task','env','version',mpver(),'octave',version()));
  assert(strcmp(mpver(),'8.1'));
  opt=mpoption('verbose',0,'out.all',0,'pf.alg','NR','pf.tol',1e-8,'pf.nr.max_it',30,...
    'pf.enforce_q_lims',0,'opf.ac.solver','MIPS','opf.dc.solver','MIPS','mips.feastol',1e-8,...
    'mips.gradtol',1e-8,'mips.comptol',1e-8,'mips.costtol',1e-8,'mips.max_it',150,'opf.violation',1e-8);
  opt=mpoption(opt,'mips.feastol',1e-10,'mips.gradtol',1e-10,'mips.comptol',1e-10,'mips.costtol',1e-10);
  try
    m=loadcase(fullfile(getenv('CASES'),'case9.m'));
    for mode={'solve','opf','dcopf','n1'}
      setenv('VOLT_FILE_IO','1');base=adapter(m,mode{1});
      setenv('VOLT_FILE_IO','0');probe=adapter(m,mode{1});
      if ~isequaln(base,probe),error('transport changed output');end
    end
    emit(struct('task','pipe','passed',true));
  catch e
    setenv('VOLT_FILE_IO','1');emit(struct('task','pipe','passed',false,'detail',e.message));
  end
  for tag={'case9','case9_limit','case118','case1354pegase'}
    name=tag{1}; base=strrep(name,'_limit','');
    c=loadcase(fullfile(getenv('CASES'),[base '.m']));
    if strcmp(name,'case9_limit'), c.branch(1,6)=65; end
    for model={'dcopf','opf'}
      op=model{1};
      try
        for j=0:4
          [a,b,ta,tb]=pair(c,op,opt,j);
          s=diffs(a,b,op); s.name=name;s.op=op;s.index=j;
          s.task='market';s.original_ns=ta;s.volt_ns=tb;
          s.first='matpower';if mod(j,2),s.first='volt';end
          s.kkt=[b.volt.primal_pu,b.volt.stationarity_scaled,b.volt.complementarity_scaled];
          s.span=max(b.bus(:,14))-min(b.bus(:,14));
          if j==0
            s.pg=[a.gen(:,1:2) b.gen(:,2)];s.lmp=[a.bus(:,1) a.bus(:,14) b.bus(:,14)];
            if strcmp(name,'case9_limit')
              s.line1=[a.branch(1,14) b.branch(1,14)];s.limit=c.branch(1,6);
              f=c; eps=.01; f.bus(5,3)=c.bus(5,3)+eps;
              [hi,vi]=pair(f,op,opt,0); f.bus(5,3)=c.bus(5,3)-eps;
              [lo,vl]=pair(f,op,opt,1);
              s.price5=[a.bus(5,14) b.bus(5,14) (hi.f-lo.f)/(2*eps) (vi.f-vl.f)/(2*eps)];
              s.passed=s.passed && s.span>.01 && max(abs(s.price5-s.price5(1)))<.01;
              if strcmp(op,'opf')
                f=c;f.bus(:,8)=1;f.bus(:,9)=0;f.gen(:,2)=.5*(f.gen(:,9)+f.gen(:,10));
                f.gen(:,6)=1;
                [h,v]=pair(f,op,mpoption(opt,'opf.start',2),0);
                s.alt_start=[h.f v.f max(abs(h.bus(:,14)-v.bus(:,14)))];
              end
            end
            if strcmp(name,'case1354pegase') && strcmp(op,'dcopf')
              z=adapter(c,op);s.repeat_mw=max(abs(z.gen(:,2)-b.gen(:,2)));s.rule=b.volt.allocation;s.tie_solver=b.volt.tie_solver;
              s.passed=s.passed && s.repeat_mw<1e-9;
            end
          end
          emit(s);
        end
      catch err
        emit(struct('task','failed','name',name,'op',op,'detail',err.message(1:min(270,end))));
      end
    end
  end
  emit(struct('task','complete'));
end
function emit(s)
  fprintf('ROW %s\n',jsonencode(s)); fflush(stdout);
end

function c=prepared(m,op)
  c=m;
  if strcmp(op,'solve') || strcmp(op,'n1')
    % Both use flat PQ starts, generator voltage setpoints, original reference angle.
    c.bus(:,8)=1;c.bus(c.bus(:,2)~=3,9)=0;
    [ok,idx]=ismember(c.gen(:,1),c.bus(:,1));assert(all(ok));
    live=(c.gen(:,8)>0 & c.bus(idx,2)~=1);
    c.bus(idx(live),8)=c.gen(live,6);
  end
end

function [a,b,ta,tb]=pair(c,op,opt,i)
  if mod(i,2)==0
    t=tic(); a=original(c,op,opt); ta=round(toc(t)*1e9);
    t=tic(); b=adapter(c,op); tb=round(toc(t)*1e9);
  else
    t=tic(); b=adapter(c,op); tb=round(toc(t)*1e9);
    t=tic(); a=original(c,op,opt); ta=round(toc(t)*1e9);
  end
end

function r=original(c,op,opt)
  switch op
  case 'solve', r=runpf(c,opt);
  case 'dcopf', r=rundcopf(c,opt);
  case 'opf', r=runopf(c,opt);
  case 'n1'
    n=size(c.branch,1);
    r=zeros(n,3);
    for i=1:n
      s=c;s.branch(i,11)=0;
      [groups,isolated]=find_islands(s);
      if length(groups)~=1 || ~isempty(isolated), r(i,1)=1;continue;end
      v=runpf(s,opt);
      if ~v.success, r(i,1)=2;continue;end
      line=v.branch;
      ratio=max(hypot(line(:,14),line(:,15)),hypot(line(:,16),line(:,17)))./line(:,6);
      r(i,2:3)=[min(v.bus(:,8)),max(ratio)];
    end
    return;
  end
  assert(r.success,'original solver failed');
end

function r=adapter(c,op)
  [v,r]=volt_study(c,op);
  if strcmp(op,'n1')
    assert(v.count==size(c.branch,1));
    r=zeros(v.count,3);
    for i=1:v.count
      if iscell(v.rows), z=v.rows{i};else,z=v.rows(i);end
      assert(z.id==i);
      if strcmp(z.status,'ISLAND'),r(i,1)=1;
      elseif ~z.converged,r(i,1)=2;
      else,r(i,2:3)=[z.min_vm,z.max_loading];end
    end
  else
    assert(v.converged,'volt failed');
  end
end

function s=diffs(a,b,op)
  s=struct();
  if strcmp(op,'n1')
    s.cases=size(a,1);s.islands=sum(a(:,1)==1);s.failures=sum(a(:,1)==2);
    s.mismatch=sum(a(:,1)~=b(:,1)); s.vm=max(abs(a(:,2)-b(:,2)));
    s.loading=max(abs(a(:,3)-b(:,3)));
    s.passed=(s.mismatch==0 && s.vm<1e-7 && s.loading<1e-7);
    return;
  end
  assert(all(a.bus(:,1)==b.bus(:,1)));
  if strcmp(op,'solve')
    s.vm=max(abs(a.bus(:,8)-b.bus(:,8)));
    s.deg=max(abs(mod(a.bus(:,9)-b.bus(:,9)+180,360)-180));
    s.passed=(s.vm<1e-7 && s.deg<1e-7);
  else
    s.cost=abs(a.f-b.f); s.price=max(abs(a.bus(:,14)-b.bus(:,14)));
    live=a.gen(:,8)>0;
    s.mw=max(abs(a.gen(live,2)-b.gen(live,2)));
    s.original_cost=a.f;s.volt_cost=b.f;
    s.balance=b.volt.balance_check_pu; if isfield(b.volt,'method'), s.method=b.volt.method; end
    if strcmp(op,'dcopf')
        rates=b.branch(:,6); eligible=rates>0;
        s.thermal_excess=max([0;abs(b.branch(eligible,14))-rates(eligible)]);
        s.gen_excess=max([0;b.gen(live,2)-b.gen(live,9);b.gen(live,10)-b.gen(live,2)]);
        assert(s.thermal_excess<1e-5 && s.gen_excess<1e-5);
    end
    s.rated=b.volt.rated;s.active=b.volt.active;
    s.primary_pass=(s.cost<1e-3 && s.price<1e-3 && s.balance<1e-8);
    s.raw_pg_pass=s.mw<.01;
    s.passed=s.primary_pass && s.raw_pg_pass;
  end
end
