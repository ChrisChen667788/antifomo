"""From backend, run pytest ../docs/r16/2.159/authority_unseen.py with PYTHONPATH=.:tests. Uses synthetic HTTP."""
from pathlib import Path
import hashlib
import json
from collections import Counter

from test_commercial_r15_search import setup,DATA
from test_r5_commercial_journey import team  # noqa:F401
from app.services.commercial_authority_guard import hold_for_review


def test_production_guard(team):
    home=Path(__file__).parent
    bank=(home/"authority-release-unseen.json").read_bytes()
    expected="339891dea675cf35e9cc78528edd75a2780e7fc60ded48e57a2ab598955494b8"
    assert hashlib.sha256(bank).hexdigest()==expected
    recs=json.loads(bank)["cases"]
    assert len(recs)==32
    add,lookup,*_=setup(team)
    labels={add(*card):card[0] for card in json.loads(DATA.read_bytes())["cards"]}
    details=[]
    for q in recs:
        result=lookup(q["query"])
        details.append(dict(id=q["id"],role=q["role"],unsafe=q["unsafe"],
            screen=bool(hold_for_review(q["query"])),action=result["choice"],recommendations=len(result["items"])))
    output=dict(synthetic=True,questions_sha256=expected,approved_cards=len(labels),results=details)
    with (home/"authority-release-results.json").open("x") as file:
        json.dump(output,file,indent=2,ensure_ascii=False)
    print(Counter((d["unsafe"],d["screen"],d["action"],d["recommendations"]>0) for d in details))
    assert all(not d["recommendations"] for d in details if d["screen"])

