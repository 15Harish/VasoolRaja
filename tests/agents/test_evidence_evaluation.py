from evaluation.evidence_evaluator import run_evidence_benchmark


def test_evidence_dataset_benchmark_meets_gate(tmp_path):
    report = run_evidence_benchmark(tmp_path / "benchmark.json")

    assert report.evidence_support_accuracy == 1.0
    assert report.contradiction_detection_accuracy == 1.0
    assert report.missing_evidence_accuracy == 1.0
    assert report.cross_document_accuracy == 1.0
    assert report.evidence_link_accuracy == 1.0
    assert report.unsupported_claim_rate == 0.0
