"""Review-only mixed model: Joy V3 adaptive ensemble and Kane's exact older V2.

The archived original source is fingerprinted before any training. 100 full
independent chronological cycles use the same batch seed, production ticket
stream, and bounded SPSA mechanics for both model families. Both agents ensemble
all 100; Kane retains its archived V2 base engine. Not a live publication module.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path

import numpy as np

from . import quantum_models as current, quantum_protocol as protocol
from . import quantum_v3 as v3
from .run_simulation_batch import seed_for
from research_engines.legacy_7f5b4624.scripts import quantum_models as legacy
from research_engines.legacy_7f5b4624.scripts import quantum_protocol as legacy_protocol

LEGACY_ENGINE = "7f5b4624cfeeceba53de16a9a02f64b924807e528007faf680c66346e02f71a5"
LEGACY_COMMIT = "685060667710738db217a09b7b89c6b4b7923f75"
ROUTES = {"joy": "ensemble", "kane": "ensemble"}
EXPERIMENT = "phase7-mixed-all100"
FAMILIES = {"joy": current, "kane": legacy}


def verify_engines():
    if legacy_protocol.engine_digest() != LEGACY_ENGINE:
        raise ValueError("Archived Kane engine fingerprint mismatch")
    if legacy.MODEL_VERSION != current.MODEL_VERSION or legacy.MODEL_FAMILIES != current.MODEL_FAMILIES:
        raise ValueError("Unexpected archived Kane family or model version")


def mixed_cycle(draws, batch_seed, cycle, research=None):
    seed = seed_for(batch_seed, cycle)
    states = {n: FAMILIES[n].initial_state(n, seed) for n in protocol.AGENTS}
    probs = {n: {a: np.empty((len(draws), size)) for a, (size, _) in current.LIMITS.items()}
             for n in protocol.AGENTS}
    losses = {n: np.empty(len(draws)) for n in protocol.AGENTS}
    chain = None
    for i, d in enumerate(draws):
        issue, date = d["issue"], d["date"]
        pre, forecasts = {}, {}
        for n, s in states.items():
            if s["observations"] != i:
                raise ValueError("Nonchronological model state")
            ts = int(protocol.digest([seed, n, issue, date])[:16], 16)
            forecasts[n], pre[n] = FAMILIES[n].make_prediction(n, s, issue, date, ts)
            for a in current.AREAS:
                probs[n][a][i] = pre[n][a]
        if research is not None:
            research.before(i, pre, forecasts, seed, states)
        seal = protocol.digest([chain, cycle, i, issue, date, pre, forecasts])
        # Draw numbers are not passed to inference or learning until after seal.
        actual = {a: d[a] for a in current.AREAS}
        for n, s in states.items():
            learned = FAMILIES[n].train_on_draw(s, actual, pre[n])
            losses[n][i] = learned["negativeLogLikelihoodBefore"]
        chain = protocol.digest([seal, actual, {n: float(losses[n][i]) for n in states}])
        if research is not None:
            research.after(i, actual, {n: float(losses[n][i]) for n in states})
    cp = {"cycle": cycle, "seed": seed, "agents": states, "replayDigest": chain,
          "modelHashes": {n: protocol.digest(s) for n, s in states.items()}}
    return cp, probs, losses


def _worker(args):
    return mixed_cycle(*args)


def build_candidate(checkpoints, report):
    """Research state package, with distinct 100-checkpoint ensembles."""
    if len(checkpoints) != 100 or report["completedCycles"] != 100:
        raise ValueError("Require all 100 cycles")
    agents = {}
    for name in protocol.AGENTS:
        model = FAMILIES[name]
        agents[name] = {
            "version": v3.VERSION if name == "joy" else legacy.MODEL_VERSION,
            "ensembleVersion": v3.VERSION, "baseVersion": model.MODEL_VERSION,
            "family": model.MODEL_FAMILIES[name], "route": ROUTES[name],
            "checkpointCount": 100, "weights": report["final"][name]["weights"],
            "states": [cp["agents"][name] for cp in checkpoints],
            "stateHashes": report["final"][name]["checkpointHashes"],
            "engineDigest": LEGACY_ENGINE if name == "kane" else report["productionEngineDigest"],
        }
    agents["kane"]["sourceCommit"] = LEGACY_COMMIT
    return {"schemaVersion": 2, "status": "review_only", "automaticPromotion": False,
            "archive": report["archive"], "batchId": report["batchId"],
            "engineDigest": report["productionEngineDigest"], "agents": agents}


def candidate_probabilities(package):
    """Both families use all 100 validated states; never touch live records."""
    verify_engines()
    if (package.get("schemaVersion") != 2 or package["status"] != "review_only"
            or package["automaticPromotion"] is not False
            or package["engineDigest"] != protocol.engine_digest()
            or set(package["agents"]) != set(protocol.AGENTS)):
        raise ValueError("Invalid mixed research package")
    expected = package["archive"]["validDrawCount"]
    result = {}
    for name in protocol.AGENTS:
        item, model = package["agents"][name], FAMILIES[name]
        expected_version = v3.VERSION if name == "joy" else legacy.MODEL_VERSION
        expected_engine = LEGACY_ENGINE if name == "kane" else package["engineDigest"]
        if (item["version"] != expected_version or item.get("ensembleVersion") != v3.VERSION
                or item.get("baseVersion") != model.MODEL_VERSION
                or item["family"] != model.MODEL_FAMILIES[name] or item["route"] != "ensemble"
                or item.get("checkpointCount") != 100 or item.get("engineDigest") != expected_engine
                or "selectedCycle" in item or "state" in item or "stateHash" in item
                or len(item["states"]) != 100 or len(item["stateHashes"]) != 100
                or (name == "kane" and item.get("sourceCommit") != LEGACY_COMMIT)):
            raise ValueError("Unexpected family routing")
        for i, state in enumerate(item["states"], 1):
            model.validate_state(state)
            if (state["name"] != name or state["modelVersion"] != model.MODEL_VERSION
                    or state["observations"] != expected or protocol.digest(state) != item["stateHashes"][i-1]
                    or state["seed"] != model.initial_state(name, seed_for(package["batchId"], i))["seed"]):
                raise ValueError("Invalid family checkpoint")
        result[name] = v3.average({a: [model.distribution(s, a) for s in item["states"]]
                                   for a in model.AREAS}, item["weights"])
    return result


def cohort_snapshot(evaluation):
    """No pooling of past live records with historical research scores."""
    rows = []
    for c in evaluation["cohorts"]:
        if c["identity"]["versions"].get("kane") != legacy.MODEL_VERSION:
            continue
        k = c["agents"]["kane"]
        rows.append({"engineDigest": c["identity"]["engineDigest"], "modelVersion": legacy.MODEL_VERSION,
                     "scoredDraws": c["drawCount"], "totalHits": k["totalHits"],
                     "meanHits": k["meanTotalHits"], "meanNll": k["meanNegativeLogLikelihood"],
                     "issues": [r["issue"] for r in c["rows"]]})
    return rows


def run(archive_path, output, batch_seed, *, baseline, evaluation, workers=1):
    verify_engines()
    if output.exists() and any(output.iterdir()):
        raise ValueError("Use a new empty research output directory")
    draws = protocol.load_archive(archive_path)
    archive = protocol.archive_metadata(draws)
    engine = protocol.engine_digest()
    if (baseline["archive"] != archive or baseline["batchId"] != batch_seed
            or baseline["productionEngineDigest"] != engine or baseline["completedCycles"] != 100
            or baseline["status"] != "research_only" or evaluation["archive"] != archive):
        raise ValueError("Baseline evidence does not match archive, seed or engine")
    research = v3.Research(draws, batch_seed)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(_worker, ((draws, batch_seed, i) for i in range(1, 100)), chunksize=1):
            research.accept(result)
            print(f"Completed mixed cycle {len(research.checkpoints)}/100", flush=True)
    research.accept(mixed_cycle(draws, batch_seed, 100, research))
    print("Completed mixed cycle 100/100", flush=True)
    verify_engines()
    if protocol.engine_digest() != engine:
        raise ValueError("Production engine changed during review replay")
    result = research.finish(archive, engine, evaluation=evaluation)
    return write_review(output, research.checkpoints, research.rows, result, baseline, evaluation,
                        evidence_mode="fresh_full_replay")


def write_review(output, checkpoints, trace, result, baseline, evaluation, *, evidence_mode):
    """Assemble a new selection from the complete, already-produced evidence."""
    if (result["archive"] != baseline["archive"] or evaluation["archive"] != result["archive"]
            or result["batchId"] != baseline["batchId"]
            or result["productionEngineDigest"] != protocol.engine_digest()
            or result["completedCycles"] != 100 or len(checkpoints) != 100
            or len(trace) != result["scoredDraws"]
            or protocol.digest(checkpoints) != result["checkpointsDigest"]
            or protocol.digest(trace) != result["traceDigest"]):
        raise ValueError("Incomplete or mismatched replay evidence")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Use a new empty research output directory")
    for i, cp in enumerate(checkpoints, 1):
        if cp["cycle"] != i or cp["seed"] != seed_for(result["batchId"], i):
            raise ValueError("Invalid checkpoint chronology")
    for i, row in enumerate(trace, result["warmupDraws"]):
        if row["trainingDrawCount"] != i or protocol.digest(row["forecast"]) != row["forecastHash"]:
            raise ValueError("Invalid forecast trace")
    # Independently check the reported score totals against the immutable trace.
    for name in protocol.AGENTS:
        for role in v3.ROLES:
            scores = result["agents"][name][role]
            if (sum(row["scores"][name][role]["hits"] for row in trace) != scores["totalHits"]
                    or not np.isclose(sum(row["scores"][name][role]["nll"] for row in trace)
                                      / len(trace), scores["meanNll"], rtol=1e-12, atol=1e-12)):
                raise ValueError("Replay scores mismatch")
    candidate = build_candidate(checkpoints, result)
    probabilities = candidate_probabilities(candidate)
    for name in protocol.AGENTS:
        for a in current.AREAS:
            if not np.allclose(probabilities[name][a], result["final"][name]["probabilities"][a],
                               rtol=1e-12, atol=1e-12):
                raise ValueError("Final ensemble probability mismatch")
    rows = []
    for name, role in ROUTES.items():
        a, b = result["agents"][name][role], baseline["agents"][name]["production"]
        item = candidate["agents"][name]
        rows.append({"agent": name, "version": item["version"], "role": role,
                     "ensembleVersion": item["ensembleVersion"], "baseVersion": item["baseVersion"],
                     "checkpointCount": item["checkpointCount"], "engineDigest": item["engineDigest"],
                     "family": item["family"], "candidate": a, "currentProduction": b,
                     "equalEnsemble": result["agents"][name]["equalEnsemble"],
                     "sampledRandom": result["agents"][name]["random"],
                     "weightRange": [min(item["weights"]), max(item["weights"])],
                     "deltaMeanHits": a["meanHits"]-b["meanHits"], "deltaMeanNll": a["meanNll"]-b["meanNll"]})
    report = {"schemaVersion": 2, "experimentId": EXPERIMENT,
              "status": "review_only", "automaticPromotion": False,
              "approvalRequired": True, "batchId": result["batchId"], "archive": result["archive"],
              "completedCycles": result["completedCycles"], "scoredDraws": result["scoredDraws"],
              "warmupDraws": result["warmupDraws"], "fairReference": result["fairReference"],
              "productionEngineDigest": result["productionEngineDigest"], "legacyEngineDigest": LEGACY_ENGINE,
              "legacySourceCommit": LEGACY_COMMIT, "mixedResearchDigest": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "phase7ReportDigest": protocol.digest(baseline), "routes": rows,
              "legacyLiveCohorts": cohort_snapshot(evaluation),
              "liveHistorySnapshot": result["liveHistorySnapshot"], "traceDigest": result["traceDigest"],
              "checkpointsDigest": result["checkpointsDigest"], "candidateDigest": protocol.digest(candidate),
              "candidateProbabilityDigest": protocol.digest(probabilities), "evidenceMode": evidence_mode,
              "scope": "historical_research_not_prospective_evidence"}
    output.mkdir(parents=True, exist_ok=True)
    v3.write_atomic(output / "candidate.json", candidate)
    v3.write_atomic(output / "checkpoints.json", checkpoints)
    v3.write_atomic(output / "trace.json", trace)
    v3.write_atomic(output / "mixed-comparison.json", report)
    return report


def rebuild_verified(output, baseline, prior, checkpoints, trace, evaluation):
    """Reuse the archived-engine replay already matched against Phase 7."""
    verify_engines()
    if (prior["legacyEngineDigest"] != LEGACY_ENGINE or prior["legacySourceCommit"] != LEGACY_COMMIT
            or prior["phase7ReportDigest"] != protocol.digest(baseline)
            or prior["checkpointsDigest"] != baseline["checkpointsDigest"]
            or prior["traceDigest"] != baseline["traceDigest"]
            or prior["archive"] != baseline["archive"] or prior["batchId"] != baseline["batchId"]
            or prior["completedCycles"] != 100 or prior["status"] != "review_only"):
        raise ValueError("Prior archived-engine replay does not match baseline evidence")
    return write_review(output, checkpoints, trace, baseline, baseline, evaluation,
                        evidence_mode="reused_verified_matched_replay")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--evaluation", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args()
    baseline = json.loads(args.baseline.read_text())
    run(args.archive, args.output_dir, baseline["batchId"], baseline=baseline,
        evaluation=json.loads(args.evaluation.read_text()), workers=args.workers)


if __name__ == "__main__":
    main()
