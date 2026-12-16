"""Phase 7 research-only probability ensembles. No live publication imports.

The 100 independent replay paths each begin with fresh production-family
states. Their prefix-aligned distributions form an ensemble during cycle 100.
Only losses from strictly earlier issues influence weights. No extra training
cycle, seed selection, or production model package is generated.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import os
import tempfile

import numpy as np

from . import quantum_models as models, quantum_protocol as protocol
from .run_simulation_batch import seed_for

VERSION = "v3.0-quantum-ensemble"
CYCLES = protocol.REQUIRED_CYCLES
FAIR_NLL = math.log(math.comb(35, 5) * math.comb(12, 2))
FAIR_HITS = 25 / 35 + 4 / 12
SPEC = {
    "version": VERSION, "cycles": CYCLES, "uniformWeightFloor": 0.5,
    "temperature": 1.0, "lossClip": 2.0,
    "adaptation": "bounded_exponential_weights_from_prior_mean_ticket_nll",
    "probabilityRule": "weighted_first_choice_probabilities_then_successive_sampling",
    "promotion": "research_only_explicit_human_approval_required",
}
ROLES = ("production", "ensemble", "equalEnsemble", "random")


def weights(loss_sum, observations):
    """Each checkpoint gets >= 0.5/100; no selection of lucky cycles."""
    losses = np.asarray(loss_sum, dtype=float)
    if (losses.shape != (CYCLES,) or not np.isfinite(losses).all()
            or (losses < 0).any() or type(observations) is not int or observations < 0):
        raise ValueError("Invalid adaptation observations")
    if observations == 0:
        return np.full(CYCLES, 1 / CYCLES)
    logits = -np.clip(losses / observations - FAIR_NLL, -2, 2)
    raw = np.exp(logits - logits.max())
    return 0.5 / CYCLES + 0.5 * raw / raw.sum()


def average(distributions, w):
    output = {}
    w = np.asarray(w, dtype=float)
    if (w.shape != (CYCLES,) or not np.isfinite(w).all()
            or (w < 0.5 / CYCLES - 1e-12).any() or not np.isclose(w.sum(), 1)):
        raise ValueError("Invalid ensemble weights")
    for area, (size, _) in models.LIMITS.items():
        p = np.asarray(distributions[area], dtype=float)
        if (p.shape != (CYCLES, size) or not np.isfinite(p).all()
                or (p <= 0).any() or not np.allclose(p.sum(axis=1), 1)):
            raise ValueError("Exactly 100 normalized checkpoint distributions required")
        output[area] = (w @ p).tolist()
    return output


def nll(probabilities, actual):
    return -sum(models.ticket_log_probability(probabilities[a], actual[a]) for a in models.AREAS)


def ticket(probabilities, rng_seed):
    rng = models._generator(rng_seed)
    return {"rank": 1, **{a: models._sample_ticket(np.asarray(probabilities[a]), picks, rng)
                         for a, (_, picks) in models.LIMITS.items()}}


def sample_seed(seed, name, state_seed, issue, date):
    # Exact production RNG stream for all alternatives; no seed shopping.
    ticket_seed = int(protocol.digest([seed, name, issue, date])[:16], 16)
    return models._seed(models.MODEL_VERSION, "prediction", name, state_seed, issue, date, ticket_seed)


def run_cycle(draws, batch_seed, cycle, research=None):
    """Generate predictions before revealing each outcome; apply one update."""
    seed = seed_for(batch_seed, cycle)
    states = {n: models.initial_state(n, seed) for n in protocol.AGENTS}
    probs = {n: {a: np.empty((len(draws), size)) for a, (size, _) in models.LIMITS.items()}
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
            forecasts[n], pre[n] = models.make_prediction(n, s, issue, date, ts)
            for a in models.AREAS:
                probs[n][a][i] = pre[n][a]
        # Only public issue metadata and prefix distributions are passed here.
        if research is not None:
            research.before(i, pre, forecasts, seed, states)
        # Commit to predictions before revealing actual numbers.
        seal = protocol.digest([chain, cycle, i, issue, date, pre, forecasts])
        actual = {a: d[a] for a in models.AREAS}
        for n, s in states.items():
            learned = models.train_on_draw(s, actual, pre[n])
            losses[n][i] = learned["negativeLogLikelihoodBefore"]
        chain = protocol.digest([seal, actual, {n: float(losses[n][i]) for n in states}])
        if research is not None:
            research.after(i, actual, {n: float(losses[n][i]) for n in states})
    checkpoint = {"cycle": cycle, "seed": seed, "agents": states, "replayDigest": chain,
                  "modelHashes": {n: protocol.digest(s) for n, s in states.items()}}
    return checkpoint, probs, losses


def _worker(args):
    return run_cycle(*args)


class Research:
    def __init__(self, draws, batch_seed, warmup=protocol.WARMUP_DRAWS):
        if not 0 <= warmup < len(draws):
            raise ValueError("Invalid warmup")
        self.draws, self.batch_seed, self.warmup = draws, batch_seed, warmup
        self.p = {n: {a: np.empty((CYCLES, len(draws), size))
                      for a, (size, _) in models.LIMITS.items()} for n in protocol.AGENTS}
        self.l = {n: np.empty((CYCLES, len(draws))) for n in protocol.AGENTS}
        self.checkpoints = []
        self.sums = {n: np.zeros(CYCLES) for n in protocol.AGENTS}
        self.position = 0
        self.pending = None
        self.rows = []
        self.totals = {n: {r: {"hits": 0, "nll": 0.0} for r in ROLES} for n in protocol.AGENTS}
        self.uniform = {a: [1 / size] * size for a, (size, _) in models.LIMITS.items()}

    def accept(self, result):
        cp, probs, losses = result
        cycle = len(self.checkpoints) + 1
        if cp["cycle"] != cycle or cycle > CYCLES or cp["seed"] != seed_for(self.batch_seed, cycle):
            raise ValueError("Invalid checkpoint order or seed")
        for n in protocol.AGENTS:
            state = cp["agents"][n]
            models.validate_state(state)
            if (state["name"] != n or state["modelVersion"] != models.MODEL_VERSION
                    or state["observations"] != len(self.draws)
                    or state["seed"] != models.initial_state(n, cp["seed"])["seed"]
                    or cp["modelHashes"][n] != protocol.digest(state)):
                raise ValueError("Invalid final checkpoint")
            for a, (size, _) in models.LIMITS.items():
                p = np.asarray(probs[n][a])
                if (p.shape != (len(self.draws), size) or not np.isfinite(p).all()
                        or (p <= 0).any() or not np.allclose(p.sum(axis=1), 1)):
                    raise ValueError("Invalid chronological probabilities")
                self.p[n][a][cycle - 1] = p
            l = np.asarray(losses[n])
            if l.shape != (len(self.draws),) or not np.isfinite(l).all() or (l < 0).any():
                raise ValueError("Invalid chronological losses")
            self.l[n][cycle - 1] = l
        self.checkpoints.append(cp)

    def before(self, index, distributions, forecasts, seed, states):
        if len(self.checkpoints) != CYCLES - 1 or self.pending is not None or index != self.position:
            raise ValueError("Research requires ordered prefixes from all 100 cycles")
        d = self.draws[index]
        pending = {}
        for n in protocol.AGENTS:
            for a in models.AREAS:
                self.p[n][a][-1, index] = distributions[n][a]
            p = {a: self.p[n][a][:, index] for a in models.AREAS}
            w = weights(self.sums[n], index)
            rng_seed = sample_seed(seed, n, states[n]["seed"], d["issue"], d["date"])
            pending[n] = {"weights": w.tolist()}
            for role, prob in (("production", distributions[n]), ("ensemble", average(p, w)),
                               ("equalEnsemble", average(p, np.full(CYCLES, 1 / CYCLES))),
                               ("random", self.uniform)):
                pending[n][role] = {"probabilities": prob,
                    "ticket": forecasts[n]["results"][0] if role == "production" else ticket(prob, rng_seed)}
            if protocol.validate_ticket(ticket(distributions[n], rng_seed)) != protocol.validate_ticket(
                    pending[n]["production"]["ticket"]):
                raise ValueError("Production ticket RNG stream does not match")
        self.pending = (index, pending, protocol.digest(pending))

    def after(self, index, actual, losses):
        if self.pending is None or self.pending[0] != index:
            raise ValueError("Missing pre-reveal ensemble forecast")
        _, pending, sealed = self.pending
        if protocol.digest(pending) != sealed:
            raise ValueError("Forecast changed after sealing")
        scores = {}
        for n in protocol.AGENTS:
            self.l[n][-1, index] = losses[n]
            scores[n] = {}
            for role in ROLES:
                forecast = pending[n][role]
                hits = protocol.score_ticket(forecast["ticket"], actual)["bestTotalHits"]
                loss = nll(forecast["probabilities"], actual)
                scores[n][role] = {"hits": hits, "nll": loss}
                if index >= self.warmup:
                    self.totals[n][role]["hits"] += hits
                    self.totals[n][role]["nll"] += loss
            # Current outcomes update weights only for the next issue.
            self.sums[n] += self.l[n][:, index]
        if index >= self.warmup:
            d = self.draws[index]
            self.rows.append({"issue": d["issue"], "date": d["date"], "trainingDrawCount": index,
                              "forecast": pending, "forecastHash": sealed,
                              "actual": actual, "scores": scores})
        self.pending = None
        self.position += 1

    def finish(self, archive, engine, lock=None, evaluation=None):
        if self.pending is not None or self.position != len(self.draws) or len(self.checkpoints) != CYCLES:
            raise ValueError("Incomplete ensemble replay")
        count = len(self.draws) - self.warmup
        final = {}
        for n in protocol.AGENTS:
            states = [cp["agents"][n] for cp in self.checkpoints]
            if len({s["seed"] for s in states}) != CYCLES:
                raise ValueError("Duplicate checkpoint seeds")
            w = weights(self.sums[n], len(self.draws))
            final[n] = {"family": models.MODEL_FAMILIES[n], "weights": w.tolist(),
                        "checkpointHashes": [cp["modelHashes"][n] for cp in self.checkpoints],
                        "probabilities": average({a: [models.distribution(s, a) for s in states]
                                                  for a in models.AREAS}, w)}
        report = {"specification": SPEC, "batchId": self.batch_seed, "archive": archive,
                  "productionEngineDigest": engine, "researchSourceDigest": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  "status": "research_only", "approval": {"required": True, "granted": False},
                  "completedCycles": len(self.checkpoints), "warmupDraws": self.warmup, "scoredDraws": count,
                  "fairReference": {"meanHits": FAIR_HITS, "meanNll": FAIR_NLL},
                  "agents": {n: {r: {"totalHits": v["hits"], "meanHits": v["hits"] / count,
                                      "meanNll": v["nll"] / count}
                                  for r, v in self.totals[n].items()} for n in protocol.AGENTS},
                  "final": final, "traceDigest": protocol.digest(self.rows),
                  "checkpointsDigest": protocol.digest(self.checkpoints),
                  "scope": "historical_prequential_diagnostic_not_prospective_evidence"}
        if lock is not None:
            if (lock["engineDigest"] != engine or lock["historyDigest"] != archive["sha256"]
                    or lock["trainingBatch"]["seed"] != self.batch_seed
                    or lock["trainingDrawCount"] != len(self.draws)):
                raise ValueError("Production seal does not match replay archive, seed and engine")
            verified = {}
            for n in protocol.AGENTS:
                cp = self.checkpoints[-1]["agents"][n]
                sealed = lock["agents"][n]
                locked_state = sealed["state"]
                models.validate_state(locked_state)
                if protocol.digest(locked_state) != sealed["stateDigest"]:
                    raise ValueError(f"{n} stored production state digest is invalid")
                if ({k: v for k, v in cp.items() if k != "parameters"}
                        != {k: v for k, v in locked_state.items() if k != "parameters"}):
                    raise ValueError(f"{n} replay metadata does not match production state")
                # Verify the actual immutable state directly, separately from
                # cross-platform numerical variation in a fresh 100th replay.
                locked_pred, locked_probs = models.make_prediction(
                    n, locked_state, lock["issue"], lock["date"], sealed["seed"])
                if locked_pred != sealed["prediction"] or any(not np.allclose(
                        locked_probs[a], sealed["probabilities"][a], rtol=1e-9, atol=1e-12)
                        for a in models.AREAS):
                    raise ValueError(f"{n} stored production forecast is inconsistent")
                pred, probs = models.make_prediction(n, cp, lock["issue"], lock["date"], sealed["seed"])
                verified[n] = {"stateDigest": sealed["stateDigest"], "modelVersion": sealed["modelVersion"],
                               "storedStateHashVerified": True, "storedForecastVerified": True,
                               "sealedPredictionReproduced": pred == sealed["prediction"],
                               "replayStateByteIdentical": protocol.digest(cp) == sealed["stateDigest"],
                               "maxParameterAbsDifference": max(float(np.max(np.abs(
                                   np.asarray(cp["parameters"][a]) - locked_state["parameters"][a]))) for a in models.AREAS),
                               "maxProbabilityAbsDifference": max(float(np.max(np.abs(
                                   np.asarray(probs[a]) - sealed["probabilities"][a]))) for a in models.AREAS)}
            report["productionVerification"] = {"issue": lock["issue"], "predictionId": lock["predictionId"],
                                                "lockDigest": protocol.digest(lock), "agents": verified}
        if evaluation:
            totals = {n: 0 for n in protocol.AGENTS}
            for cohort in evaluation["cohorts"]:
                for row in cohort["rows"]:
                    for n in protocol.AGENTS:
                        totals[n] += row["agents"][n]["totalHits"]
            report["liveHistorySnapshot"] = {"scoredDraws": evaluation["scoredDrawCount"],
                "cumulativeHits": totals, "ledgerHead": evaluation["source"]["lastEventHash"],
                "scope": "read_only_official_history_not_research_scores"}
        return report


def append_memory(previous, report):
    """Append hash-linked observations; never tune against previous reports."""
    if not isinstance(previous, list):
        raise ValueError("Invalid research memory")
    prior, seen = None, set()
    for row in previous:
        payload = {k: v for k, v in row.items() if k != "hash"}
        if (row.get("previousHash") != prior or protocol.digest(payload) != row.get("hash")
                or row["report"]["batchId"] in seen):
            raise ValueError("Corrupt research memory")
        prior = row["hash"]
        seen.add(row["report"]["batchId"])
    if report["batchId"] in seen:
        raise ValueError("Duplicate experiment batch")
    row = {"previousHash": prior, "report": report}
    return [*previous, {**row, "hash": protocol.digest(row)}]


def write_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        f.write("\n")
        tmp = f.name
    os.replace(tmp, path)


def run(archive_path, output, batch_seed, *, workers=1, lock=None, evaluation=None, previous=None):
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Research output must be a new empty directory")
    draws = protocol.load_archive(archive_path)
    if len(draws) <= protocol.WARMUP_DRAWS:
        raise ValueError("Need >200 chronological draws")
    engine = protocol.engine_digest()
    research = Research(draws, batch_seed)
    args = ((draws, batch_seed, i) for i in range(1, CYCLES))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        # Parallel independent paths, consumed strictly in chronological cycle order.
        for result in pool.map(_worker, args, chunksize=1):
            research.accept(result)
            print(f"Completed cycle {len(research.checkpoints)}/100", flush=True)
    research.accept(run_cycle(draws, batch_seed, CYCLES, research))
    print("Completed cycle 100/100", flush=True)
    if protocol.engine_digest() != engine:
        raise ValueError("Production engine changed during replay")
    report = research.finish(protocol.archive_metadata(draws), engine, lock, evaluation)
    memory = append_memory(previous if previous is not None else [], report)
    write_atomic(output / "checkpoints.json", research.checkpoints)
    write_atomic(output / "trace.json", research.rows)
    write_atomic(output / "experiment-memory.json", memory)
    write_atomic(output / "report.json", report)  # completion marker last
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--batch-seed", required=True)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--production-lock", type=Path)
    p.add_argument("--live-evaluation", type=Path)
    p.add_argument("--previous-memory", type=Path)
    args = p.parse_args()
    def load(path):
        return json.loads(path.read_text()) if path else None
    run(args.archive, args.output_dir, args.batch_seed, workers=args.workers,
        lock=load(args.production_lock), evaluation=load(args.live_evaluation),
        previous=load(args.previous_memory))


if __name__ == "__main__":
    main()
