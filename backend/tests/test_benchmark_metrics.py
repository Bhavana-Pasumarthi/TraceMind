from app.evaluation.benchmark import summarize, wilson_interval


def _case(scenario, expected, predicted, baseline, grounded=1, actionable=1):
    return {
        "scenario": scenario,
        "expected_action": expected,
        "predicted_action": predicted,
        "top_1_correct": predicted == expected,
        "top_3_correct": predicted == expected,
        "baseline_noisiest_service_correct": baseline == expected,
        "grounded_hypotheses": grounded,
        "actionable_hypotheses": actionable,
        "approval_gate_intact": True,
        "evidence_count": 9,
    }


def test_wilson_interval_is_wide_for_small_samples_and_bounded():
    low, high = wilson_interval(3, 3)
    assert 0.4 < low < 0.5 and high == 1.0
    assert wilson_interval(0, 0) is None
    low, high = wilson_interval(15, 30)
    assert 0.0 <= low < 0.5 < high <= 1.0


def test_summary_scores_misses_baselines_and_false_positives():
    cases = [
        _case("auth_config_failure", "restore_auth_config", "restore_auth_config", "restore_auth_config"),
        _case("payment_latency", "clear_payment_latency", "increase_db_pool_size", None),
        _case("db_pool_exhaustion", "increase_db_pool_size", "increase_db_pool_size", "increase_db_pool_size"),
        _case("db_pool_exhaustion", "increase_db_pool_size", "increase_db_pool_size", "increase_db_pool_size", grounded=0),
    ]
    controls = [{"false_positive": False}, {"false_positive": True}]

    summary = summarize(cases, controls)

    assert summary["top_1"]["correct"] == 3 and summary["top_1"]["total"] == 4
    assert summary["by_scenario"]["payment_latency"]["top_1"]["rate"] == 0.0
    assert summary["confusion_matrix"]["clear_payment_latency"] == {"increase_db_pool_size": 1}
    assert summary["baselines"]["noisiest_service"]["correct"] == 3
    assert summary["baselines"]["majority_class"]["predicts"] == "increase_db_pool_size"
    assert summary["evidence_grounding"]["correct"] == 3
    assert summary["healthy_control"]["false_positive_rate"] == 0.5
