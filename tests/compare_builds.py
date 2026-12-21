"""Compare the complete CLI byte stream for baseline and optimized proof builds."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile


def compare(a, b, args, codes=(0,)):
    def record(exe):
        with tempfile.TemporaryFile() as buf:
            proc = subprocess.run([exe,*args], stdout=buf, stderr=subprocess.PIPE)
            size = buf.tell()
            buf.seek(0)
            digest = hashlib.file_digest(buf,"sha256").hexdigest()
            assert proc.returncode in codes, (exe,args,proc.returncode,proc.stderr,buf.seek(0),buf.read(130))
            return dict(status=proc.returncode, bytes=size, sha256=digest, stderr=proc.stderr.decode())
    x,y = record(a),record(b)
    assert x==y, (args,x,y)
    return x


def grid(rng, n):
    # Connected trees plus chords, parallels, shuffled non-contiguous IDs,
    # off-line branches, transformers and different reduced Jacobian shapes.
    ids = rng.sample(range(10,90001),n)
    buses, sources, lines = [], [], []
    for i, bus in enumerate(ids):
        kind = 3 if i==0 else rng.choice([1,1,1,2])
        buses.append([bus,kind,rng.randint(0,5),rng.randint(-1,3),0,0,1,1,0,110,1,1.1,0.9])
        if kind > 1:
            sources.append([bus,2,0,100,-100,1,100,1,200,0])
        if i:
            for j in range(rng.randint(1,3)):
                k = rng.randrange(i)
                f,t = rng.choice([(bus,ids[k]),(ids[k],bus)])
                lines.append([f,t,0.01,rng.choice([0.08,0.1,0.13]),0.002,150,0,0,
                              rng.choice([0,0,1.01]),rng.choice([0,0,-1]),1 if j==0 else rng.randint(0,1),-360,360])
    rng.shuffle(buses)
    rng.shuffle(lines)
    return {"baseMVA":100,"bus":buses,"gen":sources,"branch":lines}


if __name__ == "__main__":
    assert __debug__
    a, b = map(Path,sys.argv[1:])
    print(json.dumps({"executables":[hashlib.sha256(p.read_bytes()).hexdigest() for p in (a,b)]}))
    for args in (["--version"],["--help"],["--version","extra"],["--help","extra"],["solve"],[]):
        print(json.dumps(dict(argv=args,**compare(a,b,args,(0,) if len(args)==1 and args[0].startswith("--") else (2,)))))
    for name in json.loads(Path("tests/cases/git-blobs.json").read_text()):
        for flags in ([],["--init","case"],["--q-limits"]):
            args = ["solve","tests/cases/"+name,"--json",*flags]
            print(json.dumps(dict(argv=args,**compare(a,b,args))),flush=True)
    for case in ("case118","case300","case1354pegase"):
        args = ["n1","tests/cases/"+case+".m","--threads","1","--voltages","--json"]
        print(json.dumps(dict(argv=args,**compare(a,b,args))),flush=True)
    args = ["timeseries","tests/cases/case118.m","--profiles","out/year.csv","--voltages","--json"]
    print(json.dumps(dict(argv=args,**compare(a,b,args))),flush=True)
    rng = random.Random(20261220)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d)/"grid.json"
        for i,n in enumerate([2,3,7,15,31,63,127,255]*4):
            data = json.dumps(grid(rng,n),separators=(",",":")).encode()
            path.write_bytes(data)
            args = ["solve",path,"--json"]
            print(json.dumps(dict(index=i, n=n, case_hash=hashlib.sha256(data).hexdigest(),
                                  **compare(a,b,args,(0,1)))),flush=True)
