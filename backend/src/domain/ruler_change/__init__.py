"""换板厚尺后的校准、换算、领板与装订台账规则。

流程（见 README“换尺领用规则”）：

1. 校准片给出新尺读数 x 与旧尺读数 t，附允差 tol，所有满足
   ``|a*x + b - t| <= tol`` 的线性换算 ``旧尺当量 = a*x + b`` 构成相容集；
2. 板用新尺读数 x 时，换算后的板厚是随 (a, b) 变化的区间，缝隙、回弹由
   获批模型按板厚估计；三项（缝隙、回弹、板厚）在 *每一种* 相容换算下都
   满足指定版式，才允许仅凭换算领板；
3. 晚到的校准记录使相容集为空时，停用新尺换算；有旧尺实测且达标的板照常
   领用；
4. 补录旧尺实测与装订确认并发：已先入账但换算无解的板会拦住“只靠换算”
   领到的板；补齐旧尺实测并达标后凭原领板单续装；已装订的按领板单回读
   原判，不随后续校准变化改判。
"""

from .geometry import HalfPlane, Polygon, clip, feasible_polygon
from .calibration import CalibrationPoint, CalibrationState, evaluate_calibration
from .formatting import LayoutSpec, thickness_spec_for, fit_layout, range_fits_layout
from .release import ApprovedModel, BoardReading, ReleaseDecision, decide_release
from .ledger import Ledger, ReleaseOrder, LedgerEntry

__all__ = [
    "HalfPlane", "Polygon", "clip", "feasible_polygon",
    "CalibrationPoint", "CalibrationState", "evaluate_calibration",
    "LayoutSpec", "thickness_spec_for", "fit_layout", "range_fits_layout",
    "ApprovedModel", "BoardReading", "ReleaseDecision", "decide_release",
    "Ledger", "ReleaseOrder", "LedgerEntry",
]
