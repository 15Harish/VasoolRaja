from evaluation.protocol_evaluator import run_protocol_evaluation


def test_final_approved_six_agent_protocol(tmp_path):
    report = run_protocol_evaluation(tmp_path / "protocol.json")

    assert report.overall_status == "PASS"
    assert report.handoff_accuracy == 1.0
    assert report.scenario_accuracy == 1.0
    assert report.human_approval_policy_accuracy == 1.0
    assert report.consequential_actions_executed == 0
