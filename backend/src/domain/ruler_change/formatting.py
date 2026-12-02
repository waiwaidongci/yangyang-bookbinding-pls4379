"""样册版式：三项指标（板厚、缝隙、回弹）的区间与记录精度。

“符合指定版式”指数值落入版式给定的闭区间，并按样册规定的小数位
量化记录（模拟样册格线）。换算后的板厚随换算参数变化，因此按区间核对：
只有 *每一种* 相容换算下的结果都合格，才算板厚这一项合格。
"""
import math
from dataclasses import dataclass

# 与 domain/handoff.py 的三种封面版式保持同一组名称与量纲。
# (下限, 上限, 记录小数位)
THICKNESS_LAYOUTS = {
    "flush_album": (2.50, 5.00, 3),
    "pocket_book": (2.05, 5.00, 3),
    "case_binding": (2.30, 5.00, 3),
}
GAP_LAYOUTS = {
    "flush_album": (0.0, 2.70, 3),
    "pocket_book": (0.0, 3.20, 3),
    "case_binding": (0.0, 3.50, 3),
}
REBOUND_LAYOUTS = {
    "flush_album": (0.0, 20.0, 2),
    "pocket_book": (0.0, 16.0, 2),
    "case_binding": (0.0, 19.0, 2),
}


@dataclass(frozen=True)
class LayoutSpec:
    name: str
    lower: float
    upper: float
    decimals: int
    unit: str

    def __post_init__(self):
        if not (math.isfinite(self.lower) and math.isfinite(self.upper)):
            raise ValueError("layout bounds must be finite.")
        if self.lower > self.upper:
            raise ValueError("layout lower bound cannot exceed upper bound.")
        if self.decimals < 0:
            raise ValueError("decimals must be non-negative.")

    @property
    def step(self):
        return 10.0 ** (-self.decimals)

    def quantize(self, value):
        """按样册小数位记录，半进位，结果对同一规格确定。"""
        scale = 10 ** self.decimals
        return float(math.floor(value * scale + 0.5) / scale)

    def fit_value(self, value):
        """单个（记录）数值是否落在版式闭区间内。"""
        return math.isfinite(value) and self.lower <= value <= self.upper

    def fit_range(self, lower, upper):
        """整个取值区间是否都落在版式内。

        原始边界先按样册精度量化；量化后的最小/最大记录值都在区间内，
        则区间覆盖到的每一条样册格线都有效。
        """
        if not (math.isfinite(lower) and math.isfinite(upper)) or lower > upper:
            return False
        # 原始边界本身必须在版式内，量化后的记录值也不得越出闭区间。
        if lower < self.lower or upper > self.upper:
            return False
        recorded_low, recorded_high = self.quantize(lower), self.quantize(upper)
        return self.fit_value(recorded_low) and self.fit_value(recorded_high)


def thickness_spec_for(format_name):
    lower, upper, decimals = THICKNESS_LAYOUTS[format_name]
    return LayoutSpec(f"{format_name}.board_thickness_mm", lower, upper, decimals, "mm")


def gap_spec_for(format_name):
    lower, upper, decimals = GAP_LAYOUTS[format_name]
    return LayoutSpec(f"{format_name}.prototype_gap_mm", lower, upper, decimals, "mm")


def rebound_spec_for(format_name):
    lower, upper, decimals = REBOUND_LAYOUTS[format_name]
    return LayoutSpec(f"{format_name}.hinge_rebound_deg", lower, upper, decimals, "deg")


def specs_for_format(format_name):
    if format_name not in THICKNESS_LAYOUTS:
        raise KeyError(f"unknown cover format: {format_name}")
    return {
        "thickness": thickness_spec_for(format_name),
        "gap": gap_spec_for(format_name),
        "rebound": rebound_spec_for(format_name),
    }


def fit_layout(spec, value):
    return spec.fit_value(value)


def range_fits_layout(spec, lower, upper):
    return spec.fit_range(lower, upper)
