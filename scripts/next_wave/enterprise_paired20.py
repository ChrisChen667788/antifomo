"""Run V19 and V20 in process on the same synthetic exercises. No external model."""

from statistics import median
from time import perf_counter_ns

from enterprise_finder import search
from enterprise_practicum import ARMS, LABELS, ROLES, TOTAL, VERSIONS
from enterprise_practicum_rehearsal import Simulation
from forecast_io import Parser, ensure, run

GENERATIONS = {"baseline": 19, "candidate": 20}


def _rate(n, d):
    return round(100 * n / d, 2) if d else None


class Paired(Simulation):
    """Use the existing display-only chooser, public operations and server grading."""

    def __init__(self, shared):
        super().__init__(shared)
        self.latency = {}

    def ctx(self, who="editor"):
        return {**super().ctx(who), "_generation": 20}

    def lookup(self, arm, text, role):
        self.calls.append((arm, text, role))
        source = {
            "_generation": GENERATIONS[arm],
            "_lessons": {
                "projects": [{k: True} for k in LABELS] if self.shared else [],
                "limited": False,
            },
        }
        # Match by actor and question, never by position in the overall schedule.
        times = self.latency.setdefault((self.actor, role, text), {})
        ensure(arm not in times)
        start = perf_counter_ns()
        found = search(source, text, role)
        times[arm] = perf_counter_ns() - start
        self.lookups.append(
            (arm, role, text, sorted(found["routes"]), bool(found["cards"]))
        )
        return found

    def measure(self):
        scores = self.run_all()
        report = self.act("admin", "export")["result"]["report"]
        ensure(report["arms"] == VERSIONS[20])
        for group in report["groups"]:
            role = group["role"]
            entries = scores[role]
            times = [v for (_, r, _), v in self.latency.items() if r == role]
            ensure(len(times) == TOTAL and all(set(t) == set(ARMS) for t in times))
            for arm in ARMS:
                a = entries[arm]
                errors = group["paired_changes"]["errors"][arm]
                a.update(
                    independent_pct=_rate(a["independent"], a["tasks"]),
                    errors=errors,
                    submitted_error_pct=_rate(errors, a["submitted"]),
                    search_median_ms=median(t[arm] for t in times) / 1e6,
                )
            before, after = (entries[a] for a in ARMS)
            entries["paired"] = group["paired"]
            entries["baseline_first"] = group["baseline_first"]
            entries["change"] = {
                "independent_pp": group["change_pp"],
                "submitted_error_pp": round(
                    after["submitted_error_pct"] - before["submitted_error_pct"], 2
                )
                if before["submitted"] and after["submitted"]
                else None,
                "median_matched_search_delta_ms": median(
                    t["candidate"] - t["baseline"] for t in times
                )
                / 1e6,
            }
        return scores


def rehearse():
    return {
        "schema": "af.synthetic.paired.20",
        "mode": "synthetic",
        "versions": VERSIONS[20].copy(),
        "scripted_exact_lookup": False,
        "scripted_clock": True,
        "timing": "perf_counter_ns around local search only, including cold calls",
        "policy": "one card and unique positive bigram winner, otherwise skip",
        "unique_training_prompts": len(ROLES) * TOTAL // 2,
        "synthetic_accounts_per_fixture": len(ROLES) * 2,
        "real_participants": 0,
        "human_time_s": None,
        "human_outcomes": None,
        "organizational_roi": None,
        "production_approved": False,
        "with_cards": Paired(True).measure(),
        "without_cards": Paired(False).measure(),
    }


def main():
    Parser(description=__doc__, allow_abbrev=False).parse_args()
    return rehearse()


if __name__ == "__main__":
    run(main)
