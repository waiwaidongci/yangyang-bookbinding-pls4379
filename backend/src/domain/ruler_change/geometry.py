"""半平面交集：校准允差条带在换算参数平面 (a, b) 上的相容集。

每条校准记录满足 ``|a*x + b - t| <= tol``，即两条半平面：

    a*x + b <= t + tol
    a*x + b >= t - tol

相容集是凸多边形（可能为空，也可能无界）。换算对板厚是线性函数，
线性函数在凸多边形上的极值都在顶点取得，因此顶点枚举足以覆盖
“每一种相容换算”的检查。
"""
from dataclasses import dataclass

EPS = 1e-12


@dataclass(frozen=True)
class HalfPlane:
    """约束 ``n0 * a + n1 * b <= c``。"""

    n0: float
    n1: float
    c: float

    @classmethod
    def strip(cls, x, t, tol):
        """校准点 (x=新尺读数, t=旧尺读数) 的两条边界半平面。"""
        # a*x + b <= t + tol；  -(a*x + b) <= -(t - tol) = tol - t
        return (cls(x, 1.0, t + tol), cls(-x, -1.0, tol - t))

    def value(self, point):
        a, b = point
        return self.n0 * a + self.n1 * b

    def inside(self, point):
        return self.value(point) <= self.c + EPS


@dataclass(frozen=True)
class Polygon:
    """(a, b) 平面上的凸多边形，顶点按序排列。"""

    vertices: tuple
    bounded: bool

    def __iter__(self):
        return iter(self.vertices)

    def __len__(self):
        return len(self.vertices)

    def contains(self, point):
        # 凸多边形：点在所有边的内侧。构造时的半平面没有保留下来，
        # 因此用顶点叉积判断转向一致性。
        if len(self.vertices) < 3:
            return False
        signs = []
        for i, start in enumerate(self.vertices):
            end = self.vertices[(i + 1) % len(self.vertices)]
            cross = ((end[0] - start[0]) * (point[1] - start[1])
                     - (end[1] - start[1]) * (point[0] - start[0]))
            if abs(cross) > EPS:
                signs.append(cross > 0)
        return not signs or all(signs) or not any(signs)

    def extremes(self, coefficient_a, coefficient_b):
        """线性函数 c_a*a + c_b*b 在多边形上的 (最小值, 最大值)。"""
        values = [coefficient_a * a + coefficient_b * b for a, b in self.vertices]
        return min(values), max(values)


def _intersect(start, end, plane):
    """线段 start->end 与边界直线 n·p = c 的交点。"""
    denom = plane.value(end) - plane.value(start)
    if abs(denom) <= EPS:
        return start
    ratio = (plane.c - plane.value(start)) / denom
    return (start[0] + ratio * (end[0] - start[0]),
            start[1] + ratio * (end[1] - start[1]))


def clip(polygon, plane):
    """Sutherland-Hodgman 裁剪，返回新的顶点元组（可能为空）。"""
    if not polygon:
        return ()
    output = []
    previous = polygon[-1]
    previous_inside = plane.inside(previous)
    for current in polygon:
        current_inside = plane.inside(current)
        if current_inside:
            if not previous_inside:
                output.append(_intersect(previous, current, plane))
            output.append(current)
        elif previous_inside:
            output.append(_intersect(previous, current, plane))
        previous, previous_inside = current, current_inside
    return tuple(output)


def feasible_polygon(halfplanes, bound=1.0e6):
    """求半平面交集。

    返回 :class:`Polygon`；交集为空返回 ``None``。先用一个足够大的
    包围盒承载无界区域，若结果触及包围盒内缘则标记 ``bounded=False``，
    调用方必须把无界解当作“无法对全部相容换算做有限核对”处理。
    """
    box = ((-bound, -bound), (bound, -bound), (bound, bound), (-bound, bound))
    vertices = box
    for plane in halfplanes:
        vertices = clip(vertices, plane)
        if len(vertices) < 3:
            return None
    inner = bound * (1.0 - 1e-7)
    bounded = all(abs(a) < inner and abs(b) < inner for a, b in vertices)
    return Polygon(vertices=tuple(vertices), bounded=bounded)
