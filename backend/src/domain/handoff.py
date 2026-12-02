"""Rotate among cover formats when reserving mock-up coupons, once per source lot."""
from collections import Counter


# Cover formats have independently set prototype test envelopes.
FORMATS = (
    ("flush_album", 2.70, 20.0, 2.50),
    ("pocket_book", 3.20, 16.0, 2.05),
    ("case_binding", 3.50, 19.0, 2.30),
)


def _margin(row, gap, rebound, thickness):
    return min((gap - row["predicted_gap_mm"]) / gap,
               (rebound - row["predicted_rebound_deg"]) / rebound,
               (row["board_mm"] - thickness) / thickness)


def plan(records, capacity):
    candidates = [row for row in records if not row["review"]]
    items = []
    used_lots = set()
    while len(items) < capacity:
        before = len(items)
        for name, gap, rebound, thickness in FORMATS:
            if len(items) >= capacity:
                break
            available = [(_margin(row, gap, rebound, thickness), row["id"], row)
                         for row in candidates if row["lot"] not in used_lots]
            if not available:
                continue
            margin, _, best = min(available, key=lambda entry: (-entry[0], entry[1]))
            if margin < 0:
                continue
            used_lots.add(best["lot"])
            items.append({"id": best["id"], "lot": best["lot"], "supplier": best["supplier"],
                          "cover_format": name, "fit_margin": round(margin, 6), "test_gap_limit_mm": gap,
                          "test_rebound_limit_deg": rebound})
        if len(items) == before:
            break
    return {"items": items, "capacity_unit": "one_board_coupon_mockup",
            "format_slots": dict(Counter(item["cover_format"] for item in items)),
            "unused_slots": capacity - len(items), "excluded_coupon_count": len(records) - len(candidates),
            "fit_candidates_by_format": {name: sum(_margin(row, gap, rebound, thickness) >= 0 for row in candidates)
                                         for name, gap, rebound, thickness in FORMATS}}
