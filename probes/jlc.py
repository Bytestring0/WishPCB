"""Read-only feasibility test for small local, single-board EPRJ3 snapshots."""
import argparse
import csv
import io
import json
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from wishpcb.eda import cli, session
from wishpcb.verify import hashes


def check(ok, message):
    if not ok:
        raise ValueError(message)


def table(raw, required):
    check(raw.startswith(b"\xff\xfe"), "unexpected text encoding")
    rows = csv.DictReader(io.StringIO(raw.decode("utf-16"), newline=None), delimiter="\t")
    check(required <= set(rows.fieldnames or []), "unexpected export columns")
    return list(rows)


def reconcile(bom, cpl, refs):
    parts, placements = {}, {}
    for row in table(bom, {"Quantity", "Designator", "Footprint", "Supplier Part"}):
        group = [s.strip() for s in row["Designator"].split(",")]
        check(len(group) == int(row["Quantity"]), "BOM quantity mismatch")
        for ref in group:
            check(ref and ref not in parts and row["Footprint"], "missing or duplicate BOM data")
            parts[ref] = row["Footprint"]
    for row in table(cpl, {"Designator", "Footprint", "SMD", "Mid X", "Mid Y", "Layer", "Rotation"}):
        ref = row["Designator"]
        check(ref not in placements and ref in parts, "duplicate or unknown placement")
        check(parts[ref] == row["Footprint"], "footprint mismatch")
        check(row["SMD"] in {"Yes", "No"}, "unknown SMD type")
        placements[ref] = row["SMD"]
    check(refs and sorted(parts) == sorted(placements) == sorted(refs), "reference mismatch")
    return {"refs": sorted(parts), "smd": sorted(k for k, v in placements.items() if v == "Yes"),
            "non_smd": sorted(k for k, v in placements.items() if v == "No")}


def probe(index):
    index = index.resolve(strict=True)
    src = index.parent
    check(index.suffix == ".eprj3" and list(src.glob("*.eprj3")) == [index], "need a dedicated project folder")
    check(all(not (p.is_symlink() or p.is_junction()) for p in src.rglob("*")), "links not supported")
    pcb, = json.loads(index.read_text(encoding="utf-8-sig"))["profile"]["pcbs"]
    before = hashes(src)
    with tempfile.TemporaryDirectory(prefix="wishpcb-") as tmp:
        copy = Path(tmp) / src.name
        shutil.copytree(src, copy)
        check(before == hashes(copy) == hashes(src), "baseline changed during copy")
        with session(copy / index.name) as sid:
            version = cli("doctor")["bridgeVersion"]
            r = cli("invoke", "--session", sid, "--timeout", "110000", "--code-file",
                    Path(__file__).with_suffix(".js").as_posix(), "--args", json.dumps({"pcb": pcb}))
        check(before == hashes(src) == hashes(copy), "source or copy changed")
    exports = {k: bytes(r.pop(k)) for k in ("bom", "cpl", "gerber")}
    r["reconciliation"] = reconcile(exports["bom"], exports["cpl"], r["refs"])
    with zipfile.ZipFile(io.BytesIO(exports["gerber"])) as archive:
        check(archive.testzip() is None, "Gerber archive CRC mismatch")
        layers = sorted(archive.namelist())
        check(all(any(p.upper().endswith(ext) for p in layers) for ext in (".GKO", ".GTL", ".GBL")),
              "missing expected outline or copper files")
    r.update(version=version, time=datetime.now(timezone.utc).isoformat(), project_files=before,
             gerber_entries=layers, scope="local-probe-only", source_and_copy_unchanged=True,
             exports={k: {"bytes": len(v), "sha256": sha256(v).hexdigest()} for k, v in exports.items()})
    return r


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    result = probe(parser.parse_args().index)
    print(json.dumps(result, ensure_ascii=False, indent=2))
