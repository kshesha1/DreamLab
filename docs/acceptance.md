# Acceptance map

Section 20 of the contract, with the tests that check each row.

| ID | Requirement | Tests |
| --- | --- | --- |
| A01 | Authored round trip | `test_schema.py::test_A01_round_trip_preserves_semantics` |
| A02 | Trace parity | `test_trace_parity.py::test_A02_both_paths_give_the_same_21_cells`, `test_cli.py::test_S08_readme_quick_start_runs_as_written` |
| A03 | Bad input | `test_schema.py::test_A03_malformed_cases_rejected`, `test_trace_parity.py::test_A03_bad_inputs`, `test_cli.py::test_failure_exit_codes_and_json_errors` |
| A04 | Prefix isolation | `test_trace_parity.py::test_A04_suffix_never_changes_anything`, `test_free_form.py::test_A06_new_entities_and_values_flow_through` |
| A05 | Corrected fact | `test_trace_parity.py::test_A05_conflicts_quarantine_and_repeats_collapse`, `test_schema.py::test_A05_duplicate_text_collapses_with_provenance_or_is_kept` |
| A06 | Free-form path | `test_free_form.py::test_A06_invalid_proposals_never_execute`, `test_free_form.py::test_loopback_builder_and_reader_full_path` |
| A07 | Provisional distinction | `test_free_form.py::test_A06_A07_recorded_demo_end_to_end`, `test_free_form.py::test_A07_coverage_needs_review_and_review_unlocks_it` |
| A08 | Input equivalence | `test_trace_parity.py::test_A08_equivalent_formats` |
| M01 | Coalition counts | `test_ledger_math.py::test_M01_counts`, `test_measurement.py::test_M01_ledger_counts` |
| M02 | Shapley axioms | `test_games.py::test_M02_axioms`, `test_games.py::test_M02_three_way_requirement` |
| M03 | Interactions | `test_games.py::test_M03_control_games`, `test_games.py::test_M03_missing_operands_are_listed` |
| M04 | Recovery crossover | `test_ledger_math.py::test_M04_every_recovery_row`, `test_ledger_math.py::test_M04_exact_envelope`, `test_measurement.py::test_M04_pipeline_reproduces_section_17` |
| M05 | Laws | `test_schema.py::test_M05_fraction_parser_rejects`, `test_measurement.py::test_M05_reweight_adds_no_calls` |
| M06 | Alternative supports | `test_ledger_math.py::test_M06_alternative_supports`, `test_measurement.py::test_unknown_support_is_not_empty_support` |
| M07 | Feasible budgets | `test_ledger_math.py::test_M07_cost_families_match_brute_force`, `test_measurement.py::test_M07_zero_capacity_and_unequal_costs` |
| M08 | Sampled explanations | `test_games.py::test_M08_fixed_seed_convergence_and_path_efficiency`, `test_execution.py::test_M08_sampled_attribution`, `test_execution.py::test_M08_behavioral_arm_never_gets_over_budget_prefixes` |
| M09 | Restricted optima | `test_ledger_math.py::test_M09_missing_decision_is_never_zero`, `test_measurement.py::test_M09_restricted_optimum_label` |
| R01 | Lexical search | `test_recovery_grading.py::test_R01_first_three_hits`, `test_recovery_grading.py::test_R01_policies_on_frozen_rankings`, `test_recovery_grading.py::test_R01_cost_packing_and_single_eviction` |
| R02 | Privileged isolation | `test_measurement.py::test_R02_privileged_isolation`, `test_recovery_grading.py::test_R02_contract_violations_detected` |
| R03 | Reader versus coverage | `test_measurement.py::test_R03_distractor_changes_grade_not_coverage`, `test_measurement.py::test_R03_memory_free_answer_gives_zero_credit` |
| R04 | Typed grader | `test_recovery_grading.py::test_R04_typed_grades`, `test_free_form.py::test_R04_malformed_answers_are_scored_not_retried` |
| R05 | Key independence | `test_measurement.py::test_R05_twins_change_only_supported_answers_and_are_replayed` |
| R06 | Retrieval accounting | `test_measurement.py::test_R06_rescue_minus_harm_and_accounting` |
| S01 | Sampling and selection | `test_execution.py::test_S01_stochastic_repeats_cross_fit`, `test_execution.py::test_S01_selection_optimism_shrinks_out_of_sample` |
| S02 | Independent histories | `test_execution.py::test_S02_groups_not_cells_are_the_unit` |
| S03 | Incomplete execution | `test_execution.py::test_S03_killed_process_resumes_without_repeating_completed_work` |
| S04 | Integrity | `test_execution.py::test_S04_sealed_scores_and_plan_cannot_be_edited`, `test_execution.py::test_S04_adapter_revision_change_blocks_resume_and_execution` |
| S05 | Privacy | `test_measurement.py::test_S05_reader_sees_exactly_one_request_and_no_private_data`, `test_measurement.py::test_deterministic_reports_and_public_redaction`, `test_free_form.py::test_S05_credentials_never_reach_any_file_or_message` |
| S06 | Resource limits | `test_execution.py::test_S06_hard_call_cap_holds_under_concurrency_and_retries`, `test_execution.py::test_S06_uncertain_call_blocks_until_explicitly_released` |
| S07 | Provenance | `test_measurement.py::test_S07_recompute_every_aggregate_from_exports` |
| S08 | Delivery | `test_cli.py::test_S08_readme_quick_start_runs_as_written`, `test_cli.py::test_S08_tutorial_python_blocks_run`, `test_cli.py::test_S08_published_schemas_are_current_and_accept_examples` |
