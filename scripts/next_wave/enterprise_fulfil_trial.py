"""Synthetic acceptance sequence only. Digests below do not certify actual documents."""

from hashlib import sha256
from itertools import count


def journey(response, admin, edit):
    """Render commands in current account order. Read latest view before each POST."""
    admin, edit = str(admin), str(edit)
    owner = response["owner"] if response else admin
    receiver = edit if owner == admin else admin
    assert owner in {admin, edit} and receiver != owner
    seq = []
    ids = count(1)

    def add(user, action, **kw):
        seq.append((user, {"action": action, **kw}))

    def proof():
        return sha256(f"synthetic-fixture-{next(ids)}".encode()).hexdigest()

    if response:
        add(owner, "take", stamp=response["stamp"])
        items = response["commitments"]
    else:
        items = ["核对可用时段", "完成功能验证"]
        add(owner, "open", title="服务交接演练", commitments=items)
    add(owner, "assign", delivery=receiver, service=receiver)
    lines = [
        {"item": "C" + str(i + 1), "due": "2099-12-31", "proof": proof()}
        for i in range(len(items))
    ]
    add(owner, "send", lines=lines)
    add(receiver, "accept")
    for row in lines:
        add(receiver, "evidence", item=row["item"], proof=proof())
        add(owner, "inspect", item=row["item"], decision="accept", proof=proof())
    add(owner, "verify", proof=proof())
    add(
        owner,
        "calendar",
        zone="Asia/Shanghai",
        weekdays=[1, 2, 3, 4, 5],
        start_hour=9,
        end_hour=18,
        holidays=[],
    )
    add(receiver, "case", item="C1", priority="P2", impact="首访演练中发现报表延迟")
    add(receiver, "respond", case="S1", proof=proof())
    add(receiver, "repair", case="S1", proof=proof())
    add(owner, "retest", case="S1", passed=True, proof=proof())
    add(owner, "close", case="S1", proof=proof())
    add(receiver, "retrospect")
    add(receiver, "draft", role="service", pattern="verify")
    add(owner, "review", days=30, proof=proof())
    return seq
