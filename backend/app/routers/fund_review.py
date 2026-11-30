"""经费复核转交（接办）接口：接办凭证、补件、复核、签认、付款、对账。

路由层只做参数接收与结果透传，业务判断全部在 services/fund_review.py。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import fund_review as domain

router = APIRouter(prefix="/api/fund-review", tags=["经费复核转交"])


class HandoverPayload(BaseModel):
    fund_id: int
    accountant: str
    material_scope: str = "本经费单全部材料"
    sign_owner: str | None = None
    fund_code: str | None = None


class LegacyClaimPayload(BaseModel):
    fund_code: str
    accountant: str


class SupplementPayload(BaseModel):
    fund_id: int
    item: str
    channel: str = Field(description="paper / electronic / return")
    accountant: str
    amount: float | None = None
    eval_id: int | None = None
    return_reason: str = ""
    material_ready: bool = False
    reserve_only: bool = True
    received_before_reassign: bool = False


class TakeoverPayload(BaseModel):
    supplement_id: int
    accountant: str


class ReviewPayload(BaseModel):
    fund_id: int
    accountant: str
    conclusion: str
    eval_id: int | None = None
    return_reason: str = ""


class IssueReviewPayload(BaseModel):
    fund_id: int
    review_id: int
    accountant: str


class SignoffPayload(BaseModel):
    fund_id: int
    item: str
    amount: float
    accountant: str


class PayPayload(BaseModel):
    fund_id: int
    accountant: str
    items: list[str] | None = None


@router.post("/handovers")
def issue_handover(payload: HandoverPayload) -> dict[str, Any]:
    """转交复核：签发经费接办凭证（改派时旧凭证自动失效）。"""
    return domain.issue_handover(
        payload.fund_id, payload.accountant,
        material_scope=payload.material_scope,
        sign_owner=payload.sign_owner,
        fund_code=payload.fund_code,
    )


@router.post("/handovers/claim-legacy")
def claim_legacy(payload: LegacyClaimPayload) -> dict[str, Any]:
    """旧经费单按原编号补领接办凭证。"""
    return domain.claim_legacy_handover(payload.fund_code, payload.accountant)


@router.get("/handovers/{fund_id}")
def get_handover(fund_id: int) -> dict[str, Any]:
    handover = domain.current_handover(fund_id)
    if handover is None:
        return {"ok": False, "message": "该经费单暂无有效接办凭证", "handover": None}
    return {"ok": True, "handover": handover}


@router.post("/supplements")
def save_supplement(payload: SupplementPayload) -> dict[str, Any]:
    """保存补件（检查接办凭证，补件号回传原经费单与原服务评价）。"""
    return domain.save_supplement(
        payload.fund_id, payload.item, payload.channel, payload.accountant,
        amount=payload.amount, eval_id=payload.eval_id,
        return_reason=payload.return_reason,
        material_ready=payload.material_ready,
        reserve_only=payload.reserve_only,
        received_before_reassign=payload.received_before_reassign,
    )


@router.post("/supplements/{supplement_id}/takeover")
def confirm_takeover(supplement_id: int, payload: TakeoverPayload) -> dict[str, Any]:
    return domain.confirm_takeover(supplement_id, payload.accountant)


@router.post("/supplements/{supplement_id}/complete")
def complete_supplement(supplement_id: int, payload: TakeoverPayload) -> dict[str, Any]:
    return domain.complete_supplement(supplement_id, payload.accountant)


@router.get("/supplements/{fund_id}")
def list_supplements(fund_id: int) -> dict[str, Any]:
    return {"ok": True, "items": domain.supplements(fund_id)}


@router.post("/reviews")
def submit_review(payload: ReviewPayload) -> dict[str, Any]:
    """提交复核（仅当前接办会计；同结论重交只形成一份有效凭证）。"""
    return domain.submit_review(
        payload.fund_id, payload.accountant, payload.conclusion,
        eval_id=payload.eval_id, return_reason=payload.return_reason,
    )


@router.post("/reviews/issue")
def issue_review(payload: IssueReviewPayload) -> dict[str, Any]:
    return domain.issue_review(payload.fund_id, payload.review_id, payload.accountant)


@router.get("/reviews/{fund_id}")
def list_reviews(fund_id: int) -> dict[str, Any]:
    return {"ok": True, "items": domain.reviews(fund_id)}


@router.post("/signoffs")
def sign_amount(payload: SignoffPayload) -> dict[str, Any]:
    """分项签认（待补项不得计入，不得重复签认）。"""
    return domain.sign_amount(payload.fund_id, payload.item, payload.amount, payload.accountant)


@router.post("/payments")
def pay_items(payload: PayPayload) -> dict[str, Any]:
    """分项付款（已签认不重复付，预留只核销一笔）。"""
    return domain.pay_items(payload.fund_id, payload.accountant, payload.items)


@router.get("/signoffs/{fund_id}")
def list_signoffs(fund_id: int) -> dict[str, Any]:
    return {"ok": True, "items": domain.signoffs(fund_id)}


@router.get("/reconcile/{fund_id}")
def reconcile(fund_id: int) -> dict[str, Any]:
    """对账：谁能核销预留、应退给谁、已签认的 70 元会不会再进入付款。"""
    return domain.reconcile(fund_id)
