"""Phase 5/6: variant training, pre-reveal seals, evidence and guarded releases."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts import experiment_control as control, quantum_models as models, quantum_protocol as protocol
from scripts import run_simulation_batch as batch, joy_kane_live as live
from test_quantum_batch import synthetic_draws, fake_completed_cycle
from test_quantum_live import historical_rows, model_package, write_json, test_clock


class ExperimentTests(unittest.TestCase):
    def test_single_declared_configuration_change_and_matched_initialization(self):
        for name in protocol.AGENTS:
            base = models.initial_state(name, 123)
            alt = models.initial_state(name, 123, control.CANDIDATE)
            self.assertEqual(base["seed"], alt["seed"])
            self.assertEqual(base["parameters"], alt["parameters"])
            expected = copy.deepcopy(base["configuration"])
            if name == "joy":
                expected["learning"]["learningRate"] = .02
            else:
                expected["uniformSmoothing"] = .10
            self.assertEqual(alt["configuration"], expected)
            self.assertEqual(models.make_prediction(name, alt, "26138", "2026-12-02", 123)[0]["modelVersion"], control.CANDIDATE)
            invalid = copy.deepcopy(alt)
            invalid["configuration"]["learning"]["learningRate"] = .7
            with self.assertRaises(ValueError):
                models.validate_state(invalid)

    def test_challengers_are_sealed_before_each_scored_reveal_and_learn_in_same_cycle(self):
        draws = synthetic_draws(202)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = models.train_on_draw
            calls = []
            def guard(state, actual, probabilities=None):
                if state["modelVersion"] == control.CANDIDATE:
                    index = state["observations"]
                    if index >= 200:
                        locked = batch.read_jsonl(root / "both" / "joy-kane-predictions.jsonl")
                        self.assertEqual(locked[-1]["shadow"][state["name"]]["modelStateHash"], protocol.digest(state))
                        self.assertEqual(len(locked), index - 200 + 1)
                    calls.append((state["name"], index))
                return original(state, actual, probabilities)
            with patch.object(models, "train_on_draw", side_effect=guard):
                summary, trained = batch.replay_cycle(draws, cycle=1, batch_seed="same", run_data=root / "both", challengers=True)
            _, base = batch.replay_cycle(draws, cycle=1, batch_seed="same", run_data=root / "base")
            self.assertEqual(trained, base)
            self.assertEqual(len(calls), 2 * len(draws))
            self.assertEqual(summary["challenger"]["auditRows"], 2)
            for name in protocol.AGENTS:
                shadow = summary["challenger"]["agents"][name]
                self.assertEqual(shadow["observations"], len(draws))
                self.assertNotEqual(shadow["parameters"], trained[name]["parameters"])

    def test_no_production_batch_without_challengers(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            with self.assertRaisesRegex(ValueError, "requires both"):
                batch.run_batch(p / "unused.json", p / "out", batch_seed="x", challengers=False)

    def test_live_lock_has_research_only_variants_no_training_and_no_reroll(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            rows = historical_rows()
            write_json(p / "draws.json", {"draws": rows})
            write_json(p / control.POLICY_NAME, {"schemaVersion": 1, "trialId": control.TRIAL_ID, "actions": []})
            pkg = model_package(rows)
            pkg["batch"]["seed"] = "fixture"
            records = []
            for cycle in range(1, 101):
                seed = batch.seed_for("fixture", cycle)
                summary, base = fake_completed_cycle(rows, cycle=cycle, batch_seed="fixture", run_data=p / "fixture", challengers=True)
                info = summary["challenger"]
                candidates = info.pop("agents")
                records.append(info)
            pkg["agents"] = base
            pkg["challengerExperiment"] = {"trial": control.specification(), "archiveSha256": pkg["archive"]["sha256"],
                "engineDigest": pkg["engineDigest"], "batchId": pkg["batch"]["id"], "selectedCycle": 100,
                "cycles": records, "agents": candidates}
            write_json(p / "package.json", pkg)
            with patch.object(models, "train_on_draw", side_effect=AssertionError("Live training is forbidden")):
                dashboard = live.run_live(p, p / "package.json", now=test_clock(rows))
                self.assertEqual(dashboard["predictionGate"]["status"], "prediction_locked")
                sealed = json.loads((p / live.LOCK_NAME).read_text())
                self.assertEqual(set(sealed["agents"]), {"joy", "kane"})
                self.assertEqual(set(sealed["shadow"]["agents"]), {"joy", "kane"})
                self.assertEqual(dashboard["releaseControl"]["pendingShadowIssue"], sealed["issue"])
                for name in protocol.AGENTS:
                    self.assertEqual(sealed["agents"][name]["modelVersion"], control.BASE)
                    self.assertEqual(sealed["shadow"]["agents"][name]["modelVersion"], control.CANDIDATE)
                    self.assertEqual(len(dashboard["nextForecast"][name]["results"]), 1)
                before = (p / live.LOCK_NAME).read_bytes()
                live.run_live(p, p / "package.json", now=test_clock(rows))
                self.assertEqual(before, (p / live.LOCK_NAME).read_bytes())
                # Settle the prior shadow pair, but stale packages cannot predict.
                rows.append({"issue": sealed["issue"], "date": sealed["date"], "front": [1,2,3,4,5], "back": [1,2]})
                write_json(p / "draws.json", {"draws": rows})
                result = live.run_live(p, p / "package.json", now=test_clock(rows))
                self.assertEqual(result["predictionGate"]["status"], "awaiting_batch")
                self.assertEqual(result["releaseControl"]["reviews"]["joy"]["pairedDraws"], 1)
                self.assertFalse(result["releaseControl"]["reviews"]["joy"]["eligible"])

    def test_conflicting_sync_health_blocks_new_seal(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            rows = historical_rows()
            write_json(p / "draws.json", {"draws": rows, "meta": {"syncHealth": {"status": "blocked"}}})
            write_json(p / "package.json", model_package(rows))
            with patch.object(models, "make_prediction", side_effect=AssertionError("Disputed archive must not predict")):
                dashboard = live.run_live(p, p / "package.json", now=test_clock(rows))
            self.assertEqual(dashboard["predictionGate"]["status"], "blocked")
            self.assertIsNone(dashboard["livePredictionLock"])


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = "a" * 64
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.policy = {"schemaVersion": 1, "trialId": control.TRIAL_ID, "actions": []}
        self.ledger = {"locks": {}}

    def row(self, index, good=True):
        return {"issue": str(index), "championHits": 0 if good else 2, "challengerHits": 7 if good else 1,
                "championNll": 18.0, "challengerNll": 1.0 if good else 19.0, "recordedAt": "2026-12-31T12:00:00Z"}

    def action(self, report, kind="promote"):
        return {"agent": "joy", "action": kind, "engineDigest": self.engine,
                "approvedAt": "2026-12-31T13:00:00Z", "reviewRef": control.REVIEW_PREFIX + "123",
                "reason": "Reviewed fixture", "evidenceHash": report["evidenceHash"]}

    def test_fixed_horizon_requires_enough_data_and_freezes_first_100(self):
        good = [self.row(i) for i in range(100)]
        almost = control.trial_metrics(good[:99], "joy", self.engine)
        self.assertFalse(almost["eligible"])
        self.assertIsNone(almost["fairTailP"])
        full = control.trial_metrics(good, "joy", self.engine)
        self.assertTrue(full["eligible"])
        self.assertEqual(full, control.trial_metrics(good + [self.row(101, False)], "joy", self.engine))
        self.assertFalse(control.trial_metrics([self.row(i, False) for i in range(100)], "joy", self.engine)["eligible"])

    def test_human_review_requires_exact_evidence_and_supports_append_only_rollback(self):
        report = control.trial_metrics([self.row(i) for i in range(100)], "joy", self.engine)
        reviews = {"joy": report, "kane": control.trial_metrics([], "kane", self.engine)}
        selected, hashes = control.apply_policy(self.policy, reviews, self.ledger, self.engine, self.now)
        self.assertEqual(selected["joy"], control.BASE)
        action = self.action(report)
        self.policy["actions"].append({**action, "evidenceHash": "wrong"})
        with self.assertRaises(ValueError):
            control.apply_policy(self.policy, reviews, self.ledger, self.engine, self.now)
        self.policy["actions"] = [action]
        selected, hashes = control.apply_policy(self.policy, reviews, self.ledger, self.engine, self.now)
        self.assertEqual(selected["joy"], control.CANDIDATE)
        self.ledger["locks"]["sealed"] = {"releasePolicy": {"actionHashes": hashes}}
        with self.assertRaises(ValueError):
            control.apply_policy({**self.policy, "actions": []}, reviews, self.ledger, self.engine, self.now)
        self.policy["actions"].append(self.action(report, "rollback"))
        selected, hashes = control.apply_policy(self.policy, reviews, self.ledger, self.engine, self.now)
        self.assertEqual(selected["joy"], control.BASE)
        self.policy["actions"].append(action)
        with self.assertRaises(ValueError):
            control.apply_policy(self.policy, reviews, self.ledger, self.engine, self.now)

    def test_pending_or_unqualified_evidence_cannot_be_promoted(self):
        report = control.trial_metrics([self.row(i) for i in range(99)], "joy", self.engine)
        self.policy["actions"] = [self.action(report)]
        with self.assertRaises(ValueError):
            control.apply_policy(self.policy, {"joy": report}, self.ledger, self.engine, self.now)


if __name__ == "__main__":
    unittest.main()
