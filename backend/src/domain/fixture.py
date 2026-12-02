"""Synthetic test coupons, paired with mock booklet board-binding measurements."""
from random import Random


def sample_rows():
    rng = Random(76919)
    rows = []
    for index in range(180):
        lot, sample = divmod(index, 15)
        supplier = ("BARK", "FIBER", "LINEN")[lot // 4]
        fiber_grade = lot % 4
        bend_state, moisture_state = rng.gauss(0, 1), rng.gauss(0, 1)
        thickness = 2.45 + 0.26 * fiber_grade + 0.31 * bend_state + rng.gauss(0, 0.09)
        moisture = 6.6 + 0.95 * moisture_state + rng.gauss(0, 0.18)
        bend = 33 + 6.8 * bend_state + 2.4 * fiber_grade + rng.gauss(0, 1.3)
        warp = 2.48 + 0.78 * moisture_state + rng.gauss(0, 0.23)
        grain = 11 + 2.0 * bend_state + 1.8 * fiber_grade + rng.gauss(0, 0.8)
        absorb = 50 - 5.4 * moisture_state + rng.gauss(0, 1.2)
        gap = 2.72 + 0.6 * (warp - 2.48) + 0.21 * (moisture - 6.6) - 0.028 * (bend - 33) + rng.gauss(0, 0.15)
        rebound = 15 + 0.34 * (bend - 33) + 0.19 * (grain - 11) + 0.19 * (moisture - 6.6) + rng.gauss(0, 0.5)
        rows.append({
            "id": f"coupon-{lot + 1:02d}-{sample + 1:02d}", "supplier": supplier, "lot": f"board-lot-{lot + 1:02d}",
            "board_mm": round(thickness, 3), "moisture_pct": round(moisture, 3), "bend_n": round(bend, 3),
            "warp_mm": round(max(0, warp), 3), "grain_delta_n": round(grain, 3), "absorb_s": round(absorb, 3),
            "prototype_gap_mm": round(max(0, gap), 3), "hinge_rebound_deg": round(max(0, rebound), 3),
        })
    return rows
