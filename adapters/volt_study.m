function [v, result] = volt_study(mpc, operation, executable)
%VOLT_STUDY Dispatch an in-memory MATPOWER v2 case or a literal .m file.
%   [v, result] = volt_study(loadcase('case9'), 'opf');
%   result is a fresh MATPOWER-shaped copy, v contains the full volt report.
if nargin < 2, operation = 'opf'; end
if nargin < 3
    executable = fullfile(fileparts(mfilename('fullpath')), 'volt');
end
if ~ismember(operation, {'solve','n1','opf','dcopf','ybus'})
    error('volt:operation', 'Expected solve, n1, opf, dcopf or ybus');
end
result = [];
command = operation;
stream = false;
if isstruct(mpc)
    if ~strcmp(num2str(mpc.version), '2') || ~isscalar(mpc.baseMVA)
        error('volt:case', 'MATPOWER v2 required');
    end
    stream=exist('OCTAVE_VERSION','builtin') && isunix() && ~strcmp(getenv('VOLT_FILE_IO'),'1');
    if ~stream
        path=[tempname '.m'];
        cleaner=onCleanup(@() delete_file(path));
    end
    if ismember(operation,{'dcopf','opf'}) && isfield(mpc,'gencost') && ...
            all(isfinite(mpc.gen(:))) && ~isempty(mpc.bus) && ~isempty(mpc.gen) && ~isempty(mpc.branch)
        if ~stream, write_packed(path,mpc); end
        command = [operation '-packed'];
    else
        if ~stream, write_tables(path,mpc); end
    end
else
    path = char(mpc);
end
if stream
    [rc,text]=octave_pipe(executable,command,mpc);
else
if any(path==char(39)) || any(executable==char(39)) || any(path==char(10)) || any(executable==char(10))
    error('volt:path', 'Unsupported path');
end
[rc,text] = system(sprintf('''%s'' %s ''%s'' 2>&1', executable, command, path));
end
if rc > 1, error('volt:execution','%s', text); end
v = jsondecode(text);
if isstruct(mpc) && isstruct(v)
    if isfield(v,'bus') && isscalar(v.bus)
        v.input_bus_row=find(mpc.bus(:,1)==v.bus);
    end
    if isfield(v,'rows')
        report=zeros(numel(v.rows),4); % outage row, from bus, to bus, reported bus
        for ii=1:numel(v.rows)
            if iscell(v.rows), item=v.rows{ii}; else, item=v.rows(ii); end
            report(ii,1:3)=[item.id mpc.branch(item.id,1:2)];
            if isfield(item,'bus'), report(ii,4)=item.bus; else, report(ii,4)=NaN; end
        end
        v.outage_locations=report;
    end
end
if rc ~= 0 || ~isstruct(mpc) || ~isstruct(v) || ~isfield(v,'converged') || ~isequal(v.converged,true)
    return
end
% Preserve the original case and use external row numbers throughout.
result = mpc;
result.bus = mpc.bus(:,1:13);
result.gen = mpc.gen(:,1:min(21,size(mpc.gen,2)));
result.branch = mpc.branch(:,1:13);
result.volt = v;
if isfield(v,'voltage')
    [found,k] = ismember(result.bus(:,1),v.voltage(:,1));
    assert(all(found));
    result.bus(:,8:9) = v.voltage(k,2:3);
end
if isfield(v,'prices_per_mwh')
    [found,k] = ismember(result.bus(:,1),v.prices_per_mwh(:,1));
    assert(all(found));
    result.bus(:,14) = v.prices_per_mwh(k,2);
    result.f = v.cost_per_hour;
    dc = strcmp(operation,'dcopf');
    if dc
        result.bus(:,8:9) = NaN;
        result.gen(:,3) = NaN;
    end
    if ~isempty(v.generators)
        g=v.generators;
        ids=[g.id].';
        result.gen(ids,2)=[g.mw].';
        if ~dc
            [found,at]=ismember([g.bus].',result.bus(:,1));
            assert(all(found));
            result.gen(ids,3)=[g.mvar].';
            result.gen(ids,6)=result.bus(at,8);
        end
    end
    result.branch(:,14:17) = 0;
    if dc, result.branch(:,[15 17])=NaN; end
    if ~isempty(v.branches)
        b=v.branches; ids=[b.branch].';
        result.branch(ids,[14 16])=[[b.from_mw].' [b.to_mw].'];
        if ~dc, result.branch(ids,[15 17])=[[b.from_mvar].' [b.to_mvar].']; end
    end
end
end

function write_packed(path,mpc)
if isnumeric(path)
    fid=path;
else
fid=fopen(path,'wb','ieee-le');
if fid==-1, error('volt:io','Failed to open temporary case'); end
closer=onCleanup(@() fclose(fid));
end
assert(isnumeric(mpc.baseMVA) && isreal(mpc.baseMVA));
assert(fwrite(fid,[22002 double(mpc.baseMVA)],'double')==2);
for key={'bus','gen','branch','gencost'}
    rows=mpc.(key{1});
    if ~isnumeric(rows) || ~isreal(rows) || ~ismatrix(rows)
        error('volt:tables','Expected a real finite matrix in %s',key{1});
    end
    [i,j]=find(~isfinite(rows),1);
    if ~isempty(i),error('volt:tables','mpc.%s(%d,%d) must be finite',key{1},i,j);end
    assert(fwrite(fid,size(rows),'double')==2);
    assert(fwrite(fid,rows.','double')==numel(rows));
end
end

function write_tables(path, mpc)
if isnumeric(path)
    fid=path;
else
fid=fopen(path,'w');
if fid==-1, error('volt:io','Failed to open temporary case'); end
closer=onCleanup(@() fclose(fid));
end
fprintf(fid,'mpc.version = ''2'';\nmpc.baseMVA = %.17g;\n', mpc.baseMVA);
keys={'bus','gen','branch','gencost'};
for k=1:numel(keys)
    name=keys{k};
    if ~isfield(mpc,name), continue; end
    rows=mpc.(name);
    if ~isnumeric(rows) || ~isreal(rows) || ~ismatrix(rows)
        error('volt:tables','Expected real numeric matrices');
    end
    fprintf(fid,'mpc.%s = [\n',name);
    if ~isempty(rows)
        fprintf(fid,[repmat('%.17g ',1,size(rows,2)) ';\n'],rows.');
    end
    fprintf(fid,'];\n');
end
end

function delete_file(path)
if exist(path,'file')==2, delete(path); end
end

function [rc,text]=octave_pipe(executable,command,mpc)
% Octave on little-endian Linux. This child owns exactly one request.
[in,out,pid]=popen2(executable,{command,'-'});
if pid<0, error('volt:pipe','Could not start VOLT'); end
parts={}; timer=tic();
try
    if any(strcmp(command,{'dcopf-packed','opf-packed'}))
        write_packed(in,mpc);
    else
        write_tables(in,mpc);
    end
    fflush(in); fclose(in); in=-1;
    again=errno('EAGAIN');
    while true
        errno(0);
        [buf,n]=fread(out,65536,'*uint8');
        code=errno();
        if n>0, parts{end+1}=buf; end
        if code==again
            fclear(out); pause(.0005);
        elseif feof(out)
            break
        elseif n==0
            error('volt:pipe','Read failure');
        end
        if toc(timer)>180, error('volt:pipe','Read timeout'); end
    end
    fclose(out); out=-1;
    [child,status]=waitpid(pid); pid=-1;
    if child<0 || ~WIFEXITED(status), error('volt:pipe','Child exit'); end
    rc=WEXITSTATUS(status);
    text=char(vertcat(parts{:}).');
catch err
    if in>=0, fclose(in); end
    if out>=0, fclose(out); end
    if pid>0, kill(pid,15); waitpid(pid); end
    rethrow(err);
end
end
