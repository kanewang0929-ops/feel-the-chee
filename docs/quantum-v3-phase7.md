# Phase 7 — Quantum V3.0 (research candidate)

**Status: not promoted; manual review required.** This change is isolated from the live publisher. It does not modify the production model, engine fingerprint, release policy, official sealed tickets, or cumulative live ledger. It adds a research runner and a Chinese-language evidence page linked from Model Operations.

## Protocol

- Exactly **100 independent chronological full-archive paths** using the same production seed derivation and model functions as V2.0. All paths learn each draw once; the first 200 draws train but do not count toward the reported scores. Paths 1–99 may execute on independent CPU workers but are accepted in index order. Path 100 performs ensemble evaluation at each issue, before its actual outcome is passed to scoring/training. No additional model-learning path is run.
- **Joy:** classical simulation of a quantum-circuit Born machine. **Kane:** classical simulation of a split-step quantum walk. Keep both families, parameters, losses, ensemble weights, and tickets separate.
- For each target, use only the 100 aligned **pre-reveal** first-choice distributions. For cycle (i), let `L_i` be cumulative unordered-ticket NLL over prior draws, and `t` the number of prior draws. Each weight is `0.005 + 0.5 × softmax(-clip(L_i/t − fairNLL, -2, 2))_i`. At `t=0` all weights are 1%. The 0.5% minimum, 50% uniform allocation, clip and temperature are fixed; no retrospective best-seed selection, hyperparameter search or future labels.
- Average categorical probabilities (not inclusion marginals and not whole-ticket probability mixtures); use the existing successive weighted-without-replacement sampler and exact unordered-ticket likelihood. Each method has one ticket per draw. All four methods share the production cycle-100 random stream, making differences easier to interpret without cherry-picking sample seeds.
- Compare V2 fixed cycle 100, V3 controlled adaptive ensemble, equal-weight ensemble (ablation), and a sampled uniform fair-random reference; also show analytical fair-draw expected hits and exact uniform NLL. Metrics are the cumulative and mean hits and mean NLL over the same post-warmup dates. The 100 paths reuse one archive, **not 100 independent lottery histories**.
- The pending forecast hash is calculated before reveal and checked after reveal. Final checkpoint hashes, full replay-chain digests, trace hash, archived draw digest, production engine digest and research-source digest identify the evidence. Existing official locks and scores remain untouched.

## Reproduction

Run from the repository root with Python 3.12 and the pinned NumPy version:

```sh
python -m pip install -r requirements.txt
seed="$(python -c 'import json; print(json.load(open("data/joy-kane-live-lock.json"))["trainingBatch"]["seed"])')"
python -m scripts.quantum_v3 --archive data/draws.json --batch-seed "$seed" \
  --production-lock data/joy-kane-live-lock.json \
  --live-evaluation data/joy-kane-live-evaluation.json \
  --output-dir phase7-artifacts --workers 2
python -m unittest discover -s tests -v
node --test tests/*.js
```

Use a new empty output directory. The runner never writes a production model package. The four artifacts are `report.json`, `checkpoints.json`, `trace.json` and `experiment-memory.json`. The report completion marker is written last; the full trace and checkpoints are retained as GitHub Actions artifacts. The checked-in compact report and memory are the local review snapshot; new runs must not silently replace that evidence.

For a different completed production batch, supply its matching archive/lock/seed and optionally `--previous-memory data/quantum-v3-experiment-memory.json`; the memory verifies the previous hash chain, refuses duplicate batch IDs, and appends a report under a new hash. Historical reports are evidence, not a mechanism to tune on the same archive or to change official model selection. The current lock is verified directly from the original stored state and its hash, and fresh replay state differences are disclosed rather than requiring identical floating-point bytes across hardware.

## Promotion boundary

The candidate is research-only, not usable by the live publisher. No approval action is granted in this change. A separate reviewed release change will be needed if the user approves prospective validation; implement pre-draw sealed V3 shadow predictions, compare against the official model and fair reference on a predeclared prospective horizon, then obtain explicit human approval for any eventual production model promotion. Historical hit or NLL improvement alone is insufficient.

Neither historical performance nor quantum simulation implies guaranteed lottery accuracy, profitability or an ability to predict fair independent draws.

## Review snapshot (16 December 2026)

Production Render deployment `d5d46c8bc27373aeeca5c72a4f648f0c1f4ce87c`, training batch `49324567740-1`. Archive: 2,961 verified draws from 30 May 2007 through issue 26143 (14 December 2026); 200 warmup, 2,761 scored per path. Exactly 100 paths completed (296,100 per-family chronological learning updates). All 86 Python and 35 Node tests passed, including the new tests.

| Model | Method | Cumulative replay hits | Mean hits | Mean NLL (lower better) |
|---|---|---:|---:|---:|
| Joy | V2 production algorithm | 2946 | 1.067005 | 17.375460 |
| Joy | V3 adaptive ensemble | 2886 | 1.045273 | 16.877203 |
| Joy | Equal-weight ensemble | 2881 | 1.043463 | 16.877151 |
| Joy | Sampled random | 2918 | 1.056863 | 16.880102 |
| Kane | V2 production algorithm | 2898 | 1.049620 | 17.352138 |
| Kane | V3 adaptive ensemble | 2908 | 1.053242 | 16.891394 |
| Kane | Equal-weight ensemble | 2910 | 1.053966 | 16.891432 |
| Kane | Sampled random | 2887 | 1.045636 | 16.880102 |
| Both | Analytical fair reference | — | 1.047619 | 16.880102 |

V3 improves mean NLL versus V2, but hit counts are mixed, the gain from adaptation over equal weights is negligible, and neither family jointly outperforms all references on both metrics. Joy is marginally below uniform NLL but below the random expected hit count; Kane's NLL remains above uniform. No claim of statistical significance or future accuracy is made. Keep V2 live.

Production engine fingerprint matches the currently sealed issue 26144. Both original stored state digests were verified and their tickets reproduced exactly, including from the fresh cycle-100 replay. Fresh floating-point states are **not byte-identical**: maximum absolute probability difference Joy 1.75e-11, Kane 8.25e-7; maximum absolute parameter difference Joy 2.93e-10, Kane 1.37e-5 radians. This is compatible with numerical variation across runs/platforms, not evidence of exact state equality; original sealed state bytes are unchanged. The official live evaluation snapshot contained eight previously scored draws and cumulative hits Joy 4 / Kane 12; those remain separate from research.

Browser DOM logic was tested by the Node test harness; the local Chromium binary was unavailable for visual rendering. No deployment or production approval was performed.
