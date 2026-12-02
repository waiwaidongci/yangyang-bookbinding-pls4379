"""领板台账：补录旧尺实测与装订确认并发时的拦截与续装规则。

状态机：

    accepted（已入账/待装订）
        └─ 只靠换算领的板，若入账后换算变无解 → held（拦截）
                └─ 补齐旧尺实测且达标 → accepted（凭原单续装）
        └─ confirm_binding → bound（已装订，按领板单回读原判，冻结）

关键不变量：

* 所有状态迁移在同一把可重入锁内完成，补录与装订确认可并发调用；
* 换算无解先入账的板会拦住“只靠换算”领到的板，未补录达标前不能装订；
* 旧尺实测达标的板不依赖换算，校准随后无解也不拦截；
* 已装订的板冻结在领板单的原判上，晚到校准不改判，回读返回原结论。
"""
import threading
from dataclasses import dataclass, field, replace
from enum import StrEnum

from .calibration import CalibrationState
from .release import ApprovedModel, BoardReading, decide_release


class OrderStatus(StrEnum):
    ACCEPTED = "accepted"
    HELD = "held"
    BOUND = "bound"
    REJECTED = "rejected"


@dataclass(frozen=True)
class LedgerEntry:
    board_id: str
    cover_format: str
    model_id: str
    basis: str
    status: str
    eligible: bool
    reason: str
    thickness_range_mm: tuple | None
    gap_range_mm: tuple | None
    rebound_range_deg: tuple | None
    audits: tuple = field(default_factory=tuple)

    @classmethod
    def from_decision(cls, decision, status):
        return cls(
            board_id=decision.board_id, cover_format=decision.cover_format,
            model_id=decision.model_id, basis=decision.basis, status=status,
            eligible=decision.eligible, reason=decision.reason,
            thickness_range_mm=decision.thickness_range_mm,
            gap_range_mm=decision.gap_range_mm,
            rebound_range_deg=decision.rebound_range_deg,
            audits=decision.audits,
        )


@dataclass(frozen=True)
class ReleaseOrder:
    """一张领板单：决定内容 + 台账状态。"""

    entry: LedgerEntry
    calibration_reason: str

    @property
    def board_id(self):
        return self.entry.board_id

    @property
    def status(self):
        return self.entry.status

    @property
    def eligible(self):
        return self.entry.eligible

    def readback(self):
        """按领板单回读原判（已装订板使用，不随后续校准变化）。"""
        return {
            "board_id": self.entry.board_id,
            "cover_format": self.entry.cover_format,
            "model_id": self.entry.model_id,
            "basis": self.entry.basis,
            "status": self.entry.status,
            "eligible": self.entry.eligible,
            "reason": self.entry.reason,
            "thickness_range_mm": self.entry.thickness_range_mm,
            "gap_range_mm": self.entry.gap_range_mm,
            "rebound_range_deg": self.entry.rebound_range_deg,
        }


class Ledger:
    def __init__(self):
        self._lock = threading.RLock()
        self._orders = {}
        self._readings = {}
        self._calibration = None
        self._models = {}

    # ---------- 台账配置 ----------
    def set_calibration(self, calibration):
        if not isinstance(calibration, CalibrationState):
            raise TypeError("calibration must be a CalibrationState instance.")
        with self._lock:
            self._calibration = calibration
            # 晚到校准改变相容集：只靠换算的在途板立即重判，必要时拦截。
            for board_id in list(self._orders):
                self._reapply(board_id)
            return calibration

    def register_model(self, model):
        if not isinstance(model, ApprovedModel):
            raise TypeError("model must be an ApprovedModel instance.")
        with self._lock:
            self._models[model.model_id] = model

    # ---------- 查询 ----------
    def get(self, board_id):
        with self._lock:
            order = self._orders.get(board_id)
            return replace(order) if order is not None else None

    def list_orders(self):
        with self._lock:
            return [replace(order) for order in self._orders.values()]

    def reading(self, board_id):
        with self._lock:
            return self._readings.get(board_id)

    # ---------- 入账 ----------
    def admit(self, reading, cover_format, model):
        """按当前校准状态判定并把领板单入账。

        达标单进入 accepted（换算单在换算随后无解时会被转 held）；
        不达标单以 rejected 留痕，不进入装订流程。
        """
        self.register_model(model)
        with self._lock:
            if self._calibration is None:
                raise ValueError("calibration state must be set before admitting boards.")
            if reading.board_id in self._orders:
                raise ValueError(f"release order for {reading.board_id} already exists.")
            decision = decide_release(reading, cover_format, model, self._calibration)
            self._readings[reading.board_id] = reading
            status = OrderStatus.ACCEPTED if decision.eligible else OrderStatus.REJECTED
            self._orders[reading.board_id] = ReleaseOrder(
                entry=LedgerEntry.from_decision(decision, status),
                calibration_reason=self._calibration.reason,
            )
            return replace(self._orders[reading.board_id])

    # ---------- 补录旧尺实测（可与装订确认并发） ----------
    def supplement_old_reading(self, board_id, old_reading, model=None):
        """补录旧尺实测：拦截单达标后凭原单续装，不达标保持拦截。"""
        with self._lock:
            order = self._orders.get(board_id)
            if order is None:
                raise KeyError(f"no release order for board {board_id}.")
            if order.status == OrderStatus.BOUND:
                # 已装订板冻结原判，补录只存档、不改判。
                reading = self._readings[board_id]
                self._readings[board_id] = BoardReading(
                    reading.board_id, reading.new_reading, old_reading, reading.lot)
                return replace(order)
            if order.status == OrderStatus.REJECTED:
                # 入账即拒的单子保留复核留痕，不允许通过补录改写，也不写入读数；
                # 需要走旧尺实测的板应在入账前补好读数后重新提交。
                raise PermissionError(
                    f"board {board_id} was rejected at admission; supplement cannot reopen the order."
                )
            reading = self._readings[board_id]
            reading = BoardReading(reading.board_id, reading.new_reading, old_reading, reading.lot)
            self._readings[board_id] = reading
            chosen_model = model or self._models[order.entry.model_id]
            decision = decide_release(reading, order.entry.cover_format, chosen_model, self._calibration)
            if decision.eligible:
                # 凭原单续装：保留同一 board_id 与版式，刷新为当前达标的判定依据。
                new_status = OrderStatus.ACCEPTED if order.status == OrderStatus.HELD else order.status
                new_entry = LedgerEntry.from_decision(decision, new_status)
            else:
                new_entry = replace(
                    LedgerEntry.from_decision(decision, order.entry.status),
                    status=OrderStatus.HELD,
                )
            self._orders[board_id] = ReleaseOrder(entry=new_entry,
                                                   calibration_reason=self._calibration.reason)
            return replace(self._orders[board_id])

    # ---------- 装订确认 ----------
    def confirm_binding(self, board_id):
        """确认装订：held 单被拦截，accepted 单装订并冻结原判。"""
        with self._lock:
            order = self._orders.get(board_id)
            if order is None:
                raise KeyError(f"no release order for board {board_id}.")
            if order.status == OrderStatus.BOUND:
                return replace(order)
            if order.status == OrderStatus.HELD:
                raise PermissionError(
                    f"board {board_id} is held: conversion became infeasible and no qualifying "
                    "old-ruler measurement has been supplemented."
                )
            if order.status == OrderStatus.REJECTED:
                raise PermissionError(f"board {board_id} was rejected at admission and cannot be bound.")
            frozen = replace(order.entry, status=OrderStatus.BOUND)
            self._orders[board_id] = ReleaseOrder(entry=frozen,
                                                   calibration_reason=order.calibration_reason)
            return replace(self._orders[board_id])

    def readback(self, board_id):
        """已装订板按领板单回读原判。"""
        with self._lock:
            order = self._orders.get(board_id)
            if order is None:
                raise KeyError(f"no release order for board {board_id}.")
            return order.readback()

    # ---------- 内部重判 ----------
    def _reapply(self, board_id):
        order = self._orders[board_id]
        if order.status == OrderStatus.BOUND:
            return  # 已装订按原单回读，晚到校准不改判。
        reading = self._readings[board_id]
        model = self._models[order.entry.model_id]
        decision = decide_release(reading, order.entry.cover_format, model, self._calibration)
        if order.status == OrderStatus.REJECTED:
            # 入账时即不达标：保留 rejected 留痕，仅刷新理由。
            self._orders[board_id] = ReleaseOrder(
                entry=replace(order.entry, reason=decision.reason),
                calibration_reason=self._calibration.reason,
            )
            return
        if decision.eligible:
            new_entry = LedgerEntry.from_decision(decision, OrderStatus.ACCEPTED)
        elif order.entry.basis == "new_ruler_conversion":
            # 无解先入账：拦住只靠换算领到的板。
            new_entry = LedgerEntry.from_decision(decision, OrderStatus.HELD)
        else:
            new_entry = LedgerEntry.from_decision(decision, order.entry.status)
        self._orders[board_id] = ReleaseOrder(entry=new_entry,
                                               calibration_reason=self._calibration.reason)
