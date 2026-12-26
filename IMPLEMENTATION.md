# Implementation progress

Contract: [docs/spec/DreamLab-Measurement-V1-Spec.md](docs/spec/DreamLab-Measurement-V1-Spec.md). Test names carry section 20 IDs.

| Milestone | Status | Evidence |
| --- | --- | --- |
| M0 Contract | done | Strict schemas, canonical digests, CLI skeleton, CI, Atlas inputs, ledger builder; malformed-case tests |
| M1 One shared measurement | done | Authored and trace paths give the same 21 no-lookup cells; suffix, value and format tests |
| M2 Oracle math | done | Exact Shapley, pair interactions, budget marginals, swaps, frontier and envelope match every section 17 number; Hypothesis checks of the axioms |
| M3 Behavior and search | done | `tests/integration/test_measurement.py`: section 2 commands, 105-cell parity, lexical displacement, distractor, twins, isolation, reweight with zero calls, lineage recomputation, public export |
| M4 General automatic path | done | `tests/integration/test_free_form.py`: recorded narrative, renamed second world, 16 invalid proposals, one repair, loopback HTTP contract, provisional labels, model reader |
| M5 Scale and rigor | done | `tests/integration/test_execution.py`: killed process, uncertain calls, caps under 8 workers, sampled credit, cross-fit, groups, integrity |
