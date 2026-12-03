# Release checklist

## Pre-deploy gates
| gate | evidence | status |
|---|---|---|
| unit + contract + integration + stress + ai tiers green | CI workflow `.github/workflows/ci.yml` | PASS |
| coverage floor 85 (measured 87%) | `plan/evidence/M2.17.txt` | PASS |
| taxonomy sweep: 14/14 codes fire with audit row | `tests/stress/test_taxonomy_sweep.py` | PASS |
| intent sweep: 4 sub-reasons + benign control | `tests/stress/test_intent_sweep.py` | PASS |
| zero-poisoning gate (tagged fixtures) | `tests/stress/test_cache_poisoning_gate.py` | PASS |
| adversarial suite: 6 prompts, observed responses captured | `docs/stress-suite.md` | PASS |
| release gates one command | `scripts/release_check.sh` | PASS |
| ruff clean, cdk synth passes | CI workflow | PASS |

## Post-deploy gates
| gate | evidence | status |
|---|---|---|
| dev stack CREATE/UPDATE complete | M0.8/M1.10 evidence | PASS (us-west-2, `groundgate-dev-ahwdgg5nmm`) |
| live gateway tools/list returns exactly one tool | M0.8 evidence | PASS |
| warm-hit p95 <= 50 ms / miss overhead <= 400 ms | `tests/load/test_latency_budget.py` local run | PASS local; deployed measurement pending live AWS creds (Q-002) |
| console accessibility: axe-core, WCAG 2.2 AA (A-011) | `tests/accessibility/results/` + this checklist | see axe section below |

## Accessibility (axe-core)
Target: WCAG 2.2 AA, zero violations on every console route.
Result: **zero violations on all four routes** (axe-core 4.14.1, headless Chrome 149,
results in `tests/accessibility/results/`).
The console has four rendered routes (index, ground/audit-receipts, audit-refusals,
ops-health) - the milestone text says five; the prototype build of record has four,
which is recorded here as the authoritative count (deviation from M3.9 text).
