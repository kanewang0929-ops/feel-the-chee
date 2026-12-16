# Phase 7 mixed-model review

**Review only — no model promotion, official sealing, or changes to production.**

Updated selection: both agents use all 100 checkpoints, superseding the prior fixed-Kane selection. The prior experiment is preserved in hash-linked memory.

The requested candidates are Joy `v3.0-quantum-ensemble` and Kane `v2.0-quantum-chronological · 7f5b4624` with the V3.0 adaptive ensemble layer. The entire historical engine fingerprint was independently reconstructed from archived source commit `685060667710738db217a09b7b89c6b4b7923f75`: `7f5b4624cfeeceba53de16a9a02f64b924807e528007faf680c66346e02f71a5`. The original source files are retained byte-for-byte in `research_engines/legacy_7f5b4624`.

Each agent runs exactly 100 complete chronological paths using the same seed derivation, same 2,961 draws, same 200-draw warmup and same 2,761 scored dates. Both families use the same bounded SPSA learning and post-reveal objective; Both Joy and Kane use adaptive ensembles of all 100 checkpoint probability distributions, independently. Each checkpoint retains at least 0.5% weight. Kane retains its V2 engine and family identity, while the ensemble layer is explicitly versioned V3.0; never relabel the ensemble as pure single-checkpoint V2. No seed selection, extra learning path, or retrospective change to official predictions is performed.

## Matched replay results

| Agent | Method | Total hits | Mean hits | Mean NLL |
|---|---|---:|---:|---:|
| Joy | Candidate V3.0 adaptive | 2886 | 1.045273 | 16.877203 |
| Joy | Current V2.0 | 2946 | 1.067005 | 17.375460 |
| Kane | Candidate V2.0 · 7f5b4624 + adaptive ensemble | 2908 | 1.053242 | 16.891394 |
| Kane | Current V2.0 · 9b688fc6 | 2898 | 1.049620 | 17.352138 |
| Fair random | Analytical reference | — | 1.047619 | 16.880102 |

The historic engine introduced no mathematical difference to the V2 base model. The local all-100 selection reconstructs validated ensemble probabilities and reads the already-sealed per-issue ensemble scores from the completed mixed replay, which matched the original Phase 7 trace exactly. No extra replay cycle or retuning was run. This is empirically confirmed by identical full replay trace and final checkpoint hashes under the same archive and seed. Its past live cohort scored 5 hits across two draws (26137–26138), versus 6 hits across five later draws (26139–26143) for current V2. The windows are different and much too small for reliable comparison. Joy's candidate NLL improves over V2, but its average hits decline; no claim of guaranteed accuracy or profit is supported.

The review-only candidate package contains 100 independent state hashes, states and weights for each agent; Kane's exact archived engine and separate family; engine and archive fingerprints; and a deny-by-default nonpromotion flag. Offline inference validates the original engine, family routes, all seeds, checkpoint hashes, dimensions, weight bounds and observation counts. It has no live publisher connection. The comparison report and three-entry appended memory preserve the original Phase 7 and previous fixed-Kane review evidence; historical live scores remain separate (8 draws, Joy 4 cumulative hits, Kane 12). The official sealed ticket is untouched.

## Reproduce

```sh
python -m scripts.phase7_mixed --archive data/draws.json \
  --baseline data/quantum-v3-report.json --evaluation data/joy-kane-live-evaluation.json \
  --workers 2 --output-dir mixed-review-artifacts
python -m scripts.phase7_mixed_memory --previous data/quantum-v3-mixed-fixed-memory.json \
  --mixed mixed-review-artifacts/mixed-comparison.json --output mixed-review-artifacts/mixed-memory.json
python -m unittest discover -s tests -v
node --test tests/*.js
sh scripts/build_phase7_review.sh
```

Local results: 89 Python and 37 Node tests passed. Kane adaptive: 2,908 historical hits versus 2,898 for fixed V2; mean NLL improves by 0.460744 but remains slightly above uniform NLL. These are historical diagnostics, not prospective evidence. The review build includes only the Chinese review page, static scripts/styles, and compact research reports. No live prediction data or official publisher is exposed or executed by the preview. A separate explicit user approval is required for any production route change.
