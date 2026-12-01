# Phase 5 and 6: governed quantum model evolution

## Fixed initial experiment

Joy retains the Born machine and tests a learning rate of 0.02 against 0.04.
Kane retains the split-step quantum walk and tests 10% uniform smoothing
against 2%. Both candidates are versioned v2.1-quantum-challenger. Nothing else
in their mathematical configuration changes. Initialization, SPSA and
prediction seeds are matched to the corresponding baseline, not optimized
against observed scores.

One training batch is still exactly 100 independently initialized complete
chronological cycles. Every cycle contains both versions of each agent.
Every scored prediction, including research-only tickets, is sealed before
reveal; both versions update once on each revealed draw. Warm-up remains 200
draws. All 100 checkpoints and cycle metrics are retained in the batch
artifact. The matching fixed cycle-100 states and compact historical evidence
are packaged together. No additional learning workflow exists. Historical
scores are diagnostic only. Both quantum families run on a classical CPU.

## Prospective trial

When a verified package matches the archive and engine, the live publisher
seals exactly one official and one research-only ticket for each agent in the
same immutable prediction-lock event. Only the official tickets enter the
public prediction cards. The alternate ticket is labelled shadow and remains
in the public source ledger for reproducibility. No previously sealed ticket
can be changed, and no research prediction may be backfilled.

For each agent and engine digest, evaluate the first 100 matched scored live
draws with the baseline official and challenger shadow. A missing prediction
does not count. The frozen evidence digest binds the actual result events,
sealed lock hashes, scores, likelihoods, trial and engine. No release
qualification is computed before 100 draws. Later results do not replace the
first 100. No separate optimizer or automatic promotion.

Qualification requires all of: more exact matches than the paired baseline,
lower mean negative log likelihood than both baseline and uniform-ticket
reference, exact fair-draw summed-hit upper tail <= 0.0125, and paired fixed
sign-bet e-value >= 80. The e-process uses 1+0.5*sign(challenger hits - base hits).
Under fair independent draws, for any two presealed tickets the difference
is conditionally symmetric. The e-value and exact hypergeometric convolution
test that fair-draw null, not a general claim of superiority under arbitrary
nonstationary outcomes. Bonferroni allocates 0.05 across two tests for each of
two agents. These are conservative research gates, not guarantees. They
are frozen before new observations arrive. No repeated windows or automatic
variant search. An engine change requires a new reviewed trial; previous
records are retained but are not pooled with the new engine.

## Release control and rollback

The default tracked policy data/joy-kane-release-policy.json contains no
actions. An operator must review the frozen evidence and approve a pull request
adding one action with fields: agent (joy or kane), action (promote or rollback),
engineDigest (exact trial digest), approvedAt (timezone-aware ISO timestamp),
reviewRef (repository pull request URL), reason, and evidenceHash for promotion.
The code independently recalculates eligibility from the verified live ledger;
it does not trust a UI flag. Repository write/review permissions are the human
approval boundary; the URL itself is not a cryptographic signature or proof
of a particular person's approval. Do not merge a policy action without the
user's explicit approval. A promotion may occur once per agent for this trial.
Rollback appends a reviewed action and selects the baseline version from the
latest matching completed batch, never an old archive checkpoint. A sealed
ticket's decision history cannot be removed or rewritten. Existing pending
tickets are never replaced. Invalid policy blocks new publication and retains
the existing official score and lock. No promotion or rollback is currently
requested.

After a complete batch publishes, the workflow explicitly dispatches a live
refresh in addition to the existing workflow-completion trigger. The serialized
live publisher is idempotent and only requests another batch when the verified
archive or model engine lacks a matching completed package.

Phase 6 automates experiment execution, evidence evaluation and release policy
enforcement; it intentionally does not generate arbitrary new hypotheses,
modify approved policies, or self-promote. Further configurations require a
new reviewed specification. Fair independent lottery draws have no established
predictive advantage from historical data. Do not interpret simulations or
a few live results as proof of predictability.
