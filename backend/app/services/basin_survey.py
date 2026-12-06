"""流域调查领域服务：基础状态流转来自业务配置；代审交接相关动作分派到
``app.services.survey_flow``，保证部分范围移交、回执、补件和签章规则集中在领域层。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.survey_flow import body_from_context, flow


class BasinSurveyService(BaseModuleService):
    MODULE = "basin_survey"
    ENTITY = "调查报告"
    OPERATION_TERM = "开始调查"
    ACTION_HOLD = None
    LIST_FIELDS = ["调查流域", "调查内容", "地貌特征", "植被覆盖", "水土流失", "调查人", "调查日期", "备注说明"]
    REQUIRED_FIELDS = ["调查流域", "调查内容", "地貌特征"]
    STATUS_ORDER = ["待调查", "调查中", "已报告", "需补充"]
    ACTION_RULES = {"开始调查": "调查中", "提交报告": "已报告", "复核通过": "需补充", "退回补充": "待调查"}
    NEGATIVE_ACTIONS = []

    # 代审交接场景新增的行内动作（丰富参数走专用端点，这里兼容统一动作入口）
    FLOW_ACTIONS = {
        "领取报告": "claim",
        "领取": "claim",
        "代审交接": "order",
        "交接": "order",
        "提交补件": "supplement",
        "补充报告": "supplement",
        "复核签章": "seal",
        "出具签章": "seal",
        "代审复核": "seal",
        "核验代审范围": "audit",
    }

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        kind = self.FLOW_ACTIONS.get(action)
        if kind == "claim":
            return flow.claim_report(entry_id, context)
        if kind == "order":
            body = self._body(context)
            body.setdefault("报告id", entry_id)
            data, message = flow.create_order(body)
            return (data.get("order") if data else None), message
        if kind == "supplement":
            body = self._body(context)
            body.setdefault("报告id", entry_id)
            return flow.submit_supplement(body)
        if kind == "seal":
            body = self._body(context)
            body.setdefault("报告id", entry_id)
            return flow.issue_seal(body)
        if kind == "audit":
            overview = flow.custody_overview()
            report = flow.find_report(entry_id)
            target = next((item for item in overview["items"]
                          if item["报告id"] == entry_id), None)
            return (target or {"报告id": entry_id}), (
                f"报告 {report.get('报告号') if report else entry_id} 的当前审理范围已核验"
            )
        return super().run_action(entry_id, action, context)

    @staticmethod
    def _body(context: dict[str, Any] | None) -> dict[str, Any]:
        context = context or {}
        body = dict(context.get("data") or {})
        if context.get("actor") and "actor" not in body:
            body["actor"] = context["actor"]
        if context.get("remark") and "备注说明" not in body:
            body["备注说明"] = context["remark"]
        return body


class SurveyHandoverModuleService(BaseModuleService):
    """代审交接单作为独立业务模块进入通用工作台（清单/登记/简单状态动作）。

    带报告范围选择、回执联动的完整流程走 ``/api/survey-handover/orders`` 专用端点，
    与本类共用 ``survey_handover`` 集合。
    """

    MODULE = "survey_handover"
    ENTITY = "代审交接单"
    OPERATION_TERM = "开立交接单"
    ACTION_HOLD = None
    LIST_FIELDS = ["交接单号", "原复核人", "接班人", "状态", "回执编号", "交接说明", "创建时间"]
    REQUIRED_FIELDS = ["交接单号", "原复核人", "接班人"]
    STATUS_ORDER = ["已开立", "已回执", "已撤销"]
    ACTION_RULES = {"签收回执": "已回执", "撤销交接": "已撤销"}
    NEGATIVE_ACTIONS = ["撤销交接"]

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        # 富流程自带多集合事务，不能再套基类的单集合写事务
        if action == "撤销交接":
            data, message = flow.cancel_order(entry_id, body_from_context(context))
            return (data.get("order") if data else None), message
        if action == "签收回执":
            data, message = flow.create_receipt(entry_id, body_from_context(context))
            return (data.get("receipt") if data else None), message
        return super().run_action(entry_id, action, context)


class HandoverReceiptModuleService(BaseModuleService):
    """代审交接回执作为独立业务模块进入通用工作台。"""

    MODULE = "handover_receipt"
    ENTITY = "代审交接回执"
    OPERATION_TERM = "签收回执"
    ACTION_HOLD = None
    LIST_FIELDS = ["回执编号", "交接单号", "原复核人", "接班人", "范围核验", "签收时间", "状态"]
    REQUIRED_FIELDS = ["回执编号", "交接单号", "接班人"]
    STATUS_ORDER = ["已签收", "已核验"]
    ACTION_RULES = {"核验回执": "已核验"}
    NEGATIVE_ACTIONS = []
