"""Input contract for 手工装订封面板样块选配."""
from pydantic import BaseModel, ConfigDict, Field


SLUG = 'yangyang-bookbinding-pls'
TITLE = '手工装订封面板样块选配'
METHOD = '偏最小二乘降维（PLS）'
TEAM = '梧岫装订工作室的四人封面配板组'
WORKFLOW = '每批纸板先测含水、回直、翘曲和板厚，再试糊选封面。单按硬度选板会漏过合页回弹，按全部六项逐板挑选费时，同批取样也会虚高留出效果。'
DOWNSTREAM = '交接按整批纸板留出验证的低维轴、两项典型装订结果及按样册格式安排的试装切样单。'
RESOURCE = 'cover-board-coupons'
SAMPLE_FILE = 'wuxiu-board-coupon-c18.json'
MIN_ROWS = 35


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True)
    id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    supplier: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    lot: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    board_mm: float = Field(ge=0.8, le=5)
    moisture_pct: float = Field(ge=2, le=13)
    bend_n: float = Field(ge=4, le=75)
    warp_mm: float = Field(ge=0, le=8)
    grain_delta_n: float = Field(ge=0, le=40)
    absorb_s: float = Field(ge=1, le=120)
    prototype_gap_mm: float = Field(ge=0, le=15)
    hinge_rebound_deg: float = Field(ge=0, le=50)


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    components: int = Field(2, ge=1, le=3)


def normalize(rows):
    identifiers = {row["id"] for row in rows}
    if len(identifiers) != len(rows):
        raise ValueError("Observation IDs must be unique within a batch.")
    return rows
