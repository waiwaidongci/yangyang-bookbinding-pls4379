"""Calibrate a compact test-coupon representation against two mock binding responses."""
from collections import defaultdict

import numpy as np
from sklearn.cross_decomposition import PLSRegression


MEASUREMENTS = ("board_mm", "moisture_pct", "bend_n", "warp_mm", "grain_delta_n", "absorb_s")
RESPONSES = ("prototype_gap_mm", "hinge_rebound_deg")


def _matrix(rows, fields):
    return np.array([[row[field] for field in fields] for row in rows], dtype=float)


def _split(rows):
    suppliers = defaultdict(set)
    owner_by_lot = {}
    for row in rows:
        lot, supplier = row["lot"], row["supplier"]
        old = owner_by_lot.setdefault(lot, supplier)
        if old != supplier:
            raise ValueError(f"Board lot {lot} must have exactly one supplier.")
        suppliers[supplier].add(lot)
    if len(owner_by_lot) < 6:
        raise ValueError("Provide measurements from at least six board lots.")
    held_out = {lot for lots in suppliers.values() for lot in sorted(lots)[::4] if len(lots) > 1}
    if not held_out:
        raise ValueError("At least one supplier must contribute more than one lot.")
    return np.array([row["lot"] in held_out for row in rows]), sorted(held_out)


def evaluate(rows, params):
    test, lots = _split(rows)
    measurements, responses = _matrix(rows, MEASUREMENTS), _matrix(rows, RESPONSES)
    train_x, train_y = measurements[~test], responses[~test]
    if len(train_x) < 8 or int(test.sum()) < 6:
        raise ValueError("Fit lots need eight test coupons and held-out lots need six.")
    if any(np.ptp(train_y, axis=0) < 1e-8):
        raise ValueError("Both binding responses must have variation in fit lots.")
    if np.linalg.matrix_rank(train_x - train_x.mean(axis=0)) < params.components:
        raise ValueError("Not enough independent fit-lot measurements for the requested dimensions.")
    model = PLSRegression(n_components=params.components, scale=True, max_iter=700).fit(train_x, train_y)
    if len(model.n_iter_) != params.components:
        raise ValueError("The response signal was exhausted before the requested dimensions.")
    scores = model.transform(measurements)
    predicted = model.predict(measurements)
    train_min, train_max = train_x.min(axis=0), train_x.max(axis=0)
    outside = ((measurements < train_min) | (measurements > train_max)).any(axis=1)
    error = np.abs(predicted[test] - responses[test]).mean(axis=0)
    records = []
    for index, row in enumerate(rows):
        gap, rebound = predicted[index]
        records.append({
            "id": row["id"], "lot": row["lot"], "supplier": row["supplier"], "board_mm": row["board_mm"],
            "latent_axis_1": round(float(scores[index, 0]), 6),
            "other_latent_axes": ",".join(f"{float(value):.6f}" for value in scores[index, 1:]),
            "predicted_gap_mm": round(float(gap), 6), "predicted_rebound_deg": round(float(rebound), 6),
            "validation_lot": bool(test[index]), "outside_fit_ranges": bool(outside[index]),
            "review": bool(outside[index] or gap > 4 or rebound > 22 or gap < 0 or rebound < 0),
        })
    return {
        "metrics": {"holdout_gap_mae_mm": round(float(error[0]), 6),
                    "holdout_rebound_mae_deg": round(float(error[1]), 6)},
        "diagnostics": {"fit_coupons": len(train_x), "holdout_coupons": int(test.sum()), "holdout_lots": lots,
                        "components": params.components, "fields": list(MEASUREMENTS),
                        "rotations": model.x_rotations_.round(8).tolist()},
        "records": records,
    }
