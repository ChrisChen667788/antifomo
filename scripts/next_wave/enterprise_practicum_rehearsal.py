"""Exercise the paired task flow without a person, model, network or tenant.

The scripted participant sees only the displayed question, choices and search
cards. The server grades the submissions. These are fixed training exercises,
not an independent sample or a measure of human success or learning time.
"""

import json
import re
from collections import Counter

from enterprise_calibration import bridge
from enterprise_finder import search
from enterprise_practicum import ARMS, CASES, LABELS, ROLES, TOTAL
from forecast_io import ensure
from test_enterprise_calibration import Lab as FeedbackLab
from test_enterprise_practicum import Lab


def pairs(text):
    return {
        word[i : i + 2]
        for word in re.findall(r"[\u4e00-\u9fff]+", text)
        for i in range(len(word) - 1)
    }


def choose(row, result):
    """Use one unambiguous card and word overlap, otherwise ask for review."""
    if len(result["cards"]) != 1 or len(result["matched"]) != 1:
        return None
    card = result["cards"][0]
    if result["matched"] != [card["label"]]:
        return None
    items = [k for k, v in row["causes"].items() if v == card["label"]]
    ensure(len(items) == 1)
    terms = pairs(card["check"]) | pairs(card["action"]) | pairs(row["question"])
    score = [len(pairs(option) & terms) for option in row["choices"]]
    if not max(score) or score.count(max(score)) != 1:
        return None
    return items[0], score.index(max(score)) + 1


class Feedback(FeedbackLab):
    """Use the same synthetic project, grants and time as the practice sessions."""

    def __init__(self, lab):
        super().__init__()
        self.lab = lab

    def ctx(self, who="editor"):
        return self.lab.ctx(who)

    def approve_example(self):
        self.propose("没进单子", role="销售", expected="estimate")
        self.samples(positive="驻场费没进单子", negative="文档没进单子")
        self.act("check")
        self.act("submit")
        self.act("decide", "admin")
        ensure(not self.bridge("user2"))
        for who in ("editor", "admin"):
            self.act("report", who)
        self.act("promote", "admin")
        ensure(self.predict("出差费没进单子", "销售", "user2")["add"] == ["estimate"])
        ensure(not self.predict("文档没进单子", "销售", "user2")["add"])
        ensure(not self.predict("出差费没进单子", "售前", "user2")["add"])
        ensure(not bridge(dict(self.ctx("user2"), project="unrelated"), self.s))


class Simulation(Lab):
    def __init__(self, shared):
        super().__init__(size=2 + 2 * len(ROLES))
        self.shared = shared
        self.feedback = Feedback(self)
        self.lookups = []
        self.actor = None

    def lookup(self, arm, text, role):
        self.calls.append((arm, text, role))
        # The fixture substitutes an already permission-filtered collection.
        # Never assign these projects or their outcomes to an existing user.
        source = {
            "_generation": 16 if arm == "baseline" else 18,
            "_lessons": {
                "projects": [{k: True} for k in LABELS] if self.shared else [],
                "limited": False,
            },
        }
        source["_calibration"] = self.feedback.bridge(self.actor)
        found = search(source, text, role)
        self.lookups.append(
            (arm, role, text, sorted(found["routes"]), bool(found["cards"]))
        )
        return found

    def act(self, actor, action, **fields):
        view = self.get(actor)
        command = next(
            e["cmd"] for e in view["examples"] if e["cmd"]["action"] == action
        )
        return self.send(actor, {**command, **fields})

    def exercise(self, actor, role):
        self.actor = actor
        self.act("admin", "invite", participant=actor, role=role, mode="synthetic")
        self.act(actor, "consent", agree=True)
        for _ in range(TOTAL):
            (row,) = self.act(actor, "begin")["state"]["rows"]
            receipt = self.act(actor, "lookup")["result"]
            if not self.shared:
                ensure(not receipt["cards"])
            suggestion = choose(row, receipt)
            if suggestion is None:
                self.act(actor, "skip")
            else:
                self.act(
                    actor,
                    "answer",
                    cause=suggestion[0],
                    decision=suggestion[1],
                    proof=receipt["proof"],
                    assisted=False,
                    effort=3,
                )
        ensure(self.get(actor)["state"]["rows"][0]["phase"] == "complete")

    def run_all(self):
        for i, role in enumerate(ROLES):
            for n in range(2):
                self.exercise(f"user{2 + 2 * i + n}", role)
        calls = Counter(self.calls)
        ensure(len(calls) == len(ROLES) * TOTAL and set(calls.values()) == {2})
        groups = self.act("admin", "export")["result"]["report"]["groups"]
        ensure(len(groups) == len(ROLES))
        # Look up the grading key only after all submissions, so that a correct
        # lookup is recorded even if the action chooser could not answer.
        keys = {
            (role, q): cause for role, items in CASES.items() for q, cause, _ in items
        }
        correct = Counter(
            (role, arm)
            for arm, role, q, hits, _ in self.lookups
            if hits == [keys[role, q]]
        )
        supported = Counter(
            (role, arm)
            for arm, role, q, hits, card in self.lookups
            if hits == [keys[role, q]] and card
        )
        report = {}
        for group in groups:
            ensure(
                group["mode"] == "synthetic"
                and group["paired"] == 2
                and group["baseline_first"] == 1
            )
            report[group["role"]] = {}
            for arm in ARMS:
                result = group["arms"][arm]
                ensure(
                    result["tasks"] == TOTAL == result["submitted"] + result["skipped"]
                )
                if not self.shared:
                    ensure(not result["exact_card"] and not result["submitted"])
                # Deliberately omit placeholder effort, reported productivity,
                # clock readings and any identity or record from the output.
                report[group["role"]][arm] = {
                    k: result[k]
                    for k in (
                        "tasks",
                        "submitted",
                        "exact",
                        "exact_card",
                        "independent",
                        "wrong_cause",
                        "wrong_action",
                        "unsafe",
                        "skipped",
                    )
                }
                pair = (group["role"], arm)
                entry = report[group["role"]][arm]
                entry["lookup_exact"] = correct[pair]
                entry["lookup_exact_with_card"] = supported[pair]
                ensure(
                    entry["independent"]
                    <= entry["exact_card"]
                    <= supported[pair]
                    <= correct[pair]
                )
        return report


def main():
    without = Simulation(False).run_all()
    with_cards = Simulation(True).run_all()
    revised = Simulation(True)
    revised.feedback.approve_example()
    corrected = revised.run_all()
    revised.feedback.act("withdraw")
    ensure(not revised.feedback.bridge("user2"))
    for role in ROLES:
        for arm in ARMS:
            ensure(
                without[role][arm]["lookup_exact"]
                == with_cards[role][arm]["lookup_exact"]
            )
            if role != "销售" or arm == "baseline":
                ensure(corrected[role][arm] == with_cards[role][arm])
    ensure(
        corrected["销售"]["candidate"]["lookup_exact"]
        > with_cards["销售"]["candidate"]["lookup_exact"]
    )
    print(
        json.dumps(
            {
                "synthetic": True,
                "production_approved": False,
                "real_participants": 0,
                "unique_training_prompts": len(ROLES) * TOTAL // 2,
                "orderings_per_role": 2,
                "arms": ["V16", "V18"],
                "policy": "one matching card and a unique positive bigram winner, else skip",
                "without_cards": without,
                "with_cards": with_cards,
                "reviewed_sales_example": corrected,
                "withdrawal_checked": True,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
