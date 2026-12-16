"""Explicitly approved all-100 mixed ensembles for production publication.

No live training; the only training takes place in the daily 100 replay cycles.
The historical V2 lock and evaluation paths remain readable without migration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import phase7_mixed as mixed, quantum_v3 as v3, quantum_protocol as protocol
from .run_simulation_batch import seed_for

ROOT = Path(__file__).resolve().parents[1]
APPROVAL_FILE = "phase7-production-approval.json"
ENGINE_VERSION = "quantum-chronological-ensemble-v3"
SELECTION = "all_100_bounded_probability_ensemble"
VERSIONS = {"joy": v3.VERSION, "kane": mixed.legacy.MODEL_VERSION + "+" + v3.VERSION}
BASE_ENGINES = {"joy": protocol.engine_digest(), "kane": mixed.LEGACY_ENGINE}
SCHEMA = 3


def _file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def approval(data):
    """Fail closed if the user-approved evidence or algorithms have changed."""
    data = Path(data)
    record = json.loads((data / APPROVAL_FILE).read_text())
    report = json.loads((data / "quantum-v3-mixed-comparison.json").read_text())
    mixed.verify_engines()
    expected = {"schemaVersion": 1, "status": "approved", "approvalDate": "2026-12-16",
                "approval": "User explicitly approved promotion after reviewing the all-100 comparison.",
                "automaticPromotion": False, "checkpointCount": 100, "versions": VERSIONS,
                "baseEngines": BASE_ENGINES, "comparisonDigest": protocol.digest(report),
                "ensembleSourceDigest": _file_hash(Path(v3.__file__)),
                "mixedSourceDigest": _file_hash(Path(mixed.__file__)),
                "publicationSourceDigest": _file_hash(Path(__file__)),
                "evaluationScope": "historical_only_no_prospective_superiority_claim"}
    if record != expected or report.get("experimentId") != mixed.EXPERIMENT or report.get("completedCycles") != 100:
        raise ValueError("Approved Phase 7 evidence or engine fingerprint mismatch.")
    return record


def engine_digest(record):
    # Keep base V2 fingerprints unchanged; distinguish the applied ensemble
    # algorithm and the explicit approval from every previous live cohort.
    return protocol.digest(["approved-mixed-ensemble-v3", record])


def identity(record):
    return {"engineDigest": engine_digest(record), "versions": dict(VERSIONS)}


def pack(candidate, report, loss_sums, record, source_commit):
    return {"schemaVersion": SCHEMA, "modelVersion": v3.VERSION, "engineVersion": ENGINE_VERSION,
            "engineDigest": engine_digest(record), "approvalDigest": protocol.digest(record),
            "batch": {"id": candidate["batchId"], "seed": candidate["batchId"], "status": "complete",
                      "cycleCount": 100, "completedCycles": 100, "selectedCycle": None,
                      "selectionPolicy": SELECTION}, "archive": candidate["archive"],
            "generatedAt": datetime.now(timezone.utc).isoformat(), "sourceCommit": source_commit,
            "candidate": candidate, "candidateDigest": protocol.digest(candidate),
            "report": report, "reportDigest": protocol.digest(report),
            "lossSums": loss_sums}


def validate_package(package, draws, record):
    if (package.get("schemaVersion") != SCHEMA or package.get("engineVersion") != ENGINE_VERSION
            or package.get("modelVersion") != v3.VERSION or package.get("engineDigest") != engine_digest(record)
            or package.get("approvalDigest") != protocol.digest(record)
            or package.get("archive") != protocol.archive_metadata(draws)):
        raise ValueError("Waiting for a complete approved ensemble package matching the current archive.")
    batch, candidate, report = package["batch"], package["candidate"], package["report"]
    if (batch != {"id": candidate["batchId"], "seed": candidate["batchId"], "status": "complete",
                  "cycleCount": 100, "completedCycles": 100, "selectedCycle": None, "selectionPolicy": SELECTION}
            or candidate["archive"] != package["archive"] or report["archive"] != package["archive"]
            or report["batchId"] != batch["id"] or report["completedCycles"] != 100
            or report["productionEngineDigest"] != BASE_ENGINES["joy"]
            or package["candidateDigest"] != protocol.digest(candidate)
            or package["reportDigest"] != protocol.digest(report)
            or report["specification"] != v3.SPEC):
        raise ValueError("Incomplete or mismatched Phase 7 replay evidence.")
    probabilities = mixed.candidate_probabilities(candidate)
    for name in protocol.AGENTS:
        item, final = candidate["agents"][name], report["final"][name]
        if (item["weights"] != final["weights"] or item["stateHashes"] != final["checkpointHashes"]
                or len(set(item["stateHashes"])) != 100
                or not np.allclose(item["weights"], v3.weights(package["lossSums"][name], len(draws)),
                                   rtol=1e-12, atol=1e-14)
                or any(not np.allclose(probabilities[name][area], final["probabilities"][area],
                                       rtol=1e-12, atol=1e-14) for area in mixed.current.AREAS)):
            raise ValueError("Approved checkpoint probability or adaptation mismatch.")
    return probabilities


def package_status(path, draws, record):
    if path is None or not path.exists():
        return None, {"status": "missing", "reason": "Waiting for the approved all-100 ensemble package."}
    try:
        package = json.loads(path.read_text())
        validate_package(package, draws, record)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        return None, {"status": "invalid", "reason": str(error)}
    return package, {**package["batch"], "status": "ready",
                     "reason": "Approved 100-checkpoint ensembles match the archive.",
                     "packageId": protocol.digest(package),
                     "modelVersion": package["modelVersion"], "engineVersion": ENGINE_VERSION,
                     "engineDigest": package["engineDigest"], "generatedAt": package["generatedAt"],
                     "archive": package["archive"], "agents": {
                         name: {"name": name, "modelVersion": VERSIONS[name], "modelFamily": item["family"],
                                "backend": "classical_statevector", "observations": len(draws),
                                "checkpointCount": 100, "baseEngineDigest": item["engineDigest"]}
                         for name, item in package["candidate"]["agents"].items()}}


def create_lock(package, draws, recorded_at, record):
    probabilities = validate_package(package, draws, record)
    package_id = protocol.digest(package)
    issue, date = protocol.next_target(draws[-1])
    agents = {}
    for name in protocol.AGENTS:
        item = package["candidate"]["agents"][name]
        seed = int(protocol.digest(["phase7-approved", package_id, name, issue, date])[:16], 16)
        # The seal stores the aggregate probabilities and all 100 checkpoint
        # hashes and weights, rather than duplicating 200 parameter vectors
        # in each official ledger entry. Full vectors stay in batch evidence.
        state = {"name": name, "modelVersion": VERSIONS[name], "modelFamily": item["family"],
                 "backend": "classical_statevector", "observations": len(draws),
                 "baseVersion": item["baseVersion"], "baseEngineDigest": item["engineDigest"],
                 "checkpointCount": 100, "checkpointHashes": item["stateHashes"],
                 "weights": item["weights"], "probabilityDigest": protocol.digest(probabilities[name])}
        prediction = {"modelVersion": VERSIONS[name], "modelFamily": item["family"],
                      "backend": state["backend"], "targetIssue": issue, "targetDate": date,
                      "results": [{**v3.ticket(probabilities[name], seed), "label": name.title()+" Main"}]}
        agents[name] = {"modelVersion": VERSIONS[name], "modelFamily": item["family"],
                        "state": state, "stateDigest": protocol.digest(state), "seed": seed,
                        "probabilities": probabilities[name], "prediction": prediction}
    lock = {"eventType": "prediction_locked", "modelVersion": v3.VERSION,
            "predictionId": protocol.digest(["phase7-approved", issue, date, package_id])[:24],
            "issue": issue, "date": date, "predictionLockedAt": recorded_at,
            "trainingDrawCount": len(draws), "trainingThroughIssue": draws[-1]["issue"],
            "trainingThroughDate": draws[-1]["date"], "historyDigest": protocol.digest(draws),
            "batchId": package["batch"]["id"], "packageId": package_id,
            "engineDigest": engine_digest(record), "trainingBatch": package["batch"], "agents": agents,
            "futureLeakage": False, "phase7Approval": record}
    validate_lock(lock)
    return lock


def validate_lock(lock):
    """Self-contained validation of the immutable ensemble seal, no retraining."""
    record, batch = lock["phase7Approval"], lock["trainingBatch"]
    if (record.get("status") != "approved" or record.get("automaticPromotion") is not False
            or record.get("checkpointCount") != 100 or record.get("versions") != VERSIONS
            or record.get("baseEngines", {}).get("kane") != mixed.LEGACY_ENGINE
            or lock["engineDigest"] != engine_digest(record) or batch["cycleCount"] != 100
            or batch["completedCycles"] != 100 or batch["selectedCycle"] is not None
            or batch["selectionPolicy"] != SELECTION or lock.get("shadow") or lock.get("futureLeakage") is not False):
        raise ValueError("Invalid Phase 7 sealed approval or batch.")
    for name, agent in lock["agents"].items():
        state, probs = agent["state"], agent["probabilities"]
        w, hashes = state["weights"], state["checkpointHashes"]
        if (agent["modelVersion"] != VERSIONS[name] or state["modelVersion"] != VERSIONS[name]
                or state["name"] != name or state["modelFamily"] != mixed.current.MODEL_FAMILIES[name]
                or state["baseEngineDigest"] != record["baseEngines"][name]
                or state["checkpointCount"] != 100 or state["observations"] != lock["trainingDrawCount"]
                or len(hashes) != 100 or len(set(hashes)) != 100
                or any(not isinstance(h, str) or len(h) != 64 for h in hashes)
                or len(w) != 100 or any(not math.isfinite(x) or x < .005 - 1e-12 for x in w)
                or not math.isclose(sum(w), 1, abs_tol=1e-9)
                or protocol.digest(state) != agent["stateDigest"]
                or protocol.digest(probs) != state["probabilityDigest"]):
            raise ValueError("Invalid Phase 7 sealed checkpoint provenance.")
        for area, (size, _) in mixed.current.LIMITS.items():
            p = probs[area]
            if len(p) != size or any(not math.isfinite(x) or x <= 0 for x in p) or not math.isclose(sum(p), 1, abs_tol=1e-9):
                raise ValueError("Invalid Phase 7 sealed probability vector.")
        seed = int(protocol.digest(["phase7-approved", lock["packageId"], name, lock["issue"], lock["date"]])[:16], 16)
        if agent["seed"] != seed or protocol.validate_ticket(v3.ticket(probs, seed)) != protocol.validate_ticket(agent["prediction"]["results"][0]):
            raise ValueError("Phase 7 sealed ticket does not match its deterministic probability sample.")


def cycle_summary(draws, result):
    """Derive diagnostic per-cycle scores from pre-reveal distributions."""
    cp, probs, _ = result
    totals = {n: [0, 0] for n in protocol.AGENTS}
    wins = {"joy": 0, "kane": 0, "tie": 0}
    warmup = protocol.WARMUP_DRAWS
    for i, d in enumerate(draws[warmup:], warmup):
        score = {}
        for n in protocol.AGENTS:
            t = v3.ticket({a: probs[n][a][i] for a in mixed.current.AREAS},
                          v3.sample_seed(cp["seed"], n, cp["agents"][n]["seed"], d["issue"], d["date"]))
            s = protocol.score_ticket(t, d)
            f, b = s["bestFrontHits"], s["bestBackHits"]
            totals[n][0] += f
            totals[n][1] += b
            score[n] = (f+b, f, b)
        wins["joy" if score["joy"] > score["kane"] else "kane" if score["kane"] > score["joy"] else "tie"] += 1
    count = len(draws)-warmup
    return {"simulationId": cp["cycle"], "drawsEvaluated": count, "trainedDrawCount": len(draws),
            "dateRange": {"earliest": draws[warmup]["date"], "latest": draws[-1]["date"]},
            "finalModelHashes": cp["modelHashes"], "duelWins": wins,
            "firstPredictionFingerprint": protocol.digest({n: {"probabilities": {a: probs[n][a][0].tolist() for a in mixed.current.AREAS}, "ticket": v3.ticket({a: probs[n][a][0] for a in mixed.current.AREAS}, v3.sample_seed(cp["seed"], n, cp["agents"][n]["seed"], draws[0]["issue"], draws[0]["date"]))} for n in protocol.AGENTS}),
            "fullReplayAuditRowsValidated": count, **{
                n: {"averageBestFrontHits": totals[n][0]/count, "averageBestBackHits": totals[n][1]/count,
                    "averageBestTotalHits": sum(totals[n])/count} for n in protocol.AGENTS}}


def worker(args):
    draws, seed, cycle = args
    result = mixed.mixed_cycle(draws, seed, cycle)
    return result, cycle_summary(draws, result)


def run(archive_path, output, seed, memory_path, workers=1):
    record = approval(archive_path.parent)
    draws = protocol.load_archive(archive_path)
    archive = protocol.archive_metadata(draws)
    if len(draws) <= protocol.WARMUP_DRAWS:
        raise ValueError("Insufficient historical draws.")
    if output.exists() and any(output.iterdir()):
        raise ValueError("A production batch needs an empty output directory.")
    research = v3.Research(draws, seed, warmup=protocol.WARMUP_DRAWS)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result, row in pool.map(worker, ((draws, seed, i) for i in range(1,100)), chunksize=1):
            research.accept(result)
            rows.append(row)
            print(f"Completed approved mixed cycle {len(rows)}/100", flush=True)
    result = mixed.mixed_cycle(draws, seed, 100, research)
    research.accept(result)
    rows.append(cycle_summary(draws, result))
    print("Completed approved mixed cycle 100/100", flush=True)
    if approval(archive_path.parent) != record or len({r["firstPredictionFingerprint"] for r in rows}) != 100:
        raise ValueError("Engine changed or replay independence check failed.")
    report = research.finish(archive, BASE_ENGINES["joy"])
    candidate = mixed.build_candidate(research.checkpoints, report)
    package = pack(candidate, report, {n: research.sums[n].tolist() for n in protocol.AGENTS}, record,
                   os.environ.get("SIMULATION_SOURCE_COMMIT", "local-unpublished"))
    validate_package(package, draws, record)
    memory = json.loads(memory_path.read_text()) if memory_path.exists() else json.loads(
        (archive_path.parent / "quantum-v3-mixed-memory.json").read_text())
    observation = {"batchId": "production-phase7:" + seed, "archive": archive, "completedCycles": 100,
                   "status": "approved_historical_replay", "engineDigest": package["engineDigest"],
                   "approvalDigest": package["approvalDigest"], "candidateDigest": package["candidateDigest"],
                   "reportDigest": package["reportDigest"], "traceDigest": report["traceDigest"],
                   "checkpointDigest": report["checkpointsDigest"], "agents": report["agents"],
                   "fairReference": report["fairReference"], "scope": report["scope"]}
    memory = v3.append_memory(memory, observation)
    summary = {"engineVersion": ENGINE_VERSION, "modelVersion": v3.VERSION, "engineDigest": package["engineDigest"],
               "batchSeed": seed, "simulationCount": 100, "archive": archive, "independentFirstPredictions": 100,
               "allFirstPredictionsDistinct": True, "simulationSummaries": rows, "selectedCycle": None,
               "selectionPolicy": SELECTION, "ensembleComparison": observation,
               "guardrails": {"oneOfficialTicketPerAgentPerDraw": True, "livePredictionLockReadOrWrite": False,
                              "dailyOptimizerRan": False, "walkForwardArchiveReplay": True,
                              "trainingOnlyInsideCycles": True, "allCheckpointsUsedPerFamily": 100,
                              "automaticPromotion": False}}
    output.mkdir(parents=True, exist_ok=True)
    v3.write_atomic(output / "simulation-model-checkpoints.json", research.checkpoints)
    v3.write_atomic(output / "ensemble-trace.json", research.rows)
    v3.write_atomic(output / "phase7-production-memory.json", memory)
    v3.write_atomic(output / "joy-kane-batch-models.json", package)
    v3.write_atomic(output / "simulation-batch-summary.json", summary)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, default=ROOT/"data/draws.json")
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--batch-seed", required=True)
    p.add_argument("--memory", type=Path, required=True)
    p.add_argument("--workers", type=int, default=1)
    a = p.parse_args()
    run(a.archive, a.output_dir, a.batch_seed, a.memory, a.workers)


if __name__ == "__main__":
    main()
