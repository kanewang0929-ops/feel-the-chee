import copy
import unittest
import numpy as np
from scripts import phase7_mixed as mixed, quantum_v3 as v3, quantum_protocol as p
from scripts import phase7_mixed_memory as memory
from test_quantum_v3 import archive


class MixedCandidateTests(unittest.TestCase):
    def test_original_engine_fingerprint_and_same_learning_math(self):
        mixed.verify_engines()
        self.assertEqual(mixed.legacy_protocol.engine_digest(), mixed.LEGACY_ENGINE)
        d = archive()
        a, probs, losses = mixed.mixed_cycle(d, "test", 1)
        b, baseline_probs, baseline_losses = v3.run_cycle(d, "test", 1)
        self.assertEqual(a, b)
        for n in p.AGENTS:
            for area in ("front", "back"):
                np.testing.assert_array_equal(probs[n][area], baseline_probs[n][area])
            np.testing.assert_array_equal(losses[n], baseline_losses[n])

    def test_mixed_candidate_uses_100_states_for_both_families(self):
        draws = archive()
        r = v3.Research(draws, "mixed", warmup=1)
        for i in range(1,100):
            r.accept(mixed.mixed_cycle(draws, "mixed", i))
        r.accept(mixed.mixed_cycle(draws, "mixed", 100, r))
        report = r.finish(p.archive_metadata(draws), p.engine_digest())
        candidate = mixed.build_candidate(r.checkpoints, report)
        probs = mixed.candidate_probabilities(candidate)
        self.assertEqual(candidate["agents"]["kane"]["engineDigest"], mixed.LEGACY_ENGINE)
        self.assertEqual(candidate["agents"]["kane"]["states"], [cp["agents"]["kane"] for cp in r.checkpoints])
        self.assertEqual(candidate["agents"]["kane"]["weights"], report["final"]["kane"]["weights"])
        self.assertEqual(len(candidate["agents"]["kane"]["states"]), 100)
        self.assertEqual(len(candidate["agents"]["joy"]["states"]), 100)
        for area in ("front", "back"):
            self.assertEqual(probs["joy"][area], report["final"]["joy"]["probabilities"][area])
            np.testing.assert_array_equal(probs["kane"][area], report["final"]["kane"]["probabilities"][area])
            self.assertFalse(np.array_equal(probs["kane"][area], mixed.legacy.distribution(r.checkpoints[-1]["agents"]["kane"],area)))
        for row in r.rows:
            self.assertEqual(p.digest(row["forecast"]), row["forecastHash"])
        for mutate in [
            lambda c:c["agents"]["kane"].update(engineDigest="wrong"),
            lambda c:c["agents"]["kane"].update(selectedCycle=100),
            lambda c:c["agents"]["kane"].update(route="production"),
            lambda c:c["agents"]["kane"]["states"].pop(),
            lambda c:c["agents"]["kane"]["weights"].__setitem__(0,0),
            lambda c:c["agents"]["kane"]["states"].__setitem__(0,c["agents"]["kane"]["states"][1]),
            lambda c:c["agents"]["joy"]["states"].pop(),
            lambda c:c.update(automaticPromotion=True),
        ]:
            bad = copy.deepcopy(candidate); mutate(bad)
            with self.assertRaises(ValueError):
                mixed.candidate_probabilities(bad)

    def test_memory_preserves_previous_report_and_refuses_duplicate(self):
        base = {"batchId":"unit","status":"research_only"}
        original = v3.append_memory([], base)
        report = {"batchId":"unit","status":"review_only","automaticPromotion":False,
                  "completedCycles":100,"approvalRequired":True,"phase7ReportDigest":p.digest(base),
                  "experimentId":mixed.EXPERIMENT}
        new = memory.append_mixed(original, report)
        self.assertEqual(new[0], original[0])
        self.assertEqual(new[1]["previousHash"], original[0]["hash"])
        self.assertEqual(new[1]["report"]["batchId"], "phase7-mixed-all100:unit")
        with self.assertRaises(ValueError): memory.append_mixed(new, report)
        with self.assertRaises(ValueError): memory.append_mixed([], report)


if __name__ == "__main__":
    unittest.main()
