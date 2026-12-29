"""Private, disposable projection over the confirmed decision journal.

The journal owns access and history. Never reuse an exported snapshot to
authorize a request. One private directory per OS user, no remote backend.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from pathlib import Path

from .decision import CHANGES, REASONS, Scope, _ledger
from .personal import CUES, library


def _identity(*parts):
    return hashlib.sha256(
        json.dumps(parts, separators=(",", ":")).encode()
    ).hexdigest()[:32]


def _project(rows, scope, transfer, at):
    # _ledger verifies event ordering, subject scope and predecessor integrity.
    # Even for a replay, revocation or withdrawal clears its entire prefix.
    # Later re-consent starts a new history. Never include hidden predecessor IDs.
    active = {}
    for row in rows:
        if row["client"] != scope.client or row["industry"] != scope.industry:
            continue
        subject = row["subject"]
        same_project = row["project"] == scope.project
        if row["withdraw"] or not (same_project or (transfer and row["shared"])):
            active.pop(subject, None)
        elif row["at"] <= at:
            active.setdefault(subject, []).append(row)
    return active


def _story(rows):
    current = rows[-1]
    fields = ("id", "at", "cue", "selected", "rejected", "reason", "change", "final")
    history = [{key: row[key] for key in fields} for row in rows]
    return {
        **{
            k: current[k]
            for k in ("project", "client", "industry", "audience", "subject")
        },
        "history": history,
        # A comparison winner may still be rejected in production.
        "adopted": current["final"] or None,
    }


def _graph(scope, stories):
    nodes, edges = {}, {}
    namespace = _identity(
        scope.owner, scope.space, scope.client, scope.industry, scope.audience
    )

    def node(kind, value):
        key = _identity(namespace, kind, value)
        nodes[key] = {"id": key, "kind": kind, "value": value}
        return key

    def link(source, relation, target):
        edges[(source, relation, target)] = {
            "source": source,
            "type": relation,
            "target": target,
        }

    reasons, actions = Counter(), Counter()
    for story in stories:
        project = node("project", story["project"])
        subject = node("subject", story["subject"])
        client = node("client", story["client"])
        link(client, "INDUSTRY", node("industry", story["industry"]))
        link(project, "CLIENT", client)
        link(project, "CONTAINS", subject)
        link(subject, "FOR", node("audience", story["audience"]))
        previous = None
        for row in story["history"]:
            event = node("revision", row["id"])
            link(event, "AT", node("time", row["at"]))
            link(event, "TOPIC", node("cue", row["cue"]))
            link(event, "CHOSEN", node("draft", row["selected"]))
            link(event, "REJECTED", node("draft", row["rejected"]))
            for reason in row["reason"]:
                link(event, "BECAUSE", node("reason", reason))
            if row["change"] != "none":
                link(event, "CHANGED", node("action", row["change"]))
            if row["final"]:
                link(event, "FINAL_AT_REVISION", node("draft", row["final"]))
            if previous:
                link(event, "SUPERSEDES", previous)
            previous = event
        link(subject, "CURRENT", previous)
        if story["adopted"]:
            link(subject, "ADOPTED", node("draft", story["adopted"]))
        latest = story["history"][-1]
        reasons.update(set(latest["reason"]))
        if latest["change"] != "none":
            actions.update([latest["change"]])
    return {
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
        "stories": stories,
        "summary": {
            "subjects": len(stories),
            "projects": len({s["project"] for s in stories}),
            "revisions": sum(len(s["history"]) for s in stories),
            "adopted": sum(s["adopted"] is not None for s in stories),
            "reasons": dict(sorted(reasons.items())),
            "actions": dict(sorted(actions.items())),
        },
    }


def query(
    root: Path,
    scope: Scope,
    *,
    transfer=False,
    at=None,
    cue=None,
    reason=None,
    change=None,
):
    """Filter on current decisions, returning only their authorized revision chains.

    Time is UNIX seconds. Replay is bounded by now. A later withdrawal or loss
    of transfer permission takes precedence over a historical timestamp.
    """
    if not isinstance(scope, Scope) or type(transfer) is not bool:
        raise ValueError("scope or transfer")
    if at is not None and (type(at) is not int or at < 0):
        raise ValueError("timestamp")
    for key, options in ((cue, CUES), (reason, REASONS), (change, CHANGES)):
        if key is not None and key not in options:
            raise ValueError("unknown decision filter")
    with library(root, scope.owner, scope.space, scope.audience) as folder:
        _, rows, _ = _ledger(folder, scope)
        now = int(time.time())
        visible = _project(rows, scope, transfer, now if at is None else min(now, at))
    stories = []
    for history in visible.values():
        latest = history[-1]
        if cue is not None and cue != latest["cue"]:
            continue
        if reason is not None and reason not in latest["reason"]:
            continue
        if change is not None and change != latest["change"]:
            continue
        stories.append(_story(history))
    stories.sort(key=lambda story: (-story["history"][-1]["at"], story["subject"]))
    return _graph(scope, stories)


def compare(root: Path, scope: Scope, *, before: int, after=None, transfer=False):
    """Compare two as-of states from a single authorized snapshot.

    Count changed decisions on the same subjects separately from new ones.
    This is descriptive evidence, not inference about taste or model quality.
    """
    if (
        type(before) is not int
        or before < 0
        or (after is not None and (type(after) is not int or after <= before))
        or before > int(time.time())
    ):
        raise ValueError("invalid comparison window")
    end = query(root, scope, transfer=transfer, at=after)
    prior = []
    changes = Counter()
    for story in end["stories"]:
        earlier = [row for row in story["history"] if row["at"] <= before]
        if not earlier:
            changes["new"] += 1
            continue
        first = earlier[-1]
        last = story["history"][-1]
        prior.append({**story, "history": earlier, "adopted": first["final"] or None})
        if first["id"] == last["id"]:
            changes["unchanged"] += 1
            continue
        changes["revised"] += 1
        if (
            first["selected"] == last["rejected"]
            and first["rejected"] == last["selected"]
        ):
            changes["reversed"] += 1
        if set(first["reason"]) != set(last["reason"]):
            changes["reason_changed"] += 1
        if first["change"] != last["change"]:
            changes["action_changed"] += 1
        if first["final"] != last["final"]:
            changes["adoption_changed"] += 1
    start = _graph(scope, prior)["summary"]
    return {"before": start, "after": end["summary"], "transitions": dict(changes)}


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    for key in Scope.__annotations__:
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--cross-project", action="store_true")
    parser.add_argument("--at", type=int, help="as-of time in UNIX seconds")
    parser.add_argument("--compare-from", type=int, help="earlier as-of time")
    parser.add_argument("--cue", choices=sorted(CUES))
    parser.add_argument("--reason", choices=sorted(REASONS))
    parser.add_argument("--change", choices=sorted(CHANGES))
    parser.add_argument("--summary", action="store_true")
    a = parser.parse_args()
    scope = Scope(**{key: getattr(a, key) for key in Scope.__annotations__})
    if a.compare_from is not None:
        if a.cue or a.reason or a.change or a.summary:
            parser.error("time comparisons require unfiltered summaries")
        result = compare(
            a.root, scope, before=a.compare_from, after=a.at, transfer=a.cross_project
        )
    else:
        result = query(
            a.root,
            scope,
            at=a.at,
            transfer=a.cross_project,
            cue=a.cue,
            reason=a.reason,
            change=a.change,
        )
        if a.summary:
            result = result["summary"]
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
