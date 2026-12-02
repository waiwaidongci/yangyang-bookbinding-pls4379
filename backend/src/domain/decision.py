"""Handoff criterion for 手工装订封面板样块选配."""


RULE = {"metric": 'holdout_gap_mae_mm', "operator": '<=', "threshold": 0.70,
        "success_action": 'release_cover_board_mockup_cards', "fallback_action": 'repeat_board_coupon_and_binding_measurements'}


def handoff(result):
    value = result["metrics"][RULE["metric"]]
    eligible = value <= RULE["threshold"]
    return {
        **RULE, "observed": value, "eligible": eligible,
        "action": RULE["success_action"] if eligible else RULE["fallback_action"],
        "review_ids": [row["id"] for row in result["records"] if row["review"]],
    }
