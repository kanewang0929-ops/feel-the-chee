# Phase 7 mixed-model review

**Review only — no model promotion, official sealing, or changes to production.**

The requested candidates are Joy `v3.0-quantum-ensemble` and Kane `v2.0-quantum-chronological · 7f5b4624`. The entire historical engine fingerprint was independently reconstructed from archived source commit `685060667710738db217a09b7b89c6b4b7923f75`: `7f5b4624cfeeceba53de16a9a02f64b924807e528007faf680c66346e02f71a5`. The original source files are retained byte-for-byte in `research_engines/legacy_7f5b4624`.

Each agent runs exactly 100 complete chronological paths using the same seed derivation, same 2,961 draws, same 200-draw warmup and same 2,761 scored dates. Both families use the same bounded SPSA learning and post-reveal objective; Joy selects an adaptive ensemble of all 100 checkpoint probability distributions, Kane selects fixed cycle 100 (as its original V2 contract requires). This is not a V3 ensemble relabeled as Kane V2. No seed selection, extra learning path, or retrospective change to official predictions is performed.

## Matched replay results

| Agent | Method | Total hits | Mean hits | Mean NLL |
|---|---|---:|---:|---:|
| Joy | Candidate V3.0 adaptive | 2886 | 1.045273 | 16.877203 |
| Joy | Current V2.0 | 2946 | 1.067005 | 17.375460 |
| Kane | Candidate V2.0 · 7f5b4624 | 2898 | 1.049620 | 17.352138 |
| Kane | Current V2.0 · 9b688fc6 | 2898 | 1.049620 | 17.352138 |
| Fair random | Analytical reference | — | 1.047619 | 16.880102 |

The historic engine introduced no mathematical difference to the V2 base model. This is empirically confirmed by identical full replay trace and final checkpoint hashes under the same archive and seed. Its past live cohort scored 5 hits across two draws (26137–26138), versus 6 hits across five later draws (26139–26143) for current V2. The windows are different and much too small for reliable comparison. Joy's candidate NLL improves over V2, but its average hits decline; no claim of guaranteed accuracy or profit is supported.

The review-only candidate package contains 100 Joy state hashes, states and weights; Kane's exact archived family and fixed cycle-100 state/hash; engine and archive fingerprints; and a deny-by-default nonpromotion flag. Offline inference validates the original engine, family routes, all seeds, checkpoint hashes, dimensions, weight bounds and observation counts. It has no live publisher connection. The comparison report and appended memory preserve the original Phase 7 evidence; historical live scores remain separate (8 draws, Joy 4 cumulative hits, Kane 12). The official sealed ticket is untouched.

## Reproduce

```sh
python -m scripts.phase7_mixed --archive data/draws.json \
  --baseline data/quantum-v3-report.json --evaluation data/joy-kane-live-evaluation.json \
  --workers 2 --output-dir mixed-review-artifacts
python -m scripts.phase7_mixed_memory --previous data/quantum-v3-experiment-memory.json \
  --mixed mixed-review-artifacts/mixed-comparison.json --output mixed-review-artifacts/mixed-memory.json
python -m unittest discover -s tests -v
node --test tests/*.js
sh scripts/build_phase7_review.sh
```

Local results: 89 Python and 37 Node tests passed. The review build includes only the Chinese review page, static scripts/styles, and compact research reports. No live prediction data or official publisher is exposed or executed by the preview. A separate explicit user approval is required for any production route change.
