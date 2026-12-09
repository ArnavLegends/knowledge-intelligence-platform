"""Acceptance checks for the isolated mixed-format retrieval benchmark."""

from evaluation.run_mixed_format_evaluation import run_evaluation


def test_mixed_format_benchmark_resolves_labels_to_source_ids_and_locators():
    report = run_evaluation()
    sources = {source["alias"]: source for source in report["sources"]}
    cases = {case["case_id"]: case for case in report["cases"]}

    assert sources["retention-2025"]["media_type"] == "application/pdf"
    assert sources["retention-2025"]["encryption"] == "password"
    assert (
        sources["maintenance"]["document_id"]
        == sources["maintenance-copy"]["document_id"]
    )
    assert (
        sources["maintenance"]["document_id"]
        != sources["maintenance-version"]["document_id"]
    )
    assert (
        sources["scanned-manual"]["document_id"] not in report["indexed_document_ids"]
    )
    assert sources["maintenance"]["chunks"] > 20

    conflict = cases["contradictory-retention-policies"]
    assert set(conflict["expected_document_ids"]) == {
        sources["retention-2025"]["document_id"],
        sources["retention-2026"]["document_id"],
    }
    assert conflict["required_document_coverage_at_5"] == 1
    assert {item["alias"] for item in conflict["reference_checks"]} == {
        "retention-2025",
        "retention-2026",
    }
    assert all(item["valid"] for item in conflict["reference_checks"])
    assert len(conflict["ranked_document_ids"]) == len(
        set(conflict["ranked_document_ids"])
    )
    assert cases["missing-identifier"]["ranked_document_ids"] == []
    for case_id in (
        "topical-overlap",
        "quarterly-actual",
        "quarterly-forecast",
        "vendor-owner",
    ):
        assert cases[case_id]["required_document_coverage_at_5"] == 1
        assert all(item["valid"] for item in cases[case_id]["reference_checks"])


def test_mixed_format_benchmark_rebuilds_stable_ids_and_ranking():
    first = run_evaluation()
    second = run_evaluation()
    for key in ("sources", "cases", "metrics"):
        assert first[key] == second[key]
