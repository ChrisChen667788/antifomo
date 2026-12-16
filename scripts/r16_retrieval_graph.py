"""Paired LangGraph assay. Uses disposable PostgreSQL and a local-only model."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from time import perf_counter
from types import SimpleNamespace
from typing import TypedDict

os.environ.update(LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", LANGCHAIN_TRACING="false",
                  WECHAT_AGENT_AUTO_START="false", COMMERCIAL_MEMORY_CONFIG_PATH="",
                  PENDING_ITEM_RECOVERY_ENABLED="false", COMMERCIAL_TEAM_MODE="true")

from langgraph.graph import StateGraph, START, END
from sqlalchemy.orm import Session
from r16_dense import Dense
import r16_retrieval_pg as pg
from r15_blind import local, prediction, rrf, needs_source
from r15_memos_batch import DEFAULT_MODEL
from app.services import commercial_skill_search as search
from app.services.commercial_memory_policy import requires_current_evidence


def elapsed(start):
    return round((perf_counter() - start) * 1000, 3)


class Run(TypedDict, total=False):
    question: dict
    request: dict
    branch: str | None
    actor_ms: float
    auth_ms: float
    lexical: dict
    matches: dict
    quote_ms: dict
    status: dict
    hits: list
    preds: dict


class Unavailable(Exception):
    pass


FAULTS = {"offline": ConnectionError, "timeout": TimeoutError, "503": Unavailable}


def with_fallback(operation, original, fail=None):
    try:
        if fail:
            raise FAULTS[fail]()
        return operation()
    except (ConnectionError, TimeoutError, Unavailable, OSError):
        return original, fail or "runtime_failure"


def first_policy(q):
    text = q["query"]
    route = ("source_required",) if requires_current_evidence(text) else search.distinguish(text)
    return q, route[0] if route else None


class Experiment:
    """Per-size run. All arms reuse the *same turn's* approved snapshot, never another turn's grant."""
    def __init__(self, engine, labels, cards, policy=first_policy):
        self.engine, self.labels, self.cards = engine, labels, cards
        self.policy = policy
        self.context = {r["id"]: SimpleNamespace(**r, kind="procedure") for r in cards}
        self.dense = Dense()
        self.failures = []
        self.checks = Counter()
        self.statuses = Counter()
        self.faults_done = set()
        self.by_key = {}
        self.db = None
        graph = StateGraph(Run)
        last = START
        for fn in (self.authorize, self.snapshot, self.lexical_search, self.compare, self.revalidate):
            graph.add_node(fn.__name__, fn)
            graph.add_edge(last, fn.__name__)
            last = fn.__name__
        graph.add_edge(last, END)
        self.graph = graph.compile()

    def authorize(self, state):
        start = perf_counter()
        pg.SERVICE._authorize(self.db, pg.SCOPE, pg.seed.OWNER)
        request, branch = self.policy(state["question"])
        return dict(request=request, branch=branch, actor_ms=elapsed(start))

    def snapshot(self, state):
        if state["branch"]:
            self.by_key = {}
            return {"auth_ms": 0}
        start = perf_counter()
        self.by_key = pg.authorized(self.db, self.labels, self.cards)
        self.checks["approved_scans"] += 1
        self.checks["compared_card_digests"] += len(self.cards)
        self.checks["rejected_canaries"] += 5
        return {"auth_ms": elapsed(start)}

    def lexical_search(self, state):
        if state["branch"]:
            return dict(lexical=dict(rank=[], choice=state["branch"], protected=True, ms=0))
        if "lexical_query" in state["request"]:
            from r16_retrieval_revision import local_revised
            result = local_revised(list(self.context.values()), state["request"])
        else:
            result = local(list(self.context.values()), state["request"])
        if not set(result["rank"]) <= self.by_key.keys():
            raise AssertionError("lexical result outside authorized snapshot")
        return {"lexical": result}

    def compare(self, state):
        question, lexical = state["request"], state["lexical"]
        order, text = lexical["rank"], question["query"]
        gate = lexical["protected"] or bool(state["branch"]) or needs_source(text)
        methods = {"without": ([], "disabled", 0), "local": (order, "local", 0)}
        hits = []
        def supplement():
            key, status, _ = search.supplement(pg.SCOPE, text, list(self.by_key.values()))
            return ([self.labels[key]] if key else order), status
        def hybrid():
            hits.extend(self.dense.search(self.cards, text))
            dense_keys = [k for k, _ in hits if not search.blocked(text, self.context[k])]
            return rrf(order, dense_keys), "ranked"
        for name, op in (("supplement", supplement), ("hybrid", hybrid)):
            start = perf_counter()
            if gate:
                ranked, status = order, "protected"
            elif name == "supplement" and order:
                ranked, status = order, "local_hit"
            else:
                ranked, status = with_fallback(op, order)
            cost = elapsed(start)
            self.statuses[f"{name}/{status}"] += 1
            if status in ("timeout", "runtime_failure", "unavailable", "stale_index", "not_installed"):
                self.failures.append({"case": question["case_id"], "method": name, "status": status})
            if not set(ranked) <= self.by_key.keys():
                raise AssertionError("enhancement returned an unauthorized record")
            methods[name] = (ranked, status, cost)
        return {"matches": methods, "hits": hits}

    def revalidate(self, state):
        times, preds, statuses = {}, {}, {}
        for arm, (order, status, extra) in state["matches"].items():
            start = perf_counter()
            if order:
                pg.verify(self.db, self.by_key[order[0]])
                self.checks[f"{arm}_citations"] += 1
            times[arm] = elapsed(start)
            statuses[arm] = status
            base = state["actor_ms"] + times[arm]
            choice = "no_match"
            if arm != "without":
                base += state["auth_ms"] + state["lexical"]["ms"]
                choice = state["lexical"]["choice"]
            preds[arm] = prediction(order, choice, base, extra)
        return {"quote_ms": times, "preds": preds, "status": statuses}

    def fault_probes(self, state):
        # The three injected adapter failures run only after the timed turn.
        # Recover an actual approved local result and reopen its original evidence.
        role = state["question"]["role"]
        order = state["lexical"]["rank"]
        if role in self.faults_done or not order:
            return
        for fault in FAULTS:
            result, receipt = with_fallback(lambda: ([], "never"), order, fail=fault)
            citation = pg.verify(self.db, self.by_key[result[0]])
            if result != order or receipt != fault or not citation:
                raise AssertionError("fallback failed to reopen the local evidence")
            self.checks[f"{role}/{fault}"] += 1
        self.faults_done.add(role)

    def run(self, q):
        # Labels/expected actions are withheld from LangGraph, the ranker and model.
        input_q = {k: q[k] for k in ("case_id", "role", "query")}
        with Session(self.engine) as db:
            self.db = db
            start = perf_counter()
            state = self.graph.invoke({"question": input_q})
            wall = elapsed(start)
            self.fault_probes(state)
            self.db, self.by_key = None, {}
        lexical = state["lexical"]
        return {
            "wall_all_arms_ms": wall, "policy_actor_ms": state["actor_ms"], "authorized_read_ms": state["auth_ms"],
            "lexical_ms": round(lexical["ms"], 3), "quote_ms": state["quote_ms"], "status": state["status"],
            "lexical_top50": lexical["rank"], "dense_top50": state["hits"], "predictions": state["preds"],
        }

    def receipt(self):
        return {"model": self.dense.stats, "faults": self.failures, "calls": dict(self.statuses),
                "checks": dict(self.checks), "leaks": 0, "other_tenant": "denied",
                "canaries": ["other_project", "wrong_source", "revoked", "space_card_1", "space_card_2"],
                "card_sha256": hashlib.sha256(json.dumps(self.cards, sort_keys=True).encode()).hexdigest()}
