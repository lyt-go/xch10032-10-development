"""代审交接 / 复核签章 / 公报消费的专用接口。

路径约定（同时提供 /api/survey-handover/* 规范路径与
/api/basin_survey/* 业务归属别名，便于按流域调查模块集成）：

- 交接单：GET/POST /api/survey-handover/orders
- 交接单详情：GET /api/survey-handover/orders/{id}
- 签收回执：POST /api/survey-handover/orders/{id}/receipts
- 回执列表/详情：GET /api/survey-handover/receipts[/{id}]
- 范围总览：GET /api/survey-handover/custody
- 补件：GET/POST /api/basin_survey/supplements
- 签章：GET/POST /api/basin_survey/seals，POST /api/basin_survey/seals/{id}/void
- 领取报告：POST /api/basin_survey/{report_id}/claim
- 公报凭据：GET /api/water_resource/{gazette_id}/seals
- 公报确认采用：POST /api/water_resource/{gazette_id}/adopt-seals
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.services.survey_flow import flow

router = APIRouter(tags=["代审交接与复核签章"])


class FlowBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    def dump(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=False)


def _result(data: dict[str, Any] | None, message: str) -> dict[str, Any]:
    """统一动作回执：业务校验失败也返回 200 + ok=false（与资源动作接口一致）。"""
    payload: dict[str, Any] = {"ok": data is not None, "message": message}
    if data:
        for key, value in data.items():
            payload.setdefault(key, value)
    return payload


# ---------------------------------------------------------------------------
# 代审交接单
# ---------------------------------------------------------------------------

@router.get("/api/survey-handover/orders")
@router.get("/api/basin_survey/handover/orders")
@router.get("/api/basin_survey/handover")
def list_orders(status: str | None = None, 原复核人: str | None = None, 接班人: str | None = None) -> dict[str, Any]:
    actor = 原复核人 or 接班人
    return flow.list_orders(status=status, actor=actor)


@router.post("/api/survey-handover/orders")
@router.post("/api/basin_survey/handover/orders")
@router.post("/api/basin_survey/handover")
def create_order(body: FlowBody) -> dict[str, Any]:
    data, message = flow.create_order(body.dump())
    return _result(data, message)


@router.get("/api/survey-handover/orders/{order_id}")
@router.get("/api/basin_survey/handover/orders/{order_id}")
def get_order(order_id: int) -> dict[str, Any]:
    order = flow.get_order(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"代审交接单 {order_id} 不存在")
    receipts = flow.list_receipts()["items"]
    receipt = next((r for r in receipts if r.get("交接单id") == order_id), None)
    return {"order": order, "entry": order, "receipt": receipt}


@router.post("/api/survey-handover/orders/{order_id}/receipts")
@router.post("/api/survey-handover/orders/{order_id}/receipt")
@router.post("/api/basin_survey/handover/orders/{order_id}/receipts")
@router.post("/api/basin_survey/handover/orders/{order_id}/receipt")
def create_receipt(order_id: int, body: FlowBody) -> dict[str, Any]:
    data, message = flow.create_receipt(order_id, body.dump())
    return _result(data, message)


@router.post("/api/survey-handover/orders/{order_id}/cancel")
@router.post("/api/basin_survey/handover/orders/{order_id}/cancel")
def cancel_order(order_id: int, body: FlowBody | None = None) -> dict[str, Any]:
    data, message = flow.cancel_order(order_id, body.dump() if body else {})
    return _result(data, message)


@router.get("/api/survey-handover/receipts")
@router.get("/api/basin_survey/handover/receipts")
def list_receipts() -> dict[str, Any]:
    return flow.list_receipts()


@router.get("/api/survey-handover/receipts/{receipt_id}")
def get_receipt(receipt_id: int) -> dict[str, Any]:
    receipt = flow.get_receipt(receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"代审交接回执 {receipt_id} 不存在")
    return {"receipt": receipt, "entry": receipt}


@router.get("/api/survey-handover/custody")
@router.get("/api/basin_survey/custody")
def custody_overview() -> dict[str, Any]:
    return flow.custody_overview()


# ---------------------------------------------------------------------------
# 领取报告
# ---------------------------------------------------------------------------

@router.post("/api/basin_survey/{report_id}/claim")
def claim_report(report_id: int, body: FlowBody) -> dict[str, Any]:
    data, message = flow.claim_report(report_id, {"data": body.dump()})
    return _result(data, message)


# ---------------------------------------------------------------------------
# 迟到补充报告（重复提交去重 + 权限判定）
# ---------------------------------------------------------------------------

@router.get("/api/basin_survey/supplements")
@router.get("/api/survey-flow/supplements")
def list_supplements(报告号: str | None = None) -> dict[str, Any]:
    return flow.list_supplements(report_no=报告号)


@router.post("/api/basin_survey/supplements")
@router.post("/api/survey-flow/supplements")
def submit_supplement(body: FlowBody) -> dict[str, Any]:
    data, message = flow.submit_supplement(body.dump())
    return _result(data, message)


# ---------------------------------------------------------------------------
# 复核签章
# ---------------------------------------------------------------------------

@router.get("/api/basin_survey/seals")
@router.get("/api/survey-flow/seals")
def list_seals(报告号: str | None = None) -> dict[str, Any]:
    return flow.list_seals(report_no=报告号)


@router.post("/api/basin_survey/seals")
@router.post("/api/survey-flow/seals")
def issue_seal(body: FlowBody) -> dict[str, Any]:
    data, message = flow.issue_seal(body.dump())
    return _result(data, message)


@router.post("/api/basin_survey/seals/{seal_id}/void")
@router.post("/api/survey-flow/seals/{seal_id}/void")
def void_seal(seal_id: int, body: FlowBody | None = None) -> dict[str, Any]:
    data, message = flow.void_seal(seal_id, body.dump() if body else {})
    return _result(data, message)


@router.get("/api/basin_survey/seals/{seal_id}/verify")
def verify_seal_credential(seal_id: int) -> dict[str, Any]:
    """核对签章摘要（签章本身的完整性）。"""
    from app.store import store

    seal = store.find("survey_seal", seal_id)
    if seal is None:
        raise HTTPException(status_code=404, detail=f"复核签章 {seal_id} 不存在")
    from app.services.survey_flow import digest_payload

    expected = digest_payload({
        "签章号": seal.get("签章号"), "报告号": seal.get("报告号"),
        "签章人": seal.get("签章人"), "签章时间": seal.get("签章时间"),
        "复核结论": seal.get("复核结论"),
    })
    return {"seal": seal, "digest_valid": seal.get("签章摘要") == expected}


# ---------------------------------------------------------------------------
# 水资源公报：采用 / 消费签章与凭据核对
# ---------------------------------------------------------------------------

@router.get("/api/water_resource/{gazette_id}/seals")
def list_gazette_seals(gazette_id: int) -> dict[str, Any]:
    return flow.list_credentials(gazette_id)


@router.post("/api/water_resource/{gazette_id}/seals")
@router.post("/api/water_resource/{gazette_id}/adopt-seals")
def adopt_gazette_seals(gazette_id: int, body: FlowBody) -> dict[str, Any]:
    data, message = flow.adopt_seals(gazette_id, body.dump())
    return _result(data, message)


@router.get("/api/water_resource/{gazette_id}/scope-audit")
def gazette_scope_audit(gazette_id: int) -> dict[str, Any]:
    credentials = flow.list_credentials(gazette_id)
    if credentials.get("gazette") is None:
        raise HTTPException(status_code=404, detail=f"水资源公报 {gazette_id} 不存在")
    overview = flow.custody_overview()
    return {
        "gazette": credentials["gazette"],
        "credentials": credentials["credentials"],
        "进入本期报告号": credentials["进入本期报告号"],
        "custody": overview["items"],
    }


@router.get("/api/gazette-adoptions/{credential_id}/verify")
def verify_adoption(credential_id: int) -> dict[str, Any]:
    result = flow.verify_credential(credential_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"采用凭据 {credential_id} 不存在")
    return result
