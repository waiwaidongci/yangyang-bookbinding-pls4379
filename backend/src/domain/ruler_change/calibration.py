"""校准片双尺读数与允差 → 相容线性换算集合。"""
import math
from dataclasses import dataclass

from .geometry import HalfPlane, Polygon, feasible_polygon


@dataclass(frozen=True)
class CalibrationPoint:
    """一片校准片的成对读数。

    ``new_reading`` 是新板厚尺读数 x，``old_reading`` 是旧尺读数 t，
    ``tolerance`` 是允许的换算偏差 |a*x + b - t|。
    """

    new_reading: float
    old_reading: float
    tolerance: float
    source: str = "calibration-shim"

    def __post_init__(self):
        for name, value in (("new_reading", self.new_reading),
                            ("old_reading", self.old_reading),
                            ("tolerance", self.tolerance)):
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite.")
        if self.tolerance < 0:
            raise ValueError("tolerance must be non-negative.")


@dataclass(frozen=True)
class CalibrationState:
    """截至某一时刻全部校准记录给出的换算相容集。"""

    points: tuple
    polygon: Polygon | None
    feasible: bool
    bounded: bool
    reason: str

    @property
    def conversions_disabled(self):
        """无解（含无界无法核对）时停用新尺换算。"""
        return not self.feasible or not self.bounded

    def halfplanes(self):
        planes = []
        for point in self.points:
            planes.extend(HalfPlane.strip(point.new_reading, point.old_reading, point.tolerance))
        return planes

    def contains(self, slope, intercept):
        return self.feasible and self.bounded and self.polygon.contains((slope, intercept))

    def converted_extremes(self, new_reading):
        """新尺读数 x 在全部相容换算下的旧尺当量区间 (min, max)。

        换算厚度 = a*x + b 是 (a, b) 的线性函数，极值在相容多边形顶点取得。
        """
        if self.conversions_disabled:
            raise ValueError("new-ruler conversion is disabled; no compatible conversion set.")
        return self.polygon.extremes(new_reading, 1.0)

    def vertex_conversions(self):
        """枚举相容多边形顶点对应的换算 (a, b)，覆盖全部线性极值。"""
        if self.conversions_disabled:
            return ()
        return tuple(self.polygon.vertices)


def evaluate_calibration(points):
    """汇总校准记录（含晚到补录），重新求相容换算集。"""
    points = tuple(points)
    if not points:
        return CalibrationState(points, None, False, False,
                                "no calibration record: new-ruler conversion cannot be established")
    halfplanes = []
    for point in points:
        halfplanes.extend(HalfPlane.strip(point.new_reading, point.old_reading, point.tolerance))
    polygon = feasible_polygon(halfplanes)
    if polygon is None:
        return CalibrationState(points, None, False, False,
                                "calibration strips have empty intersection: no compatible linear conversion")
    if not polygon.bounded:
        return CalibrationState(points, polygon, True, False,
                                "compatible conversions are unbounded and cannot be verified exhaustively")
    return CalibrationState(points, polygon, True, True,
                            f"{len(polygon.vertices)} vertex conversions enclose every compatible conversion")
