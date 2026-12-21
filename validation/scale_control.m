function scale_control()
  more off;
  cd(getenv('MP_ROOT')); install_matpower(1,0,0); addpath(getenv('VOLT_PACKAGE'));
  opt=mpoption('verbose',0,'out.all',0,'opf.dc.solver','MIPS','mips.feastol',1e-10,...
    'mips.gradtol',1e-10,'mips.comptol',1e-10,'mips.costtol',1e-10,'mips.max_it',150,'opf.violation',1e-8);
  c=loadcase(fullfile(getenv('CASES'),'case1354pegase.m'));
  [v,b]=volt_study(c,'dcopf');
  assert(v.converged);
  n=size(c.gen,1);
  for factor=[100 1 .1 10 .01 .001 1000 10000]
    w=factor/c.baseMVA^2; t=c;
    t.gencost=[repmat([2 0 0 3 .5*w],n,1) -w*c.gen(:,2) zeros(n,1)];
    try
      a=rundcopf(t,opt);
      s=struct('task','conditioning','factor',factor,'ok',logical(a.success),'mw',max(abs(a.gen(:,2)-b.gen(:,2))),...
         'ids',isequal(a.gen(:,1),c.gen(:,1)) && isequal(a.bus(:,1),c.bus(:,1)));
      if isfield(a,'raw') && isfield(a.raw,'output')
        o=a.raw.output;
        if isfield(o,'message'),s.message=o.message;end
        if isfield(o,'iterations'),s.iterations=o.iterations;end
        if isfield(o,'hist')
          h=o.hist(end);s.final=[h.feascond h.gradcond h.compcond h.costcond];
        end
      end
    catch err
      s=struct('task','conditioning','factor',factor,'ok',false,'error',err.message);
    end
    fprintf('ROW %s\n',jsonencode(s));fflush(stdout);
  end
  % An issued dispatch is a distinct input, never used in the fresh timings.
  a=rundcopf(c,opt);
  assert(a.success);
  d=c;d.gen(:,2)=a.gen(:,2);
  [v,b]=volt_study(d,'dcopf');
  s=struct('task','issued_plan','mw',max(abs(b.gen(:,2)-a.gen(:,2))),...
       'cost',abs(b.f-a.f),'price',max(abs(b.bus(:,14)-a.bus(:,14))),'balance',v.balance_check_pu);
  fprintf('ROW %s\n',jsonencode(s));
end
