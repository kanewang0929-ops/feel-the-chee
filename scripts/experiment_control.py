"""Predeclared quantum challenger experiment and evidence-gated release policy.

No training occurs here. The only parameter updates remain inside the
chronological replay runner. The live publisher calls this module to validate
packages, compare sealed research forecasts, and apply reviewed policy actions.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path

import numpy as np

if __package__:
    from . import quantum_models as models, quantum_protocol as protocol
else:
    import quantum_models as models
    import quantum_protocol as protocol

POLICY_NAME = "joy-kane-release-policy.json"
TRIAL_ID = "quantum-v21-learning-smoothing-20261201"
BASE = models.MODEL_VERSION
CANDIDATE = models.CHALLENGER_VERSION
HORIZON = 100
ALPHA = 0.0125  # two agents x two fair-draw statistical gates
SIGN_BET = 0.5
UNIFORM_NLL = math.log(math.comb(35, 5) * math.comb(12, 2))
REVIEW_PREFIX = "https://github.com/kanewang0929-ops/feel-the-chee/pull/"


def specification() -> dict:
    return {"id": TRIAL_ID, "baselineVersion": BASE, "candidateVersion": CANDIDATE,
            "hypotheses": {"joy": {"parameter": "learningRate", "baseline": 0.04, "candidate": 0.02},
                           "kane": {"parameter": "uniformSmoothing", "baseline": 0.02, "candidate": 0.10}},
            "training": "same_100_chronological_cycles_matched_seeds_fixed_cycle_100",
            "horizon": HORIZON, "alphaPerGate": ALPHA, "signBet": SIGN_BET,
            "reviewRule": "first_100_paired_scored_draws_fixed_horizon",
            "promotion": "human_review_required"}


def validate_experiment(package: dict, draws: list[dict]) -> dict:
    e = package.get("challengerExperiment")
    if not isinstance(e, dict) or e.get("trial") != specification():
        raise ValueError("Missing or incompatible challenger experiment specification.")
    if (e.get("archiveSha256") != package["archive"]["sha256"]
            or e.get("engineDigest") != package["engineDigest"]
            or e.get("batchId") != package["batch"]["id"]
            or e.get("selectedCycle") != protocol.REQUIRED_CYCLES):
        raise ValueError("Challenger experiment provenance does not match the batch.")
    rows = e.get("cycles")
    if not isinstance(rows, list) or len(rows) != protocol.REQUIRED_CYCLES:
        raise ValueError("Challenger training must complete all 100 cycles.")
    expected = len(draws) - protocol.WARMUP_DRAWS
    seen = set()
    for i, row in enumerate(rows, 1):
        expected_seed = int.from_bytes(hashlib.sha256(f"{package['batch']['seed']}:{i}:{protocol.ENGINE_VERSION}".encode("utf-8")).digest()[:8], "big")
        if (row.get("cycle") != i or type(row.get("seed")) is not int or row["seed"] != expected_seed
                or row["seed"] in seen or row.get("drawsEvaluated") != expected
                or row.get("trainedDrawCount") != len(draws)
                or row.get("auditRows") != expected):
            raise ValueError("Incomplete, duplicate, or inconsistent challenger cycle.")
        seen.add(row["seed"])
        for name in protocol.AGENTS:
            for field in ("champion", "challenger"):
                metric = row[field][name]
                if (type(metric.get("totalHits")) is not int
                        or not 0 <= metric["totalHits"] <= 7 * expected
                        or not isinstance(metric.get("meanNll"), (int, float))
                        or not math.isfinite(metric["meanNll"]) or metric["meanNll"] < 0):
                    raise ValueError("Invalid challenger historical metrics.")
            for key in ("championHashes", "challengerHashes"):
                if not re.fullmatch(r"[a-f0-9]{64}", str(row[key][name])):
                    raise ValueError("Invalid model checkpoint digest.")
    agents = e.get("agents")
    if not isinstance(agents, dict) or set(agents) != set(protocol.AGENTS):
        raise ValueError("Both challenger model states are required.")
    for name in protocol.AGENTS:
        state = agents[name]
        models.validate_state(state)
        if (state["name"] != name or state["modelVersion"] != CANDIDATE
                or state["observations"] != len(draws)
                or protocol.digest(state) != rows[-1]["challengerHashes"][name]
                or protocol.digest(package["agents"][name]) != rows[-1]["championHashes"][name]
                or state["seed"] != package["agents"][name]["seed"]):
            raise ValueError("Challenger and champion must use the matched final cycle checkpoints.")
    return e


def historical_summary(experiment: dict) -> dict:
    rows = experiment["cycles"]
    n = len(rows)
    draws = sum(row["drawsEvaluated"] for row in rows)
    return {"batchId": experiment["batchId"], "cycleCount": n,
            "selectedCycle": experiment["selectedCycle"], "archiveSha256": experiment["archiveSha256"],
            "agents": {name: {role: {
                "meanHits": sum(row[role][name]["totalHits"] for row in rows) / draws,
                "meanNll": sum(row[role][name]["meanNll"] * row["drawsEvaluated"] for row in rows) / draws}
                for role in ("champion", "challenger")} for name in protocol.AGENTS},
            "scope": "historical_diagnostic_only"}


def _timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Release timestamp missing.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Release timestamp has no timezone.")
    return parsed


def validate_shadow(lock: dict) -> None:
    shadow = lock.get("shadow")
    if shadow is None:
        return
    if (not isinstance(shadow, dict) or shadow.get("trial") != specification()
            or set(shadow.get("agents", {})) != set(protocol.AGENTS)):
        raise ValueError("Unrecognized sealed challenger experiment.")
    release = lock.get("releasePolicy")
    if (not isinstance(release, dict) or set(release.get("selectedVersions", {})) != set(protocol.AGENTS)
            or not isinstance(release.get("actionHashes"), list)
            or any(not re.fullmatch(r"[a-f0-9]{64}", str(h)) for h in release["actionHashes"])):
        raise ValueError("Missing sealed release policy provenance.")
    for name in protocol.AGENTS:
        official = lock["agents"][name]
        alternate = shadow["agents"][name]
        if ({official["modelVersion"], alternate["modelVersion"]} != {BASE, CANDIDATE}
                or release["selectedVersions"][name] != official["modelVersion"]
                or official.get("seed") != alternate.get("seed")):
            raise ValueError("Sealed trial requires one of each matched model version.")
        for agent in (official, alternate):
            state = agent.get("state")
            models.validate_state(state)
            if (state["name"] != name or state["modelVersion"] != agent["modelVersion"]
                    or state["observations"] != lock["trainingDrawCount"]
                    or protocol.digest(state) != agent.get("stateDigest")):
                raise ValueError("Invalid sealed trial state.")
            prediction = agent["prediction"]
            if (prediction.get("targetIssue") != lock["issue"] or prediction.get("targetDate") != lock["date"]
                    or prediction.get("modelVersion") != state["modelVersion"]
                    or not isinstance(prediction.get("results"), list) or len(prediction["results"]) != 1):
                raise ValueError("Invalid sealed research-only forecast.")
            protocol.validate_ticket(prediction["results"][0])
            probs = agent.get("probabilities")
            if not isinstance(probs, dict) or set(probs) != {"front", "back"}:
                raise ValueError("Missing sealed trial probabilities.")
            for area, size in (("front", 35), ("back", 12)):
                v = probs[area]
                if (not isinstance(v, list) or len(v) != size
                        or any(type(p) not in (int, float) or not math.isfinite(p) or p <= 0 for p in v)
                        or not math.isclose(sum(v), 1.0, abs_tol=1e-9)):
                    raise ValueError("Invalid sealed trial probabilities.")
                if lock.get("engineDigest") == protocol.engine_digest() and not np.allclose(
                        v, models.distribution(state, area), rtol=1e-9, atol=1e-12):
                    raise ValueError("Sealed trial probabilities do not match model state.")


def nll(agent: dict, actual: dict) -> float:
    return -sum(models.ticket_log_probability(agent["probabilities"][area], actual[area])
                for area in ("front", "back"))


def fair_tail(n: int, hits: int) -> float:
    def area(size, picks):
        return np.array([math.comb(picks, k) * math.comb(size - picks, picks - k)
                         / math.comb(size, picks) for k in range(picks + 1)])
    single = np.convolve(area(35, 5), area(12, 2))
    pmf = np.array([1.0])
    for _ in range(n):
        pmf = np.convolve(pmf, single)
    return min(1.0, float(pmf[hits:].sum() / pmf.sum()))


def trial_metrics(rows: list[dict], name: str, engine: str) -> dict:
    # Freeze the first 100 actual paired observations. No repeated review
    # windows, no backfilled forecasts, and no best-seed selection.
    rows = rows[:HORIZON]
    n = len(rows)
    ch = sum(r["championHits"] for r in rows)
    alt = sum(r["challengerHits"] for r in rows)
    ch_loss = sum(r["championNll"] for r in rows)
    alt_loss = sum(r["challengerNll"] for r in rows)
    log_e = sum(math.log1p(SIGN_BET * ((r["challengerHits"] > r["championHits"]) -
                                      (r["challengerHits"] < r["championHits"]))) for r in rows)
    complete = n == HORIZON
    tail = fair_tail(n, alt) if complete else None
    # Under a fair independent draw, the signed hit difference is symmetric
    # conditional on the two presealed tickets, including adaptive selections.
    # This fixed-bet e-value is a conservative test of that fair-draw null.
    eligible = (complete and alt > ch and alt_loss < ch_loss and alt_loss < n * UNIFORM_NLL
                and tail <= ALPHA and log_e >= -math.log(ALPHA))
    evidence = protocol.digest({"trial": specification(), "engineDigest": engine, "agent": name, "rows": rows}) if complete else None
    return {"pairedDraws": n, "requiredDraws": HORIZON, "status": "eligible_for_review" if eligible else
            "not_qualified" if complete else "collecting", "eligible": bool(eligible),
            "championMeanHits": ch / n if n else None, "challengerMeanHits": alt / n if n else None,
            "championMeanNll": ch_loss / n if n else None, "challengerMeanNll": alt_loss / n if n else None,
            "uniformNll": UNIFORM_NLL, "randomMeanHits": 25 / 35 + 4 / 12,
            "fairTailP": tail, "pairedLogE": log_e if complete else None,
            "evidenceHash": evidence, "lastRecordedAt": rows[-1]["recordedAt"] if rows else None,
            "rows": rows}


def review_ledger(ledger: dict, engine: str) -> dict:
    rows = {name: [] for name in protocol.AGENTS}
    for event in ledger["scored"]:
        lock = ledger["locks"][event["predictionId"]]
        shadow = lock.get("shadow")
        if not shadow or lock.get("engineDigest") != engine or shadow.get("trial") != specification():
            continue
        for name in protocol.AGENTS:
            # Only baseline-as-official observations enter the fixed trial.
            if len(rows[name]) >= HORIZON or lock["agents"][name]["modelVersion"] != BASE:
                continue
            champion, alternate = lock["agents"][name], shadow["agents"][name]
            if alternate["modelVersion"] != CANDIDATE:
                raise ValueError("Unexpected challenger version in the prospective trial.")
            actual = event["actual"]
            rows[name].append({"issue": actual["issue"], "date": actual["date"],
                "predictionId": lock["predictionId"], "lockHash": protocol.digest(lock),
                "resultHash": event["eventHash"], "recordedAt": event["recordedAt"],
                "championHits": event[name]["bestTotalHits"],
                "challengerHits": protocol.score_ticket(alternate["prediction"]["results"][0], actual)["bestTotalHits"],
                "championNll": nll(champion, actual), "challengerNll": nll(alternate, actual)})
    return {name: trial_metrics(rows[name], name, engine) for name in protocol.AGENTS}


def apply_policy(policy: dict, reviews: dict, ledger: dict, engine: str, now: datetime) -> tuple[dict, list[str]]:
    if policy.get("schemaVersion") != 1 or policy.get("trialId") != TRIAL_ID or not isinstance(policy.get("actions"), list):
        raise ValueError("Invalid release policy file.")
    selected = {name: BASE for name in protocol.AGENTS}
    action_hashes = []
    promoted = set()
    previous_time = None
    for action in policy["actions"]:
        name = action.get("agent")
        kind = action.get("action")
        approved = _timestamp(action.get("approvedAt"))
        ref = action.get("reviewRef")
        if (name not in protocol.AGENTS or kind not in ("promote", "rollback")
                or action.get("engineDigest") != engine or approved > now
                or (previous_time is not None and approved < previous_time)
                or not isinstance(ref, str) or not re.fullmatch(re.escape(REVIEW_PREFIX) + r"[1-9]\d*", ref)
                or not isinstance(action.get("reason"), str) or not action["reason"].strip()):
            raise ValueError("Release action lacks valid engine, time or reviewed decision provenance.")
        previous_time = approved
        if kind == "promote":
            review = reviews[name]
            if (name in promoted or selected[name] != BASE or not review["eligible"]
                    or not review["evidenceHash"] or action.get("evidenceHash") != review["evidenceHash"]
                    or approved < _timestamp(review["lastRecordedAt"])):
                raise ValueError("Promotion requires the frozen qualified prospective evidence and explicit review.")
            promoted.add(name)
            selected[name] = CANDIDATE
        else:
            if selected[name] != CANDIDATE:
                raise ValueError("Rollback requires a previously approved promotion.")
            selected[name] = BASE
        action_hashes.append(protocol.digest(action))
    # Once a policy action has been used to seal a ticket, it cannot be
    # silently removed or rewritten; rollback is an appended decision.
    for lock in ledger["locks"].values():
        prior = (lock.get("releasePolicy") or {}).get("actionHashes", [])
        if action_hashes[:len(prior)] != prior:
            raise ValueError("Release policy rewrites previously sealed decision history.")
    return selected, action_hashes


def build_control(data: Path, ledger: dict, package: dict | None, now: datetime) -> dict:
    engine = protocol.engine_digest()
    base = {"schemaVersion": 1, "trial": specification(), "engineDigest": engine,
            "automaticPromotion": False, "selectedVersions": {name: BASE for name in protocol.AGENTS},
            "actionHashes": [], "historical": None, "reviews": {},
            "pendingShadowIssue": None, "status": "blocked"}
    try:
        reviews = review_ledger(ledger, engine)
        base["reviews"] = reviews
        path = Path(data) / POLICY_NAME
        policy = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
            "schemaVersion": 1, "trialId": TRIAL_ID, "actions": []}
        selected, hashes = apply_policy(policy, reviews, ledger, engine, now)
        base.update(selectedVersions=selected, actionHashes=hashes, actions=policy["actions"])
        if package and package.get("challengerExperiment"):
            base["historical"] = historical_summary(validate_experiment(package, protocol.load_archive(Path(data) / "draws.json")))
        active = ledger["active"]
        if active and active.get("shadow"):
            base["pendingShadowIssue"] = active["issue"]
        decided = {a["agent"] for a in policy["actions"] if a["action"] == "promote"}
        if any(r["eligible"] and name not in decided for name, r in reviews.items()):
            status = "review_required"
        elif all(r["pairedDraws"] == HORIZON for r in reviews.values()):
            status = "review_complete"
        elif base["historical"] or base["pendingShadowIssue"] or any(r["pairedDraws"] for r in reviews.values()):
            status = "collecting"
        else:
            status = "awaiting_batch"
        base.update(status=status, reason="Only reviewed release-policy actions may change official model versions.")
        if CANDIDATE in selected.values() and not (package and package.get("challengerExperiment")):
            # A ready base-only package can never bypass an approved selection.
            # Missing packages already block publication through the live gate.
            if package:
                raise ValueError("Approved challenger requires a matching 100-cycle package.")
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        base.update(status="blocked", reason=str(error))
    return base
