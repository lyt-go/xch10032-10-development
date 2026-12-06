"""水资源公报领域服务：字段、状态和动作来自业务配置；
``完成编制`` / ``确认采用`` 时消费流域调查复核签章，核验代审实际范围并固化采用凭据。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.survey_flow import body_from_context, flow


class WaterResourceService(BaseModuleService):
    MODULE = "water_resource"
    ENTITY = "公报档案"
    OPERATION_TERM = "开始编制"
    ACTION_HOLD = None
    LIST_FIELDS = ["公报年份", "公报范围", "水资源量", "用水量", "水质状况", "编制人", "编制日期", "备注说明"]
    REQUIRED_FIELDS = ["公报年份", "公报范围", "水资源量"]
    STATUS_ORDER = ["编制中", "已编制", "已审核", "已发布", "已存档"]
    ACTION_RULES = {"开始编制": "已编制", "完成编制": "已审核", "审核发布": "已发布", "存档备案": "已存档"}
    NEGATIVE_ACTIONS = []

    ADOPT_ACTIONS = {"确认采用", "确认采用签章", "采用复核签章", "消费签章"}

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        context = context or {}
        body = body_from_context(context)

        if action in self.ADOPT_ACTIONS:
            data, message = flow.adopt_seals(entry_id, body, actor=context.get("actor"))
            return (data.get("gazette") if data else None), message

        if action == "完成编制":
            # 带签章选择时，完成编制即消费签章；不带选择时保持原有纯状态流转，
            # 但若该公报流域已有待消费的现行复核签章，则顺带按范围自动消费。
            has_selection = bool(
                body.get("selections") or body.get("采用清单") or body.get("签章ids")
                or body.get("签章id") or body.get("签章号") or body.get("报告号")
                or body.get("auto") or body.get("自动采用")
            )
            if has_selection:
                data, message = flow.adopt_seals(entry_id, body, actor=context.get("actor"))
                return (data.get("gazette") if data else None), message

            entry, message = super().run_action(entry_id, action, context)
            try:
                data, adopt_message = flow.adopt_seals(entry_id, {"auto": True}, actor=context.get("actor"))
                if data and data.get("new_credentials"):
                    return data.get("gazette") or entry, f"{message}；{adopt_message}"
            except Exception:
                # 自动消费是增强行为：没有适用签章或核验未过不应阻断原有编制流转
                pass
            return entry, message

        return super().run_action(entry_id, action, context)
