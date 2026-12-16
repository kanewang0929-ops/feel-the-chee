"""Append the mixed review as a distinct research experiment, never a release."""
import argparse
import json
from pathlib import Path
from . import quantum_v3 as v3, quantum_protocol as protocol
from .phase7_mixed import EXPERIMENT


def append_mixed(previous, mixed):
    if (mixed["status"] != "review_only" or mixed["automaticPromotion"] is not False
            or mixed["approvalRequired"] is not True or mixed["completedCycles"] != 100
            or mixed.get("experimentId") != EXPERIMENT):
        raise ValueError("Invalid review-only experiment")
    if not any(row["report"]["batchId"] == mixed["batchId"]
               and protocol.digest(row["report"]) == mixed["phase7ReportDigest"] for row in previous):
        raise ValueError("Mixed review lacks its original Phase 7 evidence")
    return v3.append_memory(previous, {
        **mixed, "batchId": EXPERIMENT + ":" + mixed["batchId"], "sourceBatchId": mixed["batchId"],
        "mixedComparisonDigest": protocol.digest(mixed),
    })


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--previous", type=Path, required=True)
    p.add_argument("--mixed", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if a.output.exists():
        raise ValueError("Refusing to overwrite existing research memory")
    v3.write_atomic(a.output, append_mixed(json.loads(a.previous.read_text()), json.loads(a.mixed.read_text())))


if __name__ == "__main__":
    main()
