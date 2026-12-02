"""换尺校准、换算、领板与台账拦截规则的单元测试。

离线运行（无第三方依赖）：

    cd backend
    python3 -I -m unittest discover -s tests -v
"""
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from domain.ruler_change import (  # noqa: E402
    ApprovedModel,
    BoardReading,
    CalibrationPoint,
    Ledger,
    evaluate_calibration,
)
from domain.ruler_change.formatting import specs_for_format  # noqa: E402
from domain.ruler_change.geometry import HalfPlane, feasible_polygon  # noqa: E402


def linear_model(model_id="gap-linear"):
    return ApprovedModel(model_id, gap=lambda t: 0.5 + 0.4 * t,
                         rebound=lambda t: 2.0 + 3.0 * t)


class GeometryTests(unittest.TestCase):
    def test_strip_halfplanes_bound_tolerance_band(self):
        lower, upper = HalfPlane.strip(2.0, 3.0, 0.1)
        # 带内点 (a=1, b=1)：a*2+b=3，两条约束都满足。
        self.assertTrue(lower.inside((1.0, 1.0)))
        self.assertTrue(upper.inside((1.0, 1.0)))
        # 带外点 a*2+b=3.2：超出上界 0.1。
        self.assertFalse(lower.inside((1.0, 1.2)))
        # a*2+b=2.8：低于下界。
        self.assertFalse(upper.inside((1.0, 0.8)))

    def test_two_strips_produce_bounded_parallelogram_around_identity(self):
        planes = []
        for x, t in ((2.0, 2.0), (4.0, 4.0)):
            planes.extend(HalfPlane.strip(x, t, 0.02))
        polygon = feasible_polygon(planes)
        self.assertIsNotNone(polygon)
        self.assertTrue(polygon.bounded)
        self.assertEqual(len(polygon.vertices), 4)
        self.assertTrue(polygon.contains((1.0, 0.0)))  # 恒等换算必相容
        self.assertFalse(polygon.contains((1.1, 0.0)))  # 超出 1% 斜率带

    def test_empty_intersection_returns_none(self):
        planes = []
        for x, t in ((2.0, 2.0), (4.0, 4.0), (3.0, 3.5)):
            planes.extend(HalfPlane.strip(x, t, 0.001))
        self.assertIsNone(feasible_polygon(planes))

    def test_single_strip_is_unbounded(self):
        polygon = feasible_polygon(HalfPlane.strip(2.0, 2.0, 0.02))
        self.assertIsNotNone(polygon)
        self.assertFalse(polygon.bounded)

    def test_linear_extremes_on_vertices(self):
        state = evaluate_calibration([
            CalibrationPoint(2.0, 2.0, 0.02),
            CalibrationPoint(4.0, 4.0, 0.02),
        ])
        low, high = state.converted_extremes(3.0)
        self.assertAlmostEqual(low, 2.98, places=6)
        self.assertAlmostEqual(high, 3.02, places=6)


class CalibrationTests(unittest.TestCase):
    def test_no_records_disables_conversion(self):
        state = evaluate_calibration([])
        self.assertTrue(state.conversions_disabled)
        with self.assertRaises(ValueError):
            state.converted_extremes(3.0)

    def test_compatible_set_contains_identity_and_late_infeasible_record_disables(self):
        state = evaluate_calibration([
            CalibrationPoint(2.0, 2.0, 0.02),
            CalibrationPoint(4.0, 4.0, 0.02),
        ])
        self.assertFalse(state.conversions_disabled)
        self.assertTrue(state.contains(1.0, 0.0))

        # 晚到的校准记录与既有条带矛盾 → 无解 → 停用新尺换算。
        late = evaluate_calibration([
            CalibrationPoint(2.0, 2.0, 0.02),
            CalibrationPoint(4.0, 4.0, 0.02),
            CalibrationPoint(3.0, 3.5, 0.001),
        ])
        self.assertTrue(late.conversions_disabled)
        self.assertFalse(late.feasible)

    def test_unbounded_compatible_set_is_treated_as_disabled(self):
        state = evaluate_calibration([CalibrationPoint(2.0, 2.0, 0.02)])
        self.assertTrue(state.feasible)
        self.assertFalse(state.bounded)
        self.assertTrue(state.conversions_disabled)

    def test_invalid_calibration_point(self):
        with self.assertRaises(ValueError):
            CalibrationPoint(2.0, 2.0, -0.1)


class FormattingTests(unittest.TestCase):
    def test_boundaries_and_quantization(self):
        specs = specs_for_format("flush_album")
        self.assertTrue(specs["thickness"].fit_value(2.50))
        self.assertTrue(specs["thickness"].fit_value(5.00))
        self.assertFalse(specs["thickness"].fit_value(2.499))
        self.assertEqual(specs["rebound"].quantize(15.005), 15.01)
        self.assertEqual(specs["thickness"].quantize(2.9804), 2.98)

    def test_range_fits_only_when_quantized_bounds_inside_layout(self):
        spec = specs_for_format("flush_album")["thickness"]
        self.assertTrue(spec.fit_range(2.60, 2.90))
        # 量化后下边界跌破版式下限 2.50。
        self.assertFalse(spec.fit_range(2.4999, 2.90))
        self.assertFalse(spec.fit_range(2.60, 5.001))

    def test_unknown_format(self):
        with self.assertRaises(KeyError):
            specs_for_format("loose_leaf")


class ReleaseDecisionTests(unittest.TestCase):
    def setUp(self):
        self.model = linear_model()
        self.calibration = evaluate_calibration([
            CalibrationPoint(2.0, 2.0, 0.02),
            CalibrationPoint(4.0, 4.0, 0.02),
        ])

    def test_board_passes_under_every_compatible_conversion(self):
        decision = self._decide(3.0)
        self.assertTrue(decision.eligible)
        self.assertEqual(decision.basis, "new_ruler_conversion")
        # 每个顶点换算都有独立审计，且三项全部合格。
        self.assertEqual(len(decision.audits), 4)
        for audit in decision.audits:
            self.assertTrue(all(audit.fits.values()))

    def test_board_fails_when_some_conversion_breaks_thickness_layout(self):
        # x=2.5 时最不利换算给出约 2.39mm，低于 flush_album 的 2.50 下限。
        decision = self._decide(2.5)
        self.assertFalse(decision.eligible)
        self.assertIn("thickness", decision.reason)
        self.assertTrue(any("thickness" in audit.failures for audit in decision.audits))

    def test_board_fails_when_some_conversion_breaks_rebound_layout(self):
        # 取最小板厚版式 pocket_book，新尺读数大到回弹在某些换算下超 16°。
        decision = self._decide(4.8, cover_format="pocket_book")
        self.assertFalse(decision.eligible)
        self.assertTrue(
            any({"rebound"} & set(audit.failures) for audit in decision.audits)
        )

    def test_disabled_calibration_falls_back_to_old_ruler_measurement(self):
        disabled = evaluate_calibration([
            CalibrationPoint(2.0, 2.0, 0.001),
            CalibrationPoint(4.0, 4.0, 0.001),
            CalibrationPoint(3.0, 3.5, 0.001),
        ])
        ok = self._decide(3.0, old=3.0, calibration=disabled)
        self.assertTrue(ok.eligible)
        self.assertEqual(ok.basis, "old_ruler_measurement")

        bad = self._decide(3.0, old=2.40, calibration=disabled)
        self.assertFalse(bad.eligible)
        self.assertEqual(bad.basis, "old_ruler_measurement")
        self.assertIn("thickness", bad.reason)

        blocked = self._decide(3.0, calibration=disabled)
        self.assertFalse(blocked.eligible)
        self.assertEqual(blocked.basis, "blocked")

    def test_decreasing_model_still_yields_correct_intervals(self):
        model = ApprovedModel("decreasing", gap=lambda t: 4.0 - 0.3 * t,
                              rebound=lambda t: 20.0 - 2.0 * t)
        decision = self._decide(3.0, model=model)
        low_gap, high_gap = decision.gap_range_mm
        self.assertLess(low_gap, high_gap)  # 区间按最小/最大记录，与单调方向无关

    def test_model_must_be_monotone(self):
        with self.assertRaises(ValueError):
            ApprovedModel("wavy", gap=lambda t: (t - 3.0) ** 2,
                          rebound=lambda t: 3.0 * t)

    def _decide(self, reading, old=None, cover_format="flush_album", model=None, calibration=None):
        from domain.ruler_change import decide_release
        return decide_release(
            BoardReading(f"board-{reading}", reading, old),
            cover_format,
            model or self.model,
            calibration or self.calibration,
        )


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.ledger = Ledger()
        self.model = linear_model()
        self.feasible = evaluate_calibration([
            CalibrationPoint(2.0, 2.0, 0.02),
            CalibrationPoint(4.0, 4.0, 0.02),
        ])
        self.infeasible = evaluate_calibration([
            CalibrationPoint(2.0, 2.0, 0.001),
            CalibrationPoint(4.0, 4.0, 0.001),
            CalibrationPoint(3.0, 3.5, 0.001),
        ])
        self.ledger.set_calibration(self.feasible)

    def test_admit_requires_calibration_and_is_idempotent_per_board(self):
        ledger = Ledger()
        with self.assertRaises(ValueError):
            ledger.admit(BoardReading("b", 3.0), "flush_album", self.model)
        ledger.set_calibration(self.feasible)
        order = ledger.admit(BoardReading("b", 3.0), "flush_album", self.model)
        self.assertEqual(order.status, "accepted")
        with self.assertRaises(ValueError):
            ledger.admit(BoardReading("b", 3.0), "flush_album", self.model)

    def test_rejected_order_cannot_bind(self):
        # x=2.5 在某些换算下板厚不足，入账即拒绝。
        order = self.ledger.admit(BoardReading("thin", 2.5), "flush_album", self.model)
        self.assertEqual(order.status, "rejected")
        with self.assertRaises(PermissionError):
            self.ledger.confirm_binding("thin")

    def test_late_infeasible_calibration_holds_conversion_only_orders(self):
        self.ledger.admit(BoardReading("conv", 3.0), "flush_album", self.model)
        # 停用状态下凭旧尺实测入账的板不依赖换算。
        self.ledger.set_calibration(self.infeasible)
        self.ledger.admit(BoardReading("measured", 3.0, old_reading=3.0),
                          "flush_album", self.model)
        self.ledger.set_calibration(self.feasible)

        self.ledger.set_calibration(self.infeasible)  # 晚到记录，换算无解
        self.assertEqual(self.ledger.get("conv").status, "held")
        self.assertEqual(self.ledger.get("measured").status, "accepted")

        with self.assertRaises(PermissionError):
            self.ledger.confirm_binding("conv")
        bound = self.ledger.confirm_binding("measured")
        self.assertEqual(bound.status, "bound")

    def test_supplement_qualifying_old_reading_resumes_binding_with_original_order(self):
        self.ledger.admit(BoardReading("conv", 3.0), "flush_album", self.model)
        self.ledger.set_calibration(self.infeasible)
        self.assertEqual(self.ledger.get("conv").status, "held")

        resumed = self.ledger.supplement_old_reading("conv", 3.0)
        self.assertEqual(resumed.status, "accepted")
        self.assertEqual(resumed.board_id, "conv")  # 凭原单续装，不另开新单
        self.assertEqual(resumed.entry.basis, "old_ruler_measurement")

        bound = self.ledger.confirm_binding("conv")
        self.assertEqual(bound.status, "bound")
        self.assertEqual(self.ledger.readback("conv")["status"], "bound")

    def test_non_qualifying_supplement_keeps_hold(self):
        self.ledger.admit(BoardReading("conv", 3.0), "flush_album", self.model)
        self.ledger.set_calibration(self.infeasible)
        still_held = self.ledger.supplement_old_reading("conv", 2.40)
        self.assertEqual(still_held.status, "held")
        with self.assertRaises(PermissionError):
            self.ledger.confirm_binding("conv")

    def test_supplement_cannot_reopen_rejected_order(self):
        self.ledger.admit(BoardReading("thin", 2.5), "flush_album", self.model)
        with self.assertRaises(PermissionError):
            self.ledger.supplement_old_reading("thin", 3.0)
        # 被拒补录不得污染已存读数，也不得改变单子状态。
        self.assertIsNone(self.ledger.reading("thin").old_reading)
        self.assertEqual(self.ledger.get("thin").status, "rejected")

    def test_bound_board_freezes_verdict_against_later_calibration(self):
        self.ledger.admit(BoardReading("done", 3.0), "flush_album", self.model)
        self.ledger.confirm_binding("done")
        before = self.ledger.readback("done")
        self.ledger.set_calibration(self.infeasible)
        after = self.ledger.readback("done")
        self.assertEqual(self.ledger.get("done").status, "bound")
        self.assertEqual(before, after)  # 已装的按领板单回读原判

    def test_concurrent_supplement_and_binding_keeps_ledger_consistent(self):
        board_ids = [f"c-{i}" for i in range(24)]
        for board_id in board_ids:
            self.ledger.admit(BoardReading(board_id, 3.0), "flush_album", self.model)
        self.ledger.set_calibration(self.infeasible)  # 全部转 held

        barrier = threading.Barrier(len(board_ids))
        errors = []

        def worker(index, board_id):
            barrier.wait()
            try:
                if index % 2 == 0:
                    self.ledger.supplement_old_reading(board_id, 3.0)
                    self.ledger.confirm_binding(board_id)
                else:
                    # 补录前先尝试装订，必须被拦住；补录后续装成功。
                    try:
                        self.ledger.confirm_binding(board_id)
                    except PermissionError:
                        pass
                    else:
                        errors.append(f"{board_id} should have been held")
                    self.ledger.supplement_old_reading(board_id, 3.0)
                    self.ledger.confirm_binding(board_id)
            except Exception as exc:  # pragma: no cover - 并发下不应出现
                errors.append(f"{board_id}: {exc!r}")

        threads = [threading.Thread(target=worker, args=(i, bid))
                   for i, bid in enumerate(board_ids)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        for board_id in board_ids:
            order = self.ledger.get(board_id)
            self.assertEqual(order.status, "bound")
            self.assertEqual(order.readback()["basis"], "old_ruler_measurement")


if __name__ == "__main__":
    unittest.main()
