"""用换算后的板厚和获批模型估计缝隙、回弹，并按版式决定是否领板。"""
import math
from dataclasses import dataclass, field

from .calibration import CalibrationState
from .formatting import specs_for_format


@dataclass(frozen=True)
class ApprovedModel:
    """获批的板厚→装订指标模型。

    缝隙与回弹只依赖换算后的板厚；构造时在验收量程上核对单调性，
    保证“板厚取值区间”可以直接映射为指标取值区间。
    """

    model_id: str
    gap: object
    rebound: object
    valid_thickness_range: tuple = (0.8, 5.0)

    def __post_init__(self):
        low, high = self.valid_thickness_range
        probe = [low + (high - low) * i / 64.0 for i in range(65)]
        gap_values = [self.gap(x) for x in probe]
        rebound_values = [self.rebound(x) for x in probe]
        for label, values in (("gap", gap_values), ("rebound", rebound_values)):
            if any(not math.isfinite(v) for v in values):
                raise ValueError(f"approved model {label} produced non-finite output.")
            diffs = [b - a for a, b in zip(values, values[1:])]
            if not (all(d >= -1e-12 for d in diffs) or all(d <= 1e-12 for d in diffs)):
                raise ValueError(f"approved model {label} must be monotone over the validated range.")

    def predict(self, thickness):
        return self.gap(thickness), self.rebound(thickness)


@dataclass(frozen=True)
class BoardReading:
    """一块板的读数：新尺读数必有，旧尺实测可后补。"""

    board_id: str
    new_reading: float
    old_reading: float | None = None
    lot: str = ""

    def __post_init__(self):
        if not math.isfinite(self.new_reading):
            raise ValueError("new_reading must be finite.")
        if self.old_reading is not None and not math.isfinite(self.old_reading):
            raise ValueError("old_reading must be finite when provided.")


@dataclass(frozen=True)
class ConversionAudit:
    slope: float
    intercept: float
    thickness_mm: float
    gap_mm: float
    rebound_deg: float
    fits: dict
    failures: tuple


@dataclass(frozen=True)
class ReleaseDecision:
    board_id: str
    cover_format: str
    model_id: str
    eligible: bool
    basis: str  # "new_ruler_conversion" | "old_ruler_measurement" | "blocked"
    reason: str
    thickness_range_mm: tuple | None
    gap_range_mm: tuple | None
    rebound_range_deg: tuple | None
    audits: tuple = field(default_factory=tuple)

    def as_order(self):
        """转成可入账的领板单内容。"""
        return {
            "board_id": self.board_id,
            "cover_format": self.cover_format,
            "model_id": self.model_id,
            "eligible": self.eligible,
            "basis": self.basis,
            "reason": self.reason,
            "thickness_range_mm": self.thickness_range_mm,
            "gap_range_mm": self.gap_range_mm,
            "rebound_range_deg": self.rebound_range_deg,
        }


def _audit_conversion(slope, intercept, reading, model, specs):
    thickness = slope * reading.new_reading + intercept
    gap, rebound = model.predict(thickness)
    fits = {
        "thickness": specs["thickness"].fit_value(thickness),
        "gap": specs["gap"].fit_value(gap),
        "rebound": specs["rebound"].fit_value(rebound),
    }
    failures = tuple(name for name, ok in fits.items() if not ok)
    return ConversionAudit(round(slope, 9), round(intercept, 9), thickness, gap, rebound, fits, failures)


def _decision_from_audits(board_id, cover_format, model, audits):
    thicknesses = [item.thickness_mm for item in audits]
    gaps = [item.gap_mm for item in audits]
    rebounds = [item.rebound_deg for item in audits]
    all_failures = sorted({name for item in audits for name in item.failures})
    eligible = not all_failures
    reason = ("all three items fit the layout under every compatible conversion"
              if eligible else f"layout fails for: {', '.join(all_failures)}")
    return ReleaseDecision(
        board_id=board_id, cover_format=cover_format, model_id=model.model_id,
        eligible=eligible, basis="new_ruler_conversion", reason=reason,
        thickness_range_mm=(min(thicknesses), max(thicknesses)),
        gap_range_mm=(min(gaps), max(gaps)),
        rebound_range_deg=(min(rebounds), max(rebounds)),
        audits=tuple(audits),
    )


def decide_release(reading, cover_format, model, calibration):
    """按当前校准状态判定一块板能否领用。

    规则：

    * 换算相容集有界且非空：枚举顶点换算（线性指标的极值都在顶点），
      板厚、缝隙、回弹三项在每种换算下都符合版式才放行；
    * 换算无解或无界（含晚到校准导致的无解）：停用新尺换算，只有
      旧尺实测本身按同一版式达标才放行；
    * 其余情况拦截。
    """
    if not isinstance(calibration, CalibrationState):
        raise TypeError("calibration must be a CalibrationState instance.")
    specs = specs_for_format(cover_format)

    if not calibration.conversions_disabled:
        audits = [
            _audit_conversion(slope, intercept, reading, model, specs)
            for slope, intercept in calibration.vertex_conversions()
        ]
        return _decision_from_audits(reading.board_id, cover_format, model, audits)

    if reading.old_reading is not None:
        # 旧尺实测即板厚本身：以单位读数 x=1、截距=实测值复用同一套三项核对。
        audit = _audit_conversion(
            0.0, reading.old_reading,
            BoardReading(reading.board_id, 1.0, reading.old_reading, reading.lot),
            model, specs,
        )
        eligible = not audit.failures
        return ReleaseDecision(
            board_id=reading.board_id, cover_format=cover_format, model_id=model.model_id,
            eligible=eligible,
            basis="old_ruler_measurement",
            reason=("old-ruler measurement fits all three layout items"
                    if eligible else f"old-ruler measurement layout fails for: {', '.join(audit.failures)}"),
            thickness_range_mm=(reading.old_reading, reading.old_reading),
            gap_range_mm=(audit.gap_mm, audit.gap_mm),
            rebound_range_deg=(audit.rebound_deg, audit.rebound_deg),
            audits=(audit,),
        )

    return ReleaseDecision(
        board_id=reading.board_id, cover_format=cover_format, model_id=model.model_id,
        eligible=False, basis="blocked",
        reason=f"new-ruler conversion disabled ({calibration.reason}) and no old-ruler measurement exists",
        thickness_range_mm=None, gap_range_mm=None, rebound_range_deg=None,
    )
