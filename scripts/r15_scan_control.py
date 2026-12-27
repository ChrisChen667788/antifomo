"""Offline post-hoc isolation of the upstream vector scan cap. No edits to the installed plugin."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/r15/holdout"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--plugin", required=True, type=Path)
parser.add_argument("--device",default="cpu")
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
plugin = args.plugin.resolve()
sample = json.loads((DATA / "rank-10000.json").read_text())
prior = json.loads((DATA / "raw-10000.json").read_text())
with TemporaryDirectory(prefix="af-cap-") as scratch:
    path = Path(scratch)
    fixture = path / "sample.json"
    subprocess.run([sys.executable, str(ROOT/"scripts/r15_inheritance.py"),"10000","--holdout","--build",str(fixture)],check=True)
    assert sha256(fixture.read_bytes()).hexdigest() == prior["input_sha256"] == sample["input_sha256"]
    script = path / "cap.py"
    shutil.copyfile(ROOT / "scripts/r15_memos_batch.py",script)
    src = (ROOT/"scripts/r15_memos_batch.mjs").read_text()
    marker = "  const skills = makeSkillsRepo(db);"
    assert src.count(marker) == 1
    script.with_suffix(".mjs").write_text(src.replace(marker,marker+"""
  // Set the official optional argument only on this temporary experiment's repository.
  const search = skills.searchByVector.bind(skills);
  skills.searchByVector = (q, k, opts) => search(q, k, {...opts, hardCap: cards.length});
"""))
    out = path / "result.json"
    subprocess.run([sys.executable,str(script),"--input",str(fixture),"--plugin",str(plugin),
                    "--device",args.device,"--output",str(out)],check=True)
    rebuilt = json.loads(out.read_text())
    assert prior["source"] == rebuilt["source"]
    assert prior["input_sha256"] == rebuilt["input_sha256"]
    rows = []
    for item, left, right in zip(sample["rows"],prior["results"],rebuilt["results"],strict=True):
        assert left["query"] == right["query"] == item["query"]
        rows.append(dict(target=item["target"],default=left["ranked"],expanded=right["ranked"],
                         top_cosine_same=left["cosine"][0][0] == right["cosine"][0][0],
                         original_ms=left["elapsed_ms"],expanded_ms=right["elapsed_ms"]))
    def count(key):
        return dict(first=sum(r["target"] != "-" and r[key][:1] == [r["target"]] for r in rows),
                    negative_noise=sum(r["target"] == "-" and bool(r[key]) for r in rows))
    report = dict(input_sha256=rebuilt["input_sha256"],plugin=rebuilt["plugin"],
                  vector_ts=sha256((plugin/"core/storage/vector.ts").read_bytes()).hexdigest(),
                  default=count("default"),hardCap10000=count("expanded"),
                  cosine_top1_identical=sum(r["top_cosine_same"] for r in rows),
                  secondary_analysis=True,rows=rows)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
