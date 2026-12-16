"""Research candidate tests: chronology, numerical contracts and isolation."""
import copy
import unittest
from datetime import date, timedelta
import math
import numpy as np

from scripts import quantum_v3 as v3, quantum_protocol as p, quantum_models as m


def archive():
    return [{"issue": f"260{i+1:02d}", "date": (date(2026, 1, 1) + timedelta(days=i)).isoformat(),
             "front": [1, 8, 15, 22, 29] if i % 2 else [2, 9, 16, 23, 30],
             "back": [4, 10] if i % 2 else [3, 9]} for i in range(4)]


def research(draws):
    r = v3.Research(draws, "unit", warmup=1)
    for i in range(1, 100):
        r.accept(v3.run_cycle(draws, "unit", i))
    r.accept(v3.run_cycle(draws, "unit", 100, r))
    return r


class Phase7Tests(unittest.TestCase):
    def test_weight_floor_exactly_100_and_normalization(self):
        w = v3.weights(np.linspace(0, 1000, 100), 2)
        self.assertAlmostEqual(float(w.sum()), 1)
        self.assertGreaterEqual(w.min(), .005)
        self.assertTrue(np.allclose(v3.weights(np.zeros(100), 0), .01))
        for bad in (np.ones(99), np.full(100, np.nan), np.full(100, -1.0)):
            with self.assertRaises(ValueError):
                v3.weights(bad, 1)
        distributions = {a: np.full((100, size), 1 / size) for a, (size, _) in m.LIMITS.items()}
        for a, v in v3.average(distributions, w).items():
            self.assertAlmostEqual(sum(v), 1)
            self.assertTrue(np.allclose(v, distributions[a][0]))
        distributions["front"] = distributions["front"][:99]
        with self.assertRaises(ValueError):
            v3.average(distributions, w)

    def test_uniform_reference_exact(self):
        uniform = {a: [1 / size] * size for a, (size, _) in m.LIMITS.items()}
        self.assertAlmostEqual(v3.nll(uniform, archive()[0]), v3.FAIR_NLL)
        self.assertAlmostEqual(v3.FAIR_HITS, 25 / 35 + 4 / 12)
        p.validate_ticket(v3.ticket(uniform, 123))

    def test_all_checkpoints_and_future_nonleakage(self):
        draws = archive()
        r = research(draws)
        report = r.finish(p.archive_metadata(draws), p.engine_digest())
        self.assertEqual(report["completedCycles"], 100)
        self.assertFalse(report["approval"]["granted"])
        self.assertEqual(report["scoredDraws"], 3)
        self.assertEqual(report["traceDigest"], p.digest(r.rows))
        self.assertEqual(report["checkpointsDigest"], p.digest(r.checkpoints))
        self.assertEqual([cp["cycle"] for cp in r.checkpoints], list(range(1, 101)))
        self.assertEqual(len({cp["seed"] for cp in r.checkpoints}), 100)
        for n in p.AGENTS:
            self.assertEqual(report["final"][n]["family"], m.MODEL_FAMILIES[n])
            self.assertEqual(len(report["final"][n]["checkpointHashes"]), 100)
            self.assertAlmostEqual(report["agents"][n]["random"]["meanNll"], v3.FAIR_NLL)
            for role in v3.ROLES:
                self.assertEqual(report["agents"][n][role]["totalHits"],
                                 sum(row["scores"][n][role]["hits"] for row in r.rows))
        for row in r.rows:
            self.assertEqual(row["forecastHash"], p.digest(row["forecast"]))
            self.assertEqual(row["trainingDrawCount"], int(row["issue"][-2:]) - 1)
        changed = copy.deepcopy(draws)
        changed[-1]["front"] = [3, 10, 17, 24, 31]
        other = research(changed)
        # Even forecasts on the altered target remain identical; they are sealed first.
        self.assertEqual([row["forecastHash"] for row in r.rows],
                         [row["forecastHash"] for row in other.rows])
        self.assertNotEqual(p.digest(r.rows), p.digest(other.rows))

    def test_incomplete_reordered_checkpoint_and_memory_rejected(self):
        draws = archive()
        r = v3.Research(draws, "unit", warmup=1)
        with self.assertRaises(ValueError):
            r.finish(p.archive_metadata(draws), p.engine_digest())
        with self.assertRaises(ValueError):
            r.accept(v3.run_cycle(draws, "unit", 2))
        with self.assertRaises(ValueError):
            r.after(0, draws[0], {})
        first = {"batchId": "first", "status": "research_only"}
        second = {"batchId": "second", "status": "research_only"}
        mem = v3.append_memory([], first)
        nxt = v3.append_memory(mem, second)
        self.assertEqual(nxt[0], mem[0])
        self.assertEqual(nxt[1]["previousHash"], nxt[0]["hash"])
        with self.assertRaises(ValueError):
            v3.append_memory(nxt, first)
        bad = copy.deepcopy(nxt)
        bad[0]["report"]["status"] = "promoted"
        with self.assertRaises(ValueError):
            v3.append_memory(bad, {"batchId": "third"})


if __name__ == "__main__":
    unittest.main()
