root=fileparts(fileparts(mfilename('fullpath')));
folder=getenv('VOLT_PACKAGE');
if isempty(folder)
    folder=fullfile(root,'study');
    exe=fullfile(root,'out','study','volt');
else
    exe=fullfile(folder,'volt');
end
addpath(folder,fullfile(root,'tests','cases'));
assert(strcmp(which('volt_study'),fullfile(folder,'volt_study.m')));
mpc=case9();
for runner={'opf','dcopf'}
    op=runner{1};
    [v,r]=volt_study(mpc,op,exe);
    direct=volt_study(fullfile(root,'tests','cases','case9.m'),op,exe);
    assert(abs(v.cost_per_hour-direct.cost_per_hour)<1e-7);
    assert(max(abs(r.bus(:,14)-direct.prices_per_mwh(:,2)))<1e-7);
    assert(abs(r.gen(1,2)-v.generators(1).mw)<1e-8);
    assert(abs(r.branch(1,14)-v.branches(1).from_mw)<1e-8);
    if strcmp(op,'opf')
        assert(max(abs(r.bus(:,8)-v.voltage(:,2)))<1e-7);
        assert(abs(r.f-5296.686204)<0.001);
    else
        assert(all(isnan(r.bus(:,8))) && abs(r.f-5216.026608)<0.001);
    end
    fprintf('case9 %s %.9f verified %d prices\n',op,r.f,size(r.bus,1));
end
v=volt_study(mpc,'n1',exe);
assert(v.count==9 && v.islands==3);
[v,r]=volt_study(mpc,'solve',exe);
assert(v.converged && abs(r.bus(5,8)-v.voltage(5,2))<1e-10);
fprintf('solve and N-1 verified\n');
