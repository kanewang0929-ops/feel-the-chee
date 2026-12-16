"""Review-only mixed model: Joy V3 adaptive ensemble and Kane's exact older V2.

The archived original source is fingerprinted before any training. 100 full
independent chronological cycles use the same batch seed, production ticket
stream, and bounded SPSA mechanics for both model families. Joy ensembles
all 100; Kane preserves V2's fixed final cycle. Not a live publication module.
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
ROUTES = {"joy": "ensemble", "kane": "production"}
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


def build_candidate(research, report):
    """Research state package; only these routes define the proposed pair."""
    if len(research.checkpoints) != 100 or report["completedCycles"] != 100:
        raise ValueError("Require all 100 cycles")
    return {
        "schemaVersion": 1, "status": "review_only", "automaticPromotion": False,
        "archive": report["archive"], "batchId": report["batchId"],
        "engineDigest": report["productionEngineDigest"],
        "agents": {
            "joy": {"version": v3.VERSION, "family": current.MODEL_FAMILIES["joy"],
                    "route": ROUTES["joy"], "weights": report["final"]["joy"]["weights"],
                    "states": [cp["agents"]["joy"] for cp in research.checkpoints],
                    "stateHashes": report["final"]["joy"]["checkpointHashes"]},
            "kane": {"version": legacy.MODEL_VERSION, "family": legacy.MODEL_FAMILIES["kane"],
                     "route": ROUTES["kane"], "engineDigest": LEGACY_ENGINE,
                     "sourceCommit": LEGACY_COMMIT, "selectedCycle": 100,
                     "state": research.checkpoints[-1]["agents"]["kane"],
                     "stateHash": research.checkpoints[-1]["modelHashes"]["kane"]},
        },
    }


def candidate_probabilities(package):
    """Validated inference route for offline research only, with no live writes."""
    verify_engines()
    if (package["status"] != "review_only" or package["automaticPromotion"] is not False
            or package["engineDigest"] != protocol.engine_digest()
            or set(package["agents"]) != set(protocol.AGENTS)):
        raise ValueError("Invalid mixed research package")
    j, k = (package["agents"][n] for n in protocol.AGENTS)
    expected = package["archive"]["validDrawCount"]
    if (j["version"] != v3.VERSION or j["family"] != current.MODEL_FAMILIES["joy"] or j["route"] != "ensemble"
            or k["version"] != legacy.MODEL_VERSION or k["family"] != legacy.MODEL_FAMILIES["kane"]
            or k["route"] != "production" or k["selectedCycle"] != 100
            or k["engineDigest"] != LEGACY_ENGINE or k["sourceCommit"] != LEGACY_COMMIT
            or len(j["states"]) != 100 or len(j["stateHashes"]) != 100):
        raise ValueError("Unexpected family routing")
    for i, state in enumerate(j["states"], 1):
        current.validate_state(state)
        if (state["name"] != "joy" or state["modelVersion"] != current.MODEL_VERSION
                or state["observations"] != expected or protocol.digest(state) != j["stateHashes"][i-1]
                or state["seed"] != current.initial_state("joy", seed_for(package["batchId"], i))["seed"]):
            raise ValueError("Invalid Joy checkpoint")
    s = k["state"]
    legacy.validate_state(s)
    if (s["name"] != "kane" or s["observations"] != expected or protocol.digest(s) != k["stateHash"]
            or s["seed"] != legacy.initial_state("kane", seed_for(package["batchId"], 100))["seed"]):
        raise ValueError("Invalid Kane final checkpoint")
    joy = v3.average({a: [current.distribution(s, a) for s in j["states"]] for a in current.AREAS}, j["weights"])
    kane = {a: legacy.distribution(s, a) for a in legacy.AREAS}
    return {"joy": joy, "kane": kane}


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
    candidate = build_candidate(research, result)
    probabilities = candidate_probabilities(candidate)
    rows = []
    for name, role in ROUTES.items():
        a, b = result["agents"][name][role], baseline["agents"][name]["production"]
        rows.append({"agent": name, "version": candidate["agents"][name]["version"], "role": role,
                     "engineDigest": LEGACY_ENGINE if name == "kane" else engine,
                     "family": candidate["agents"][name]["family"], "candidate": a, "currentProduction": b,
                     "equalEnsemble": result["agents"][name]["equalEnsemble"],
                     "sampledRandom": result["agents"][name]["random"],
                     "deltaMeanHits": a["meanHits"]-b["meanHits"], "deltaMeanNll": a["meanNll"]-b["meanNll"]})
    # The original Phase 7 report and memory are deliberately not modified.
    report = {"schemaVersion": 1, "status": "review_only", "automaticPromotion": False,
              "approvalRequired": True, "batchId": batch_seed, "archive": archive,
              "completedCycles": result["completedCycles"], "scoredDraws": result["scoredDraws"],
              "warmupDraws": result["warmupDraws"], "fairReference": result["fairReference"],
              "productionEngineDigest": engine, "legacyEngineDigest": LEGACY_ENGINE,
              "legacySourceCommit": LEGACY_COMMIT, "mixedResearchDigest": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "phase7ReportDigest": protocol.digest(baseline), "routes": rows,
              "legacyLiveCohorts": cohort_snapshot(evaluation),
              "liveHistorySnapshot": result["liveHistorySnapshot"], "traceDigest": result["traceDigest"],
              "checkpointsDigest": result["checkpointsDigest"], "candidateDigest": protocol.digest(candidate),
              "candidateProbabilityDigest": protocol.digest(probabilities),
              "scope": "historical_research_not_prospective_evidence"}
    output.mkdir(parents=True, exist_ok=True)
    v3.write_atomic(output / "candidate.json", candidate)
    v3.write_atomic(output / "checkpoints.json", research.checkpoints)
    v3.write_atomic(output / "trace.json", research.rows)
    v3.write_atomic(output / "mixed-comparison.json", report)
    return report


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
