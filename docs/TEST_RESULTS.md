# Test results

Every row states what the test promises and what the run observed.

Run with `pytest -q`; live tests hit the real web and are marked `live`.

| File | Test | What it promises | Result |
| --- | --- | --- | --- |
| test_api.py | `test_health_endpoint` | Health reports the real library size and whether keys are present | PASSED |
| test_api.py | `test_guides_endpoint_and_filter` | Every shipped guide validates against the contract, and difficulty filters work | PASSED |
| test_api.py | `test_single_guide_endpoint` | One guide can be fetched by id, and an unknown id is a 404 | PASSED |
| test_api.py | `test_toolkit_page_parser_reads_managed_auth` | A Composio toolkit page is parsed for managed auth and schemes | PASSED |
| test_api.py | `test_synthesize_requires_no_keys` | The whole point: a guide can be produced with no LLM and no search key | PASSED |
| test_edge_cases.py | `test_provider_with_no_docs_is_unrated_and_says_what_it_tried` | no score, no invented requirements, the attempted URLs listed | PASSED |
| test_edge_cases.py | `test_login_walled_docs_are_treated_as_unreadable` | a sign-in shell is not documentation, so nothing is quoted from it | PASSED |
| test_edge_cases.py | `test_docs_without_requirements_score_with_a_reason_not_a_fabrication` | Easy is allowed only because the docs were read, and it says why | PASSED |
| test_edge_cases.py | `test_duplicate_requirements_across_pages_are_deduped` | one requirement, one quote, even when two pages say the same thing | PASSED |
| test_edge_cases.py | `test_marketing_page_copy_is_never_quoted_as_a_requirement` | a homepage sentence that mentions OAuth in passing evidences nothing | PASSED |
| test_edge_cases.py | `test_toolkit_page_without_an_auth_section_is_not_managed` | absence of the auth block is 'not managed', never a guess | PASSED |
| test_edge_cases.py | `test_empty_pages_and_probes_do_not_crash_and_are_reported` | an empty run still produces a valid, honest guide | PASSED |
| test_edge_cases.py | `test_probe_urls_reject_templates_and_placeholders` | documentation placeholders are never probed as if they were endpoints | PASSED |
| test_edge_cases.py | `test_large_toolkit_index_counts_without_loading_every_page` | the index count comes from link extraction, not 2,000 fetches | PASSED |
| test_edge_cases.py | `test_unrated_guide_renders_without_a_score_field` | an Unrated guide still validates and carries probe evidence | PASSED |
| test_edge_cases.py | `test_live_generation_for_an_app_outside_the_library` | a real app outside the library returns a scored or Unrated guide, never a crash | PASSED |
| test_edge_cases.py | `test_live_library_has_no_unsourced_requirement` | every requirement in the shipped library points at a fetched docs URL | PASSED |
| test_evidence.py | `test_library_validates_and_is_not_empty` |  | PASSED |
| test_evidence.py | `test_every_guide_carries_evidence` |  | PASSED |
| test_evidence.py | `test_requirements_and_gates_are_quoted` |  | PASSED |
| test_evidence.py | `test_probe_evidence_is_recorded_with_timestamps` |  | PASSED |
| test_evidence.py | `test_difficulty_is_explained` |  | PASSED |
| test_evidence.py | `test_find_wait_ignores_token_lifetimes` |  | PASSED |
| test_evidence.py | `test_find_wait_converts_weeks` |  | PASSED |
| test_evidence.py | `test_find_quotes_prefers_instructions_over_code` |  | PASSED |
| test_evidence.py | `test_score_difficulty_rewards_gates_and_audits` |  | PASSED |

**26 passed, 0 failed.**
