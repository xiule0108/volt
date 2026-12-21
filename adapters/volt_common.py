"""Optional local adapters. Only caller-provided, trusted network models are accepted."""
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from itertools import islice
try:
    from pydantic_core import from_json as _parse
except ImportError:
    _parse=json.loads

HOME = Path(__file__).resolve().parent
BINARY = Path(os.environ.get("VOLT_STUDY",HOME/"volt" if (HOME/"volt").is_file() else HOME.parents[1]/"out/rc2/volt")).resolve()
OPS = {"inspect","compile","fault","solve","opf","dcopf","n1","verify"}


def invoke(case, operation, *, solution=None, binary=BINARY):
    """Pass a plain mapping or a trusted path to volt. Preserve failed-solve diagnostics."""
    if operation not in OPS or (operation=="verify") != (solution is not None):
        raise ValueError("operation/solution")
    if isinstance(case,dict) and solution is None:
        args=[str(binary),operation,"-"]
        if "nodes" in case and operation in ("opf","dcopf"):args+=["--ledger"]
        return _pipe(args,json.dumps(case,allow_nan=False,separators=(",",":")).encode())
    with tempfile.TemporaryDirectory() as folder:
        if isinstance(case,dict):
            path=Path(folder)/"network.json"
            path.write_text(json.dumps(case,allow_nan=False,separators=(",",":")))
            ledger="nodes" in case
        else:
            path=Path(case).resolve(strict=True)
            ledger=path.suffix.lower()==".csv" or (path.suffix.lower()==".json" and "nodes" in json.loads(path.read_text()))
        args=[str(binary),operation,str(path)]
        if ledger and operation in ("opf","dcopf"):
            args.append("--ledger")
        if solution is not None:
            sol=Path(folder)/"solution.json"
            sol.write_text(json.dumps(solution,allow_nan=False))
            args+=["--solution",str(sol)]
        p=subprocess.run(args,capture_output=True,text=True,timeout=180,check=False)
        if p.returncode not in (0,1):
            raise ValueError(p.stderr.strip() or f"volt exit {p.returncode}")
        return json.loads(p.stdout)


def present(x):
    import pandas as pd
    return not pd.isna(x)


def field(row,key,default=None):
    x=row.get(key)
    if present(x):
        return float(x)
    if default is None:
        raise ValueError(f"missing {key} at {row.name}")
    return float(default)


def active(table):
    if not len(table) or "in_service" not in table:
        return table
    mask=table["in_service"]
    if mask.dtype.kind!="b" or mask.isna().any():
        raise ValueError("expected boolean in_service")
    return table if mask.values.all() else table.loc[mask]


def _pipe(args,data,timeout=180):
    p=subprocess.run(args,input=data,capture_output=True,timeout=timeout)
    if p.returncode not in (0,1):
        raise ValueError(p.stderr.decode(errors="replace").strip() or f"volt exit {p.returncode}")
    return _parse(p.stdout)


def _call(data,operation,binary):
    return _pipe([str(binary),operation,"-"],data)


def invoke_many(cases,operation,*,binary=BINARY):
    """Yield a result per input. A failing parse is attributed to its input row."""
    if operation not in ("solve","dcopf"):
        raise ValueError(operation)
    stream=iter(cases)
    while chunk:=list(islice(stream,128)):
        lines=[]
        for label,case in chunk:
            try:
                lines.append(json.dumps(case,allow_nan=False,separators=(",",":")).encode())
            except (ValueError,TypeError) as exc:
                raise ValueError(f"snapshot {label}: {exc}") from exc
        try:
            rows=_call(b"\n".join(lines),"batch-"+operation,binary)
        except ValueError as exc:
            # Only an invalid chunk needs a second pass. Never renumber snapshots.
            for (label,_),line in zip(chunk,lines):
                try:
                    _call(line,operation,binary)
                except ValueError as detail:
                    raise ValueError(f"snapshot {label}: {detail}") from detail
            raise exc
        if not isinstance(rows,list) or len(rows)!=len(chunk):
            raise ValueError("snapshot output count")
        for (label,_),row in zip(chunk,rows):
            yield label,row



def inspect_series(ledger,csv,*,binary=BINARY):
    """One in-memory ledger and a chronological multiplier table."""
    wire=json.dumps(ledger,allow_nan=False,separators=(",",":")).encode()+b"\n"+csv
    return _pipe([str(binary),"inspect-series","-"],wire,3600)
