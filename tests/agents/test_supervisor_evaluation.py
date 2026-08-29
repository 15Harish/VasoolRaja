from evaluation.supervisor_evaluator import run_supervisor_benchmark


def test_supervisor_dataset_benchmark_meets_completion_thresholds(tmp_path):
    report = run_supervisor_benchmark(tmp_path / "benchmark.json")

    assert report.routing_accuracy == 1.0
    assert report.orchestration_tool_accuracy == 1.0
    assert report.lifecycle_accuracy == 1.0
    assert report.strategy_compatibility_accuracy == 1.0
    assert report.event_order_accuracy == 1.0
    assert report.chat_tool_selection_accuracy == 1.0
    assert report.evidence_link_accuracy == 1.0
    assert report.human_approval_policy_accuracy == 1.0
    assert report.unsupported_claim_rate == 0.0
