% Cross-check packed and text input and the source locations in a labelled case.
pkg=getenv('VOLT_PACKAGE'); addpath(pkg,getenv('CASES'));
assert(strcmp(which('volt_study'),fullfile(pkg,'volt_study.m')));
for name={'case9','case30','case118','case300','case1354pegase'}
    m=feval(name{1});
    for op={'dcopf','opf'}
        [a,r]=volt_study(m,op{1});
        b=volt_study(fullfile(getenv('CASES'),[name{1} '.m']),op{1});
        assert(isequaln(a,b));
        assert(a.converged && isequal(r.bus(:,1),m.bus(:,1)));
        ids=[a.branches.branch]';
        assert(isequal(r.branch(ids,14),[a.branches.from_mw]'));
        assert(isequal(r.branch(ids,16),[a.branches.to_mw]'));
        assert(isequal(r.gen([a.generators.id]',2),[a.generators.mw]'));
        if strcmp(op{1},'opf')
            assert(isequal(r.branch(ids,15),[a.branches.from_mvar]'));
            assert(isequal(r.branch(ids,17),[a.branches.to_mvar]'));
        end
        fprintf('ROW %s\n',jsonencode(struct('case',name{1},'mode',op{1},'same',true,'branches',numel(ids))));
    end
end
m=case9();
m.bus(:,1)=m.bus(:,1)*37+11;
m.branch(:,1:2)=m.branch(:,1:2)*37+11;
m.gen(:,1)=m.gen(:,1)*37+11;
m.branch=m.branch(end:-1:1,:);
for k=1:9
    m.branch=circshift(m.branch,1,1);
    v=volt_study(m,'n1');
    assert(isequal(v.outage_locations(:,1:3),[(1:9)' m.branch(:,1:2)]));
    assert(sum(isfinite(v.outage_locations(:,4)))==v.islands && v.islands==3);
    ids=v.outage_locations(:,4);
    assert(all(ismember(ids(isfinite(ids)),m.bus(:,1))));
    fprintf('ROW %s\n',jsonencode(struct('permutation',k,'trips',v.count,'islands',v.islands,'mapped',9)));
end
m.branch(4,3)=NaN;
try
    volt_study(m,'dcopf');
    error('bad row accepted');
catch err
    assert(~isempty(strfind(err.message,'mpc.branch(4,3)')));
    fprintf('ROW %s\n',jsonencode(struct('rejected',err.message)));
end
