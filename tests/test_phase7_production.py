"""Release integration tests: approved routes, immutable settlement and cohorts."""
import copy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import phase7_production as release, phase7_mixed as mixed, quantum_v3 as v3
from scripts import quantum_protocol as p, joy_kane_live as live, evaluate_live_predictions as evaluation
from test_quantum_live import write_json, read_json, test_clock, legacy_lock
from test_quantum_v3 import archive


class ProductionPhase7Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = archive()
        issue, date = p.next_target(cls.rows[-1])
        cls.rows = cls.rows + [{"issue": issue, "date": date, "front": [1, 2, 3, 4, 5], "back": [1, 2]}]
        source = Path(__file__).resolve().parents[1]/"data"
        cls.record = release.approval(source)
        r = v3.Research(cls.rows, "production-fixture", warmup=1)
        for i in range(1, 100):
            r.accept(mixed.mixed_cycle(cls.rows, r.batch_seed, i))
        r.accept(mixed.mixed_cycle(cls.rows, r.batch_seed, 100, r))
        report = r.finish(p.archive_metadata(cls.rows), p.engine_digest())
        cls.package = release.pack(mixed.build_candidate(r.checkpoints, report), report,
                                   {n:r.sums[n].tolist() for n in p.AGENTS}, cls.record, "fixture")
        cls.source = source

    def test_exact_routes_and_bad_package_rejection(self):
        prob = release.validate_package(self.package, self.rows, self.record)
        self.assertEqual(set(prob), set(p.AGENTS))
        for n in p.AGENTS:
            self.assertEqual(len(self.package["candidate"]["agents"][n]["states"]), 100)
        for mutate in [
            lambda b:b["batch"].update(completedCycles=99),
            lambda b:b["candidate"]["agents"]["kane"]["states"].pop(),
            lambda b:b["candidate"]["agents"]["joy"]["states"].pop(),
            lambda b:b["lossSums"]["joy"].__setitem__(0, 100),
            lambda b:b.update(approvalDigest="bad"),
            lambda b:b["batch"].update(selectedCycle=100),
        ]:
            b = copy.deepcopy(self.package); mutate(b)
            with self.assertRaises(ValueError):
                release.validate_package(b, self.rows, self.record)
        with self.assertRaises(ValueError):
            release.validate_package(self.package, self.rows[:-1], self.record)

    def test_old_seal_unchanged_new_seal_scores_no_training_or_reroll(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in (release.APPROVAL_FILE, "quantum-v3-mixed-comparison.json"):
                shutil.copy2(self.source/n, d/n)
            old_rows, latest = self.rows[:-1], self.rows[-1]
            write_json(d/"draws.json", {"draws":old_rows})
            original = legacy_lock(old_rows)
            write_json(d/live.LOCK_NAME, original)
            write_json(d/"package.json", self.package)
            with patch.object(mixed.current, "train_on_draw", side_effect=AssertionError("Live must never train")), patch.object(mixed.legacy, "train_on_draw", side_effect=AssertionError("Live must never train")):
                first = live.run_live(d,d/"package.json",now=test_clock(old_rows))
                self.assertEqual(first["predictionGate"]["status"],"awaiting_result")
                old_lock = (d/live.LOCK_NAME).read_bytes()
                old_prefix = (d/live.LEDGER_NAME).read_bytes()
                live.run_live(d,d/"package.json",now=test_clock(old_rows))
                self.assertEqual(old_lock,(d/live.LOCK_NAME).read_bytes())
                self.assertEqual(old_prefix,(d/live.LEDGER_NAME).read_bytes())
                write_json(d/"draws.json",{"draws":self.rows})
                second = live.run_live(d,d/"package.json",now=test_clock(self.rows))
                self.assertEqual(second["predictionGate"]["status"],"prediction_locked")
                self.assertEqual(second["trainedBatch"]["status"], "ready")
                self.assertEqual(second["predictionGate"]["packageStatus"], "ready")
                self.assertEqual(second["summary"]["drawsEvaluated"],1)
                self.assertTrue((d/live.LEDGER_NAME).read_bytes().startswith(old_prefix))
                new = read_json(d/live.LOCK_NAME)
                for n in p.AGENTS:
                    self.assertEqual(new["agents"][n]["modelVersion"],release.VERSIONS[n])
                    self.assertEqual(new["agents"][n]["state"]["checkpointCount"],100)
                ledger_bytes = (d/live.LEDGER_NAME).read_bytes()
                live.run_live(d,d/"package.json",now=test_clock(self.rows))
                self.assertEqual(ledger_bytes,(d/live.LEDGER_NAME).read_bytes())
                actual = {"issue":new["issue"], "date":new["date"],"front":[1,2,3,4,5],"back":[1,2]}
                write_json(d/"draws.json",{"draws":self.rows+[actual]})
                after = live.run_live(d,d/"package.json",now=test_clock(self.rows+[actual]))
                self.assertEqual(after["summary"]["drawsEvaluated"],2)
                self.assertEqual(after["predictionGate"]["status"],"awaiting_batch")
                self.assertTrue((d/live.LEDGER_NAME).read_bytes().startswith(ledger_bytes))
                report = evaluation.build_report(d)
                self.assertEqual(report["scoredDrawCount"],2)
                cohort = next(c for c in report["cohorts"] if c["isCurrent"])
                self.assertEqual(cohort["identity"],release.identity(self.record))
                self.assertEqual(cohort["drawCount"],1)
                self.assertTrue(all(cohort["agents"][n]["nllDrawCount"]==1 for n in p.AGENTS))

    def test_daily_runner_outputs_complete_memory_and_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in (release.APPROVAL_FILE, "quantum-v3-mixed-comparison.json", "quantum-v3-mixed-memory.json"):
                shutil.copy2(self.source/n, d/n)
            write_json(d/"draws.json", {"draws":self.rows})
            with patch.object(p, "WARMUP_DRAWS", 1), patch("builtins.print"):
                release.run(d/"draws.json", d/"out", "daily-fixture", d/"not-present.json", workers=1)
            package = read_json(d/"out"/"joy-kane-batch-models.json")
            release.validate_package(package,self.rows,self.record)
            summary = read_json(d/"out"/"simulation-batch-summary.json")
            self.assertEqual(summary["simulationCount"],100)
            self.assertEqual([r["simulationId"] for r in summary["simulationSummaries"]],list(range(1,101)))
            original = read_json(d/"quantum-v3-mixed-memory.json")
            memory = read_json(d/"out"/"phase7-production-memory.json")
            self.assertEqual(memory[:-1],original)
            self.assertEqual(memory[-1]["previousHash"],original[-1]["hash"])
            self.assertEqual(memory[-1]["report"]["completedCycles"],100)
            self.assertEqual(memory[-1]["report"]["scope"],"historical_prequential_diagnostic_not_prospective_evidence")

    def test_approval_is_bound_to_review_and_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for n in (release.APPROVAL_FILE, "quantum-v3-mixed-comparison.json"):
                shutil.copy2(self.source/n, d/n)
            r = read_json(d/release.APPROVAL_FILE)
            r["automaticPromotion"] = True
            write_json(d/release.APPROVAL_FILE, r)
            with self.assertRaises(ValueError):
                release.approval(d)

if __name__ == "__main__":
    unittest.main()
