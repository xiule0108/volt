"""Populate the local corpus from MATPOWER 8.1 and verify exact Git blobs."""
import hashlib
import json
from pathlib import Path
import urllib.request

dest = Path(__file__).resolve().parent / "cases"
for name, oid in json.loads((dest / "git-blobs.json").read_text()).items():
    path = dest / name
    if path.exists():
        raw = path.read_bytes()
    else:
        url = "https://raw.githubusercontent.com/MATPOWER/matpower/8.1/data/" + name
        with urllib.request.urlopen(url, timeout=60) as source:
            raw = source.read()
    actual = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    if actual != oid:
        raise SystemExit(f"Unexpected MATPOWER blob {name} {actual} (expected {oid})")
    if not path.exists():
        path.write_bytes(raw)
    print(name, actual)
