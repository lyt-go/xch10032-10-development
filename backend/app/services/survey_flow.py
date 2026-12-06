"""代审交接领域服务：部分调查范围移交、实际领到回执、迟到补件去重、
复核签章唯一性，以及水资源公报完成编制时对代审范围的核验与签章消费。

所有跨集合写入都在 ``store.edit_many`` 的单个 sqlite 事务内完成，
公报采用凭据保存签章/报告快照与摘要，刷新或重开旧公报仍可核对原签章。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from app.store import store

SURVEY = "basin_survey"
GAZETTE = "water_resource"
ORDERS = "survey_handover"
RECEIPTS = "handover_receipt"
SUPPLEMENTS = "survey_supplement"
SEALS = "survey_seal"
ADOPTIONS = "gazette_adoption"

ACTIVE_ORDER_STATUS = ("已开立", "已回执")


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------

def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def day_text() -> str:
    return datetime.now().strftime("%Y%m%d")


def digest_payload(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "SHA256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def body_from_context(context: dict[str, Any] | None) -> dict[str, Any]:
    """把通用动作 payload（含 actor/data）归一为业务字段字典。"""
    context = context or {}
    body: dict[str, Any] = dict(context.get("data") or {})
    for key in ("actor", "remark"):
        value = context.get(key)
        if value is not None and key not in body:
            body[key] = value
    return body


def first_present(body: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = body.get(key)
        if value is not None and str(value).strip() != "":
            return value
    return default


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        # 允许 "A,B" 或 "A、B" 形式
        return [part.strip() for part in value.replace("、", ",").split(",") if part.strip()]
    return [value]


def scope_ref(item: Any) -> tuple[int | None, str]:
    """把范围项（id / 报告号 / {id|报告号}）归一为 (报告id, 报告号)。"""
    if isinstance(item, dict):
        rid = item.get("id") or item.get("报告id") or item.get("报告ID")
        no = item.get("报告号") or item.get("报告编号") or item.get("report_no") or ""
        return (int(rid) if str(rid or "").isdigit() else None), str(no or "")
    if isinstance(item, int) or str(item).isdigit():
        return int(item), ""
    return None, str(item).strip()


def status_of(row: dict[str, Any]) -> str:
    """流程行同时维护框架约定的英文 ``status`` 与中文 ``状态`` 镜像。"""
    return str(row.get("status") or row.get("状态") or "")


class SurveyFlowService:
    """代审交接 + 复核签章 + 公报消费的全部业务规则。"""

    # ---- 报告定位与 custody 解析 -----------------------------------------

    def find_report(self, ref: Any) -> dict[str, Any] | None:
        if ref is None or ref == "":
            return None
        rows = store.rows(SURVEY)
        rid, no = scope_ref(ref)
        if rid is not None:
            found = next((r for r in rows if int(r.get("id", -1)) == rid), None)
            if found:
                return found
        if no:
            found = next((r for r in rows if str(r.get("报告号", "")) == no), None)
            if found:
                return found
            found = next((r for r in rows if no in str(r.get("报告号", ""))), None)
            if found:
                return found
            # 关键词兜底：东江/西江 等河流名只在内容/流域字段中匹配
            for field in ("调查内容", "调查流域"):
                found = next((r for r in rows if no in str(r.get(field, ""))), None)
                if found:
                    return found
        return None

    def _scope_contains(self, scope_items: list[Any], report: dict[str, Any]) -> bool:
        rid = int(report["id"])
        no = str(report.get("报告号", ""))
        for item in scope_items or []:
            item_id, item_no = scope_ref(item)
            if item_id is not None and item_id == rid:
                return True
            if item_no and (item_no == no or item_no == str(report.get("报告号", ""))):
                return True
        return False

    def signed_receipt_for_report(
        self, report: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """返回覆盖该报告的已签收回执及其交接单（实际领到范围为权威依据）。"""
        for receipt in store.rows(RECEIPTS):
            if status_of(receipt) != "已签收":
                continue
            if self._scope_contains(receipt.get("实际领到", []), report):
                order = store.find(ORDERS, receipt.get("交接单id"))
                return receipt, order
        return None, None

    def pending_order_for_report(
        self, report: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """尚无回执时，已开立交接单的意向移交范围可作为临时依据。"""
        for order in store.rows(ORDERS):
            if status_of(order) not in ACTIVE_ORDER_STATUS:
                continue
            if self._scope_contains(order.get("移交范围", []), report):
                receipt = store.find(RECEIPTS, order.get("回执id")) if order.get("回执id") else None
                return order, receipt
        return None, None

    def current_handler(self, report: dict[str, Any]) -> dict[str, Any]:
        """解析报告当前有效经办人：已签收回执的实际代审范围优先。"""
        receipt, order = self.signed_receipt_for_report(report)
        if receipt is not None:
            return {
                "经办人": receipt.get("接班人", ""),
                "审理归属": "代审",
                "范围依据": "代审交接回执（实际领到）",
                "交接单id": order.get("id") if order else receipt.get("交接单id"),
                "交接单号": order.get("交接单号") if order else receipt.get("交接单号"),
                "回执id": receipt.get("id"),
                "回执号": receipt.get("回执编号"),
                "实际代审范围": list(receipt.get("实际领到报告号") or []),
                "已回执": True,
            }
        order, _ = self.pending_order_for_report(report)
        if order is not None:
            return {
                "经办人": order.get("接班人", ""),
                "审理归属": "代审(待回执)",
                "范围依据": "代审交接单（尚未签收回执）",
                "交接单id": order.get("id"),
                "交接单号": order.get("交接单号"),
                "回执id": order.get("回执id"),
                "回执号": order.get("回执编号", ""),
                "实际代审范围": list(order.get("移交报告号") or []),
                "已回执": False,
            }
        owner = (
            report.get("当前经办人")
            or report.get("复核人")
            or report.get("经办人")
            or report.get("领取人")
            or report.get("调查人")
            or ""
        )
        return {
            "经办人": str(owner),
            "审理归属": report.get("审理归属") or "原经办人",
            "范围依据": "报告领取记录",
            "交接单id": None,
            "交接单号": "",
            "回执id": None,
            "回执号": "",
            "实际代审范围": [],
            "已回执": False,
        }

    def report_snapshot(self, report: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": report["id"],
            "报告id": report["id"],
            "报告号": report.get("报告号", ""),
            "调查流域": report.get("调查流域", ""),
            "调查内容": report.get("调查内容", ""),
            "报告名称": report.get("调查内容", ""),
            "调查人": report.get("调查人", ""),
            "状态": report.get("status", ""),
        }

    # ---- 领取报告 ---------------------------------------------------------

    def claim_report(self, entry_id: int, context: dict[str, Any] | None = None):
        body = body_from_context(context)
        actor = str(first_present(body, "actor", "复核人", "经办人", "领取人", "提交人", default="") or "").strip()
        if not actor:
            return None, "领取报告缺少复核人/经办人姓名"
        with store.edit(SURVEY) as rows:
            report = next((r for r in rows if int(r["id"]) == int(entry_id)), None)
            if report is None:
                return None, f"调查报告 {entry_id} 不存在或已归档"
            report["复核人"] = actor
            report["经办人"] = actor
            report["领取人"] = actor
            report["当前经办人"] = actor
            report.setdefault("报告号", f"DC-{int(report['id']):03d}")
            report.setdefault("领取时间", now_text())
            report["审理归属"] = "原经办人"
            report["审理状态"] = report.get("审理状态") or "待复核"
            report.setdefault("旧复核单号", f"FH-{report.get('报告号', entry_id)}")
            return {"entry": report, "report": report}, f"报告 {report.get('报告号') or entry_id} 已由「{actor}」领取"

    # ---- 代审交接单 -------------------------------------------------------

    def list_orders(self, *, status: str | None = None, actor: str | None = None) -> dict[str, Any]:
        rows = list(store.rows(ORDERS))
        if status:
            rows = [r for r in rows if status_of(r) == status]
        if actor:
            rows = [r for r in rows if actor in (r.get("原复核人"), r.get("接班人"))]
        rows.sort(key=lambda r: int(r.get("id", 0)))
        return {"items": rows, "total": len(rows)}

    def get_order(self, order_id: int) -> dict[str, Any] | None:
        return store.find(ORDERS, order_id)

    def create_order(self, body: dict[str, Any]):
        original = str(first_present(body, "原复核人", "移交人", "原经办人", "actor", "from", default="") or "").strip()
        successor = str(first_present(body, "接班人", "接收人", "代审人", "to", default="") or "").strip()
        if not original:
            return None, "代审交接单缺少原复核人（移交人）"
        if not successor:
            return None, "代审交接单缺少接班人（接收人）"
        if original == successor:
            return None, "原复核人与接班人不能为同一人"

        refs = as_list(first_present(
            body, "报告id", "报告ids", "报告ID", "移交报告id", "移交报告Ids",
            "报告号", "移交报告号", "移交范围", "移交清单", "reports", default=[]))
        if not refs:
            return None, "请选择至少一份需要移交的调查报告（仅移交一部分范围）"

        note = str(first_present(body, "交接说明", "说明", "remark", "备注说明", default="") or "")
        given_no = str(first_present(body, "交接单号", "单号", "order_no", default="") or "").strip()
        biz_date = str(first_present(body, "业务日期", "交接日期", default=day_text()) or day_text())

        with store.edit_many(SURVEY, ORDERS) as maps:
            surveys = maps[SURVEY]
            orders = maps[ORDERS]
            chosen: list[dict[str, Any]] = []
            seen: set[int] = set()
            for ref in refs:
                report = self.find_report(ref)
                if report is None:
                    return None, f"移交范围中的报告不存在：{ref}"
                if int(report["id"]) in seen:
                    continue
                seen.add(int(report["id"]))
                owner = str(
                    report.get("当前经办人") or report.get("复核人")
                    or report.get("经办人") or report.get("领取人") or ""
                ).strip()
                if owner and owner != original:
                    return None, (
                        f"报告 {report.get('报告号') or report['id']} 当前由「{owner}」领取，"
                        f"不属于原复核人「{original}」的可移交范围"
                    )
                chosen.append(report)

            # 同一报告不能存在另一份未撤销的有效交接单
            for report in chosen:
                for order in orders:
                    if status_of(order) == "已撤销":
                        continue
                    if self._scope_contains(order.get("移交范围", []), report):
                        return None, (
                            f"报告 {report.get('报告号') or report['id']} 已在交接单 "
                            f"{order.get('交接单号')} 中移交，不能重复开立交接单"
                        )

            # 留存范围：原复核人名下未被本次移交的报告（部分移交的关键留痕）
            retained: list[dict[str, Any]] = []
            for report in surveys:
                owner = str(
                    report.get("当前经办人") or report.get("复核人")
                    or report.get("经办人") or report.get("领取人") or ""
                ).strip()
                if owner == original and int(report["id"]) not in seen:
                    retained.append(report)

            order_id = max((int(o.get("id", 0)) for o in orders), default=0) + 1
            order_no = given_no or f"HJ-{biz_date.replace('-', '')}-{order_id:03d}"
            if any(o.get("交接单号") == order_no for o in orders):
                order_no = f"{order_no}-{order_id}"

            transfer_snapshots = [self.report_snapshot(r) for r in chosen]
            retain_snapshots = [self.report_snapshot(r) for r in retained]
            order = {
                "id": order_id,
                "status": "已开立",
                "状态": "已开立",
                "pending": True,
                "abnormal": False,
                "交接单号": order_no,
                "原复核人": original,
                "接班人": successor,
                "移交范围": transfer_snapshots,
                "移交报告id": [int(r["id"]) for r in chosen],
                "移交报告号": [str(r.get("报告号", "")) for r in chosen if r.get("报告号")],
                "留存范围": retain_snapshots,
                "留存报告id": [int(r["id"]) for r in retained],
                "留存报告号": [str(r.get("报告号", "")) for r in retained if r.get("报告号")],
                "交接说明": note,
                "业务日期": biz_date,
                "创建时间": now_text(),
                "交接时间": "",
                "回执id": None,
                "回执编号": "",
                "回执状态": "未回执",
                "操作日志": [
                    {"时间": now_text(), "动作": "开立代审交接单", "操作人": original,
                     "明细": f"仅移交 {len(chosen)} 份：{('、'.join(str(r.get('报告号') or r['id']) for r in chosen))}；"
                             f"留存 {len(retained)} 份由原人办理"}
                ],
                "备注说明": note,
            }
            orders.append(order)
            return {"order": order, "entry": order, "留存范围": retain_snapshots}, (
                f"代审交接单 {order_no} 已开立：{original} 仅向 {successor} 移交 "
                f"{len(chosen)} 份报告（{ '、'.join(order['移交报告号']) }），"
                f"其余 {len(retained)} 份仍由 {original} 办理；待接班人签收回执"
            )

    def cancel_order(self, order_id: int, body: dict[str, Any] | None = None):
        body = body or {}
        actor = str(first_present(body, "actor", "操作人", "原复核人", default="") or "").strip()
        with store.edit(ORDERS) as orders:
            order = next((o for o in orders if int(o["id"]) == int(order_id)), None)
            if order is None:
                return None, f"代审交接单 {order_id} 不存在"
            if status_of(order) == "已回执":
                return None, "交接单已有签收回执，不能撤销（请走退回流程）"
            order["status"] = "已撤销"
            order["状态"] = "已撤销"
            order["pending"] = False
            order.setdefault("操作日志", []).append(
                {"时间": now_text(), "动作": "撤销交接单", "操作人": actor or order.get("原复核人", ""),
                 "明细": str(body.get("reason") or body.get("说明") or "")})
            return {"order": order, "entry": order}, f"代审交接单 {order.get('交接单号')} 已撤销"

    # ---- 代审交接回执 -----------------------------------------------------

    def list_receipts(self) -> dict[str, Any]:
        rows = sorted(store.rows(RECEIPTS), key=lambda r: int(r.get("id", 0)))
        return {"items": rows, "total": len(rows)}

    def get_receipt(self, receipt_id: int) -> dict[str, Any] | None:
        return store.find(RECEIPTS, receipt_id)

    def create_receipt(self, order_id: int, body: dict[str, Any]):
        with store.edit_many(ORDERS, RECEIPTS, SURVEY) as maps:
            orders = maps[ORDERS]
            receipts = maps[RECEIPTS]
            surveys = maps[SURVEY]
            order = next((o for o in orders if int(o["id"]) == int(order_id)), None)
            if order is None:
                return None, f"代审交接单 {order_id} 不存在"
            if status_of(order) == "已撤销":
                return None, f"交接单 {order.get('交接单号')} 已撤销，不能签收"
            if order.get("回执id"):
                return None, f"交接单 {order.get('交接单号')} 已存在回执 {order.get('回执编号')}"

            successor = str(first_present(body, "接班人", "接收人", "代审人", default=order.get("接班人")) or "").strip()
            if successor != order.get("接班人"):
                return None, (
                    f"回执签收人「{successor}」与交接单指定接班人「{order.get('接班人')}」不一致"
                )

            intended_refs = order.get("移交范围") or order.get("移交报告号") or []
            actual_refs = first_present(
                body, "实际领到", "实际领到范围", "实际领到报告号", "实际领到报告id",
                "签收范围", "实际接收", default=None)
            if actual_refs is None or (isinstance(actual_refs, list) and not actual_refs):
                actual_refs = intended_refs  # 默认按交接单范围实际全领
            actual_refs = as_list(actual_refs)

            intended_ids = {int(x["id"]) for x in order.get("移交范围", []) if isinstance(x, dict) and x.get("id")}
            actual_reports: list[dict[str, Any]] = []
            actual_ids: set[int] = set()
            for ref in actual_refs:
                report = self.find_report(ref)
                if report is None:
                    return None, f"回执实际领到的报告不存在：{ref}"
                if int(report["id"]) not in intended_ids:
                    return None, (
                        f"回执确认领到的 {report.get('报告号') or report['id']} 不在交接单 "
                        f"{order.get('交接单号')} 的移交范围内"
                    )
                if int(report["id"]) not in actual_ids:
                    actual_ids.add(int(report["id"]))
                    actual_reports.append(report)

            if not actual_reports:
                return None, "回执未确认任何实际领到的报告；请先通过代审交接流程开立含移交范围的交接单"

            intended_set = {int(x) for x in order.get("移交报告id", [])} or intended_ids
            missing_ids = intended_set - actual_ids
            verify = "一致" if not missing_ids and actual_ids == intended_set else "差异"
            missing_reports = [self.report_snapshot(r) for r in surveys if int(r["id"]) in missing_ids]

            receipt_id = max((int(r.get("id", 0)) for r in receipts), default=0) + 1
            receipt_no = str(first_present(body, "回执编号", "回执号", "receipt_no",
                                          default=f"HZ-{day_text()}-{receipt_id:03d}") or "").strip()
            sign_note = str(first_present(body, "签收说明", "说明", "remark", default="") or "")
            sign_time = str(first_present(body, "签收时间", default=now_text()) or now_text())

            receipt = {
                "id": receipt_id,
                "status": "已签收",
                "状态": "已签收",
                "pending": False,
                "abnormal": verify != "一致",
                "回执编号": receipt_no,
                "交接单id": int(order["id"]),
                "交接单号": order.get("交接单号"),
                "原复核人": order.get("原复核人"),
                "接班人": successor,
                "移交范围": order.get("移交范围", []),
                "实际领到": [self.report_snapshot(r) for r in actual_reports],
                "实际领到报告id": [int(r["id"]) for r in actual_reports],
                "实际领到报告号": [str(r.get("报告号", "")) for r in actual_reports if r.get("报告号")],
                "范围核验": verify,
                "未领到范围": missing_reports,
                "未领到报告号": [r["报告号"] for r in missing_reports],
                "签收时间": sign_time,
                "签收说明": sign_note,
                "操作日志": [
                    {"时间": sign_time, "动作": "签收回执", "操作人": successor,
                     "明细": f"实际领到 {len(actual_reports)} 份；范围核验{verify}"
                             + (f"；未领到：{'、'.join(r['报告号'] for r in missing_reports)}" if missing_reports else "")}
                ],
                "备注说明": sign_note,
            }
            receipts.append(receipt)

            # 以实际领到范围更新报告当前经办人：领到的转接班人代审，未领到的仍归原人
            for report in surveys:
                rid = int(report["id"])
                if rid in actual_ids:
                    report["当前经办人"] = successor
                    report["审理归属"] = "代审"
                    report["代审交接单号"] = order.get("交接单号")
                    report["代审回执号"] = receipt_no
                    report["代审范围确认时间"] = sign_time
                elif rid in missing_ids:
                    report["当前经办人"] = order.get("原复核人")
                    report["审理归属"] = "原经办人(未实际移交)"
                    report.pop("代审交接单号", None)
                    report.pop("代审回执号", None)

            order["status"] = "已回执"
            order["状态"] = "已回执"
            order["pending"] = False
            order["回执id"] = receipt_id
            order["回执编号"] = receipt_no
            order["回执状态"] = "已签收"
            order["交接时间"] = sign_time
            order.setdefault("操作日志", []).append(
                {"时间": sign_time, "动作": "接班人签收回执", "操作人": successor,
                 "明细": f"回执 {receipt_no} 确认实际代审范围 {receipt['实际领到报告号']}，核验{verify}"})

            return {"receipt": receipt, "entry": receipt, "order": order, "范围核验": verify}, (
                f"代审交接回执 {receipt_no} 已签收：{successor} 实际领到 "
                f"{'、'.join(receipt['实际领到报告号']) or '（无）'}，范围核验{verify}；"
                f"东江等已领报告由接班人继续审理，未领报告仍由 {order.get('原复核人')} 办理"
            )

    # ---- 迟到补充报告 -----------------------------------------------------

    def _supplement_key(self, body: dict[str, Any], report: dict[str, Any]) -> str:
        no = first_present(body, "补件编号", "补充报告号", "补件号", "supplement_no", default="")
        if no:
            return f"NO:{str(no).strip()}"
        old_sheet = str(first_present(body, "旧复核单号", "复核单号", "旧单",
                                     default=report.get("旧复核单号", "")) or "")
        content = str(first_present(body, "补件内容", "补充内容", "内容", "内容摘要", "摘要", default="") or "")
        raw = f"{report.get('报告号','')}|{old_sheet}|{content.strip()}"
        return "FP:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def list_supplements(self, report_no: str | None = None) -> dict[str, Any]:
        rows = list(store.rows(SUPPLEMENTS))
        if report_no:
            rows = [r for r in rows if report_no in str(r.get("报告号", "")) or report_no in str(r.get("补件编号", ""))]
        rows.sort(key=lambda r: int(r.get("id", 0)))
        return {"items": rows, "total": len(rows)}

    def submit_supplement(self, body: dict[str, Any]):
        ref = first_present(body, "报告id", "报告号", "报告", "report", default=None)
        report = self.find_report(ref) if ref is not None else None
        if report is None:
            return None, "补充报告必须关联一份存在的调查报告（报告id 或 报告号）"
        submitter = str(first_present(body, "提交人", "经办人", "提交人名", "actor", default="") or "").strip()
        if not submitter:
            return None, "补充报告缺少提交人（经办人名）"

        with store.edit_many(SUPPLEMENTS, SURVEY, ORDERS, RECEIPTS) as maps:
            supplements = maps[SUPPLEMENTS]
            surveys = maps[SURVEY]
            live_report = next(r for r in surveys if int(r["id"]) == int(report["id"]))
            handler = self.current_handler(live_report)
            key = self._supplement_key(body, live_report)
            old_sheet = str(first_present(body, "旧复核单号", "复核单号", "旧单",
                                         default=live_report.get("旧复核单号", "")) or "")
            content = str(first_present(body, "补件内容", "补充内容", "内容", default="") or "")
            summary = str(first_present(body, "内容摘要", "摘要", default="") or "")
            given_no = str(first_present(body, "补件编号", "补充报告号", "补件号", default="") or "").strip()
            arrive = str(first_present(body, "到达时间", "提交时间", default=now_text()) or now_text())

            group = [r for r in supplements if r.get("去重键") == key]
            canonical = next((r for r in group if r.get("有效")), None)
            authorized = submitter == handler["经办人"]

            supp_id = max((int(r.get("id", 0)) for r in supplements), default=0) + 1
            attempt = {
                "id": supp_id,
                "status": "已收到",
                "状态": "已收到",
                "pending": True,
                "abnormal": False,
                "补件编号": given_no or f"BC-{live_report.get('报告号', supp_id)}-{supp_id:03d}",
                "去重键": key,
                "报告id": int(live_report["id"]),
                "报告号": live_report.get("报告号", ""),
                "报告名称": live_report.get("调查内容", ""),
                "旧复核单号": old_sheet,
                "提交人": submitter,
                "提交时间": now_text(),
                "到达时间": arrive,
                "补件内容": content,
                "内容摘要": summary,
                "归属经办人": handler["经办人"],
                "审理归属": handler["审理归属"],
                "代审": handler["审理归属"] == "代审",
                "交接单号": handler["交接单号"],
                "回执号": handler["回执号"],
                "提交人权限": "当前经办人" if authorized else "非当前经办人",
                "有效": False,
                "重复提交": bool(group),
                "canonical_id": canonical["id"] if canonical else (group[0]["id"] if group else None),
                "受理状态": "待判定",
                "备注说明": str(first_present(body, "备注说明", "remark", default="") or ""),
            }

            if canonical is not None:
                attempt["重复提交"] = True
                attempt["受理状态"] = "重复提交-已并入" if authorized else "重复/越权-不予受理"
                attempt["status"] = "已并入" if authorized else "重复"
                attempt["状态"] = attempt["status"]
                supplements.append(attempt)
                if not authorized:
                    msg = (
                        f"提交人「{submitter}」不是 {live_report.get('报告号')} 的当前经办人"
                        f"（当前为「{handler['经办人']}」，依据{handler['范围依据']} "
                        f"{handler['交接单号']}/{handler['回执号']}）；同一补件的重复/越权提交不予受理，"
                        f"仅保留当前经办人名下的有效补件（本次提交已留痕为 #{attempt['id']}）"
                    )
                    return None, msg
                msg = (
                    f"同一补充报告（{attempt['补件编号'] or key}）已受理，重复提交已留痕并并入 "
                    f"{canonical.get('补件编号')}；该补件唯一有效，归属当前经办人「{handler['经办人']}」"
                )
                return {"supplement": attempt, "entry": attempt, "canonical": canonical,
                        "duplicate": True, "accepted": True, "authorized": True,
                        "handler": handler}, msg

            if not group and not authorized:
                # 首个提交来自已移出范围的原经办人：先留痕拦截，等待当前经办人按同一补件提交
                attempt["受理状态"] = "越权提交-不予受理"
                attempt["status"] = "已驳回"
                attempt["状态"] = "已驳回"
                attempt["pending"] = False
                attempt["abnormal"] = True
                supplements.append(attempt)
                msg = (
                    f"「{submitter}」已不再持有 {live_report.get('报告号')} 的审理范围"
                    f"（交接单 {handler['交接单号']}、回执 {handler['回执号']} 确认由「{handler['经办人']}」代审）；"
                    f"迟到补件虽随旧复核单 {old_sheet} 传来，仍须由当前经办人受理，本次提交不予受理并留痕为 #{attempt['id']}"
                )
                return None, msg

            # 首个有效提交（当前经办人）→ 成为唯一有效补件
            attempt["有效"] = True
            attempt["受理状态"] = "已受理"
            attempt["status"] = "已受理"
            attempt["状态"] = "已受理"
            attempt["pending"] = False
            attempt["canonical_id"] = attempt["id"]
            supplements.append(attempt)

            live_report["审理状态"] = "补充审理中"
            live_report["迟到补充报告号"] = attempt["补件编号"]
            materials = live_report.setdefault("补充材料", [])
            if not any(m.get("去重键") == key for m in materials if isinstance(m, dict)):
                materials.append({
                    "补件编号": attempt["补件编号"], "去重键": key, "旧复核单号": old_sheet,
                    "提交人": submitter, "受理人": handler["经办人"], "受理时间": attempt["提交时间"],
                    "有效": True,
                })
            msg = (
                f"东江/流域补充报告 {attempt['补件编号']} 已受理：随旧复核单 {old_sheet} 到达，"
                f"按代审实际范围归入当前经办人「{handler['经办人']}」"
                f"（{handler['审理归属']}，{handler['交接单号']}/{handler['回执号']}），可继续审理并出具签章"
            )
            return {"supplement": attempt, "entry": attempt, "duplicate": False,
                    "accepted": True, "authorized": True, "handler": handler}, msg

    # ---- 复核签章 ---------------------------------------------------------

    def list_seals(self, report_no: str | None = None) -> dict[str, Any]:
        rows = list(store.rows(SEALS))
        if report_no:
            rows = [r for r in rows if report_no in str(r.get("报告号", "")) or report_no in str(r.get("签章号", ""))]
        rows.sort(key=lambda r: int(r.get("id", 0)))
        return {"items": rows, "total": len(rows)}

    def issue_seal(self, body: dict[str, Any]):
        ref = first_present(body, "报告id", "报告号", "报告", default=None)
        report = self.find_report(ref) if ref is not None else None
        if report is None:
            return None, "出具复核签章必须关联一份存在的调查报告"
        actor = str(first_present(body, "复核人", "签章人", "经办人", "actor", default="") or "").strip()
        with store.edit_many(SURVEY, SEALS, ORDERS, RECEIPTS) as maps:
            surveys = maps[SURVEY]
            seals = maps[SEALS]
            live_report = next(r for r in surveys if int(r["id"]) == int(report["id"]))
            handler = self.current_handler(live_report)
            signer = actor or handler["经办人"]
            if not signer:
                return None, "无法确定复核签章人：报告尚无领取/交接经办人，且未指定复核人"
            if actor and actor != handler["经办人"]:
                return None, (
                    f"报告 {live_report.get('报告号')} 当前有效经办人为「{handler['经办人']}」"
                    f"（{handler['范围依据']} {handler['交接单号']}/{handler['回执号']}），"
                    f"「{actor}」无权出具该报告的复核签章"
                )

            current = next((s for s in seals
                            if int(s.get("报告id", -1)) == int(live_report["id"])
                            and status_of(s) == "现行"), None)
            if current is not None:
                return None, (
                    f"报告 {live_report.get('报告号')} 已存在现行复核签章 {current.get('签章号')}"
                    f"（签章人 {current.get('签章人')}）；同一报告只可保留一份现行签章，"
                    f"如需重签请先作废旧签章或待公报消费后另行出具"
                )

            seal_id = max((int(s.get("id", 0)) for s in seals), default=0) + 1
            seal_no = str(first_present(body, "签章号", "复核签章号", "seal_no",
                                       default=f"QZ-{day_text()}-{seal_id:03d}") or "").strip()
            conclusion = str(first_present(body, "复核结论", "结论", default="复核通过") or "复核通过")
            sign_time = str(first_present(body, "签章时间", default=now_text()) or now_text())
            supplement_no = str(first_present(body, "补件编号", "补充报告号", default="") or "")
            old_sheet = str(first_present(body, "旧复核单号", default=live_report.get("旧复核单号", "")) or "")
            proxy = handler["审理归属"] == "代审"

            seal = {
                "id": seal_id,
                "status": "现行",
                "状态": "现行",
                "pending": False,
                "abnormal": False,
                "签章号": seal_no,
                "报告id": int(live_report["id"]),
                "报告号": live_report.get("报告号", ""),
                "调查流域": live_report.get("调查流域", ""),
                "报告名称": live_report.get("调查内容", ""),
                "复核人": signer,
                "签章人": signer,
                "复核结论": conclusion,
                "签章时间": sign_time,
                "旧复核单号": old_sheet,
                "补件编号": supplement_no,
                "代审": proxy,
                "交接单id": handler["交接单id"],
                "交接单号": handler["交接单号"],
                "回执id": handler["回执id"],
                "回执号": handler["回执号"],
                "实际代审范围": list(handler["实际代审范围"]),
                "代审范围依据": handler["范围依据"],
                "消费公报id": None,
                "消费时间": None,
                "采用凭据id": None,
                "签章摘要": digest_payload({
                    "签章号": seal_no, "报告号": live_report.get("报告号", ""),
                    "签章人": signer, "签章时间": sign_time, "复核结论": conclusion,
                }),
                "备注说明": str(first_present(body, "备注说明", "remark", default="") or ""),
            }
            seals.append(seal)
            live_report["审理状态"] = "已签章"
            live_report["现行签章号"] = seal_no
            live_report["最近签章时间"] = sign_time
            return {"seal": seal, "entry": seal}, (
                f"复核签章 {seal_no} 已出具：{live_report.get('报告号')} 由「{signer}」"
                + (f"代审（交接单 {handler['交接单号']} / 回执 {handler['回执号']}，"
                   f"实际代审范围 {'、'.join(handler['实际代审范围'])}）" if proxy else "原经办人办理")
                + f"，结论：{conclusion}"
            )

    def void_seal(self, seal_id: int, body: dict[str, Any] | None = None):
        body = body or {}
        with store.edit(SEALS) as seals:
            seal = next((s for s in seals if int(s["id"]) == int(seal_id)), None)
            if seal is None:
                return None, f"复核签章 {seal_id} 不存在"
            if status_of(seal) != "现行":
                return None, f"签章 {seal.get('签章号')} 当前状态为 {status_of(seal)}，不能作废"
            seal["status"] = "已作废"
            seal["状态"] = "已作废"
            seal["作废时间"] = now_text()
            seal["作废人"] = str(first_present(body, "actor", "作废人", default="") or "")
            seal["作废原因"] = str(body.get("reason") or body.get("原因") or "")
            return {"seal": seal, "entry": seal}, f"签章 {seal.get('签章号')} 已作废"

    # ----  custody 总览：区分移交与仍由原人办理 ---------------------------

    def custody_overview(self) -> dict[str, Any]:
        surveys = store.rows(SURVEY)
        orders = store.rows(ORDERS)
        receipts = store.rows(RECEIPTS)
        seals = store.rows(SEALS)
        items = []
        for report in surveys:
            handler = self.current_handler(report)
            report_seals = [s for s in seals if int(s.get("报告id", -1)) == int(report["id"])]
            current_seal = next((s for s in report_seals if status_of(s) == "现行"), None)
            items.append({
                "报告id": report["id"],
                "报告号": report.get("报告号", ""),
                "调查流域": report.get("调查流域", ""),
                "调查内容": report.get("调查内容", ""),
                "原复核人": report.get("复核人") or report.get("经办人") or report.get("领取人", ""),
                "当前经办人": handler["经办人"],
                "审理归属": handler["审理归属"],
                "范围依据": handler["范围依据"],
                "交接单号": handler["交接单号"],
                "回执号": handler["回执号"],
                "实际代审范围": handler["实际代审范围"],
                "现行签章": {k: current_seal.get(k) for k in ("id", "签章号", "签章人", "签章时间", "代审", "状态")}
                if current_seal else None,
                "全部签章号": [s.get("签章号") for s in report_seals],
            })
        return {
            "items": items,
            "orders": sorted(orders, key=lambda o: int(o.get("id", 0))),
            "receipts": sorted(receipts, key=lambda r: int(r.get("id", 0))),
        }

    # ---- 公报采用 / 消费签章 ---------------------------------------------

    def _normalize_selections(self, body: dict[str, Any]) -> list[dict[str, Any]]:
        raw = first_present(body, "采用清单", "selections", "adoptions", "采用签章", "签章选择", default=None)
        selections: list[dict[str, Any]] = []
        if isinstance(raw, list) and raw:
            for item in raw:
                if isinstance(item, dict):
                    selections.append(dict(item))
                else:
                    selections.append({"报告号": str(item)})
        seal_ids = as_list(first_present(body, "签章ids", "签章id", "seal_ids", default=[]))
        for sid in seal_ids:
            selections.append({"签章id": sid})
        seal_nos = as_list(first_present(body, "签章号", "签章编号", default=[]))
        for sno in seal_nos:
            selections.append({"签章号": sno})
        report_refs = as_list(first_present(body, "报告号", "报告id", "报告", "进入本期报告号", default=[]))
        # 仅当报告号字段是列表或显式传入时才作为选择；单个字符串也接受
        for ref in report_refs:
            if isinstance(ref, dict):
                selections.append(dict(ref))
            else:
                selections.append({"报告号": str(ref)})
        # 去重（按可识别键）
        deduped: list[dict[str, Any]] = []
        keys: set[str] = set()
        for sel in selections:
            key = json.dumps(sel, ensure_ascii=False, sort_keys=True)
            if key not in keys:
                keys.add(key)
                deduped.append(sel)
        return deduped

    def list_credentials(self, gazette_id: int) -> dict[str, Any]:
        credentials = [c for c in store.rows(ADOPTIONS) if int(c.get("公报id", -1)) == int(gazette_id)]
        credentials.sort(key=lambda c: int(c.get("id", 0)))
        gazette = store.find(GAZETTE, gazette_id)
        return {
            "gazette_id": gazette_id,
            "gazette": gazette,
            "credentials": credentials,
            "items": credentials,
            "total": len(credentials),
            "进入本期报告号": (gazette or {}).get("进入本期报告号", []),
        }

    def verify_credential(self, credential_id: int) -> dict[str, Any] | None:
        cred = store.find(ADOPTIONS, credential_id)
        if cred is None:
            return None
        core = {
            "公报id": cred.get("公报id"), "报告号": cred.get("报告号"),
            "签章号": cred.get("签章号"), "签章人": cred.get("签章人"),
            "签章时间": cred.get("签章时间"), "采用时间": cred.get("采用时间"),
        }
        expected = digest_payload(core)
        stored = cred.get("凭据摘要", "")
        valid = stored.startswith("SHA256:") and stored == expected
        return {"credential": cred, "digest_valid": valid, "expected": expected, "stored": stored}

    def adopt_seals(self, gazette_id: int, body: dict[str, Any], actor: str | None = None):
        body = body or {}
        adopter = str(actor or first_present(body, "采用人", "编制人", "actor", default="") or "").strip()
        auto = bool(body.get("auto") or body.get("自动采用"))
        complete = body.get("complete", True)
        if isinstance(complete, str):
            complete = complete.lower() not in ("false", "0", "否")

        with store.edit_many(GAZETTE, SEALS, ADOPTIONS, SURVEY, RECEIPTS, ORDERS) as maps:
            gazettes = maps[GAZETTE]
            seals = maps[SEALS]
            adoptions = maps[ADOPTIONS]
            surveys = maps[SURVEY]
            receipts = maps[RECEIPTS]
            orders = maps[ORDERS]
            gazette = next((g for g in gazettes if int(g["id"]) == int(gazette_id)), None)
            if gazette is None:
                return None, f"水资源公报 {gazette_id} 不存在"
            if not adopter:
                adopter = str(gazette.get("编制人") or "")

            selections = self._normalize_selections(body)
            if not selections and auto:
                # 完成编制时按公报范围自动消费该流域全部现行签章
                basin = str(gazette.get("公报范围", ""))
                selections = [
                    {"签章id": s["id"]} for s in seals
                    if status_of(s) == "现行" and basin and basin in str(s.get("调查流域", ""))
                ]
            if not selections:
                return None, "请指定本次公报确认采用的复核签章（签章id/签章号 或 报告号）"

            existing = [c for c in adoptions if int(c.get("公报id", -1)) == int(gazette_id)]
            existing_by_report = {int(c["报告id"]): c for c in existing if c.get("报告id")}
            result_credentials = list(existing)
            new_credentials: list[dict[str, Any]] = []
            adopted_report_nos = list(gazette.get("进入本期报告号") or [])
            audit_rows: list[dict[str, Any]] = []
            used_seal_ids: set[int] = set()

            for sel in selections:
                sel_seal_id = sel.get("签章id") or sel.get("seal_id")
                sel_seal_no = sel.get("签章号") or sel.get("seal_no")
                sel_report_ref = sel.get("报告id") or sel.get("报告号") or sel.get("report")

                ref_report = self.find_report(sel_report_ref) if sel_report_ref is not None else None
                if sel_report_ref is not None and ref_report is None:
                    return None, f"采用清单中的报告不存在：{sel_report_ref}"

                seal = None
                if sel_seal_id not in (None, ""):
                    seal = next((s for s in seals if int(s["id"]) == int(sel_seal_id)), None)
                    if seal is None:
                        return None, f"采用清单中的签章不存在：{sel_seal_id}"
                elif sel_seal_no:
                    seal = next((s for s in seals if str(s.get("签章号")) == str(sel_seal_no)), None)
                    if seal is None:
                        return None, f"采用清单中的签章不存在：{sel_seal_no}"

                if seal is not None:
                    report = next((r for r in surveys if int(r["id"]) == int(seal.get("报告id", -1))), None)
                    if report is None:
                        return None, f"签章 {seal.get('签章号')} 关联的调查报告已缺失"
                    rid = int(report["id"])
                else:
                    # 仅按报告选择：若本公报已采用过该报告的签章，按幂等确认返回原凭据
                    if ref_report is None:
                        return None, f"采用清单无法解析：{sel}"
                    report = ref_report
                    rid = int(report["id"])
                    prior_report = existing_by_report.get(rid)
                    if prior_report is not None:
                        audit_rows.append({
                            "报告号": report.get("报告号"), "报告id": rid,
                            "签章号": prior_report.get("签章号"), "签章人": prior_report.get("签章人"),
                            "审理归属": "代审" if prior_report.get("代审") else "原经办人",
                            "当前经办人": prior_report.get("签章人"),
                            "交接单号": prior_report.get("交接单号", ""),
                            "回执号": prior_report.get("回执号", ""),
                            "代审核验": prior_report.get("代审核验结果", "已采用凭据"),
                            "本期采用": True, "凭据id": prior_report.get("id"), "幂等": True,
                        })
                        used_seal_ids.add(rid)
                        continue
                    seal = next((s for s in seals
                                 if int(s.get("报告id", -1)) == rid and status_of(s) == "现行"), None)
                    if seal is None:
                        return None, f"报告 {report.get('报告号') or rid} 没有现行复核签章可供公报采用"

                prior = existing_by_report.get(rid)
                if prior is not None and int(prior.get("签章id", -1)) != int(seal["id"]):
                    return None, (
                        f"公报 {gazette_id} 对报告 {report.get('报告号') or rid} 已采用签章 "
                        f"{prior.get('签章号')}；同一调查报告在同一期公报只可采用一份现行复核签章"
                    )
                if prior is not None and int(prior.get("签章id", -1)) == int(seal["id"]):
                    # 显式重复确认本公报已采用的同一签章 → 幂等
                    audit_rows.append({
                        "报告号": report.get("报告号"), "报告id": rid,
                        "签章号": seal.get("签章号"), "签章人": seal.get("签章人"),
                        "审理归属": "代审" if seal.get("代审") else "原经办人",
                        "当前经办人": seal.get("签章人"), "交接单号": seal.get("交接单号", ""),
                        "回执号": seal.get("回执号", ""), "代审核验": "重复确认，沿用原凭据",
                        "本期采用": True, "凭据id": prior.get("id"), "幂等": True,
                    })
                    used_seal_ids.add(rid)
                    continue
                if rid in used_seal_ids:
                    return None, f"报告 {report.get('报告号') or rid} 在本次采用清单中重复出现"

                if status_of(seal) == "已作废":
                    return None, f"签章 {seal.get('签章号')} 已作废，不能被公报采用"
                consumed_by = seal.get("消费公报id")
                if consumed_by and int(consumed_by) != int(gazette_id):
                    return None, (
                        f"签章 {seal.get('签章号')} 已被公报 {consumed_by} 消费，"
                        f"一份现行签章只能进入一期公报"
                    )

                # 代审范围核验：必须有已签收回执且报告确在实际领到范围内、签章人=接班人
                proxy_check = "不涉及代审"
                if seal.get("代审"):
                    receipt = next((r for r in maps[RECEIPTS] if int(r.get("id", -1)) == int(seal.get("回执id") or -1)), None)
                    if receipt is None:
                        receipt, _ = self.signed_receipt_for_report(report)
                    if receipt is None or status_of(receipt) != "已签收":
                        return None, f"东江等代审报告 {report.get('报告号')} 的代审缺少已签收回执，无法核验实际代审范围"
                    if not self._scope_contains(receipt.get("实际领到", []), report):
                        return None, (
                            f"代审核验不通过：报告 {report.get('报告号')} 不在回执 {receipt.get('回执编号')} "
                            f"的实际领到范围 {receipt.get('实际领到报告号')} 内"
                        )
                    if str(seal.get("签章人")) != str(receipt.get("接班人")):
                        return None, (
                            f"代审核验不通过：签章人 {seal.get('签章人')} 与回执接班人 "
                            f"{receipt.get('接班人')} 不一致"
                        )
                    proxy_check = (
                        f"通过：交接单 {seal.get('交接单号')} / 回执 {receipt.get('回执编号')} "
                        f"确认实际代审范围 {'、'.join(receipt.get('实际领到报告号') or [])}，"
                        f"签章人 {receipt.get('接班人')}"
                    )
                else:
                    handler = self.current_handler(report)
                    if handler["审理归属"] == "代审" and str(seal.get("签章人")) != handler["经办人"]:
                        return None, (
                            f"签章 {seal.get('签章号')} 的签章人 {seal.get('签章人')} 与当前代审经办人 "
                            f"{handler['经办人']} 不一致"
                        )

                if prior is not None:
                    # 同一签章重复确认 → 幂等返回原凭据
                    audit_rows.append({
                        "报告号": report.get("报告号"), "报告id": rid,
                        "签章号": seal.get("签章号"), "签章人": seal.get("签章人"),
                        "审理归属": "代审" if seal.get("代审") else "原经办人",
                        "当前经办人": seal.get("签章人"), "交接单号": seal.get("交接单号", ""),
                        "回执号": seal.get("回执号", ""), "代审核验": proxy_check,
                        "本期采用": True, "凭据id": prior.get("id"), "幂等": True,
                    })
                    used_seal_ids.add(rid)
                    continue

                cred_id = max((int(c.get("id", 0)) for c in adoptions), default=0) + 1
                adopt_time = now_text()
                credential = {
                    "id": cred_id,
                    "status": "已采用",
                    "状态": "已采用",
                    "pending": False,
                    "abnormal": False,
                    "采用编号": f"CY-{gazette.get('公报年份', day_text())}-{cred_id:03d}",
                    "公报id": int(gazette["id"]),
                    "公报年份": gazette.get("公报年份", ""),
                    "公报范围": gazette.get("公报范围", ""),
                    "公报编制人": gazette.get("编制人", ""),
                    "报告id": rid,
                    "报告号": report.get("报告号", ""),
                    "调查流域": report.get("调查流域", ""),
                    "报告名称": report.get("调查内容", ""),
                    "签章id": int(seal["id"]),
                    "签章号": seal.get("签章号", ""),
                    "签章人": seal.get("签章人", ""),
                    "复核结论": seal.get("复核结论", "复核通过"),
                    "签章时间": seal.get("签章时间", ""),
                    "代审": bool(seal.get("代审")),
                    "交接单号": seal.get("交接单号", ""),
                    "回执号": seal.get("回执号", ""),
                    "实际代审范围": list(seal.get("实际代审范围") or []),
                    "代审核验结果": proxy_check,
                    "采用时间": adopt_time,
                    "采用人": adopter or gazette.get("编制人", ""),
                    "签章快照": {
                        "签章号": seal.get("签章号"), "报告号": seal.get("报告号"),
                        "签章人": seal.get("签章人"), "复核结论": seal.get("复核结论"),
                        "签章时间": seal.get("签章时间"), "代审": bool(seal.get("代审")),
                        "交接单号": seal.get("交接单号"), "回执号": seal.get("回执号"),
                        "实际代审范围": list(seal.get("实际代审范围") or []),
                    },
                    "报告快照": {
                        "报告号": report.get("报告号"), "调查内容": report.get("调查内容"),
                        "调查流域": report.get("调查流域"), "调查人": report.get("调查人"),
                    },
                    "凭据摘要": "",
                    "备注说明": str(body.get("备注说明", "") or ""),
                }
                credential["凭据摘要"] = digest_payload({
                    "公报id": credential["公报id"], "报告号": credential["报告号"],
                    "签章号": credential["签章号"], "签章人": credential["签章人"],
                    "签章时间": credential["签章时间"], "采用时间": adopt_time,
                })
                adoptions.append(credential)
                new_credentials.append(credential)
                result_credentials.append(credential)
                existing_by_report[rid] = credential
                used_seal_ids.add(rid)

                seal["status"] = "已消费"
                seal["状态"] = "已消费"
                seal["消费公报id"] = int(gazette["id"])
                seal["消费公报编号"] = f"{gazette.get('公报年份','')}{gazette.get('公报范围','')}公报"
                seal["消费时间"] = adopt_time
                seal["采用凭据id"] = cred_id

                if report.get("报告号") and report["报告号"] not in adopted_report_nos:
                    adopted_report_nos.append(str(report["报告号"]))
                audit_rows.append({
                    "报告号": report.get("报告号"), "报告id": rid,
                    "签章号": seal.get("签章号"), "签章人": seal.get("签章人"),
                    "审理归属": "代审" if seal.get("代审") else "原经办人",
                    "当前经办人": seal.get("签章人"), "交接单号": seal.get("交接单号", ""),
                    "回执号": seal.get("回执号", ""), "代审核验": proxy_check,
                    "本期采用": True, "凭据id": cred_id, "幂等": False,
                })

            # 公报行固化凭据与进入本期报告号（快照不可变，重开仍可出示原签章）
            embedded = gazette.setdefault("签章凭据", [])
            embedded.extend([{k: c[k] for k in (
                "id", "采用编号", "公报id", "公报年份", "公报范围", "报告id", "报告号",
                "调查流域", "报告名称", "签章id", "签章号", "签章人", "复核结论", "签章时间",
                "代审", "交接单号", "回执号", "实际代审范围", "代审核验结果", "采用时间",
                "采用人", "签章快照", "报告快照", "凭据摘要")} for c in new_credentials])
            gazette["进入本期报告号"] = adopted_report_nos
            if complete and gazette.get("status") in ("编制中", "已编制"):
                gazette["status"] = "已审核"
                gazette["pending"] = True
                gazette["abnormal"] = False
                gazette["编制日期"] = gazette.get("编制日期") or day_text()

            # 范围核对：把相关交接单中“已移交（回执实际领到）”与“仍由原人留存”的报告全部列出，
            # 让公报编制人能区分东江（代审）与西江（仍由原经办人办理）。
            related_order_nos = {
                c.get("交接单号") for c in result_credentials
                if int(c.get("公报id", -1)) == int(gazette_id) and c.get("代审") and c.get("交接单号")
            }
            for audit in audit_rows:
                if audit.get("交接单号"):
                    related_order_nos.add(audit["交接单号"])
            scope_audit = list(audit_rows)
            for order_no in sorted(related_order_nos):
                order = next((o for o in orders if o.get("交接单号") == order_no), None)
                if order is None:
                    continue
                receipt = next((r for r in receipts if int(r.get("id", -1)) == int(order.get("回执id") or -1)), None)
                actual_scope = (receipt or {}).get("实际领到") or order.get("移交范围", [])
                for snap in actual_scope:
                    rid = snap.get("id")
                    if any(a.get("报告id") == rid for a in scope_audit):
                        continue
                    rpt = next((r for r in surveys if int(r["id"]) == int(rid)), None)
                    current_seal = next((s for s in seals
                                         if int(s.get("报告id", -1)) == int(rid) and status_of(s) == "现行"), None)
                    scope_audit.append({
                        "报告号": snap.get("报告号"), "报告id": rid,
                        "签章号": current_seal.get("签章号") if current_seal else None,
                        "签章人": (current_seal or {}).get("签章人") or order.get("接班人"),
                        "审理归属": "代审",
                        "当前经办人": (rpt or {}).get("当前经办人") or order.get("接班人"),
                        "交接单号": order.get("交接单号"),
                        "回执号": (receipt or {}).get("回执编号") or order.get("回执编号", ""),
                        "代审核验": "回执实际领到范围", "本期采用": False,
                    })
                for snap in order.get("留存范围", []):
                    rid = snap.get("id")
                    if any(a.get("报告id") == rid for a in scope_audit):
                        continue
                    rpt = next((r for r in surveys if int(r["id"]) == int(rid)), None)
                    current_seal = next((s for s in seals
                                         if int(s.get("报告id", -1)) == int(rid) and status_of(s) == "现行"), None)
                    scope_audit.append({
                        "报告号": snap.get("报告号"), "报告id": rid,
                        "签章号": current_seal.get("签章号") if current_seal else None,
                        "签章人": current_seal.get("签章人") if current_seal else order.get("原复核人"),
                        "审理归属": "原经办人",
                        "当前经办人": (rpt or {}).get("当前经办人") or order.get("原复核人"),
                        "交接单号": order.get("交接单号"), "回执号": "",
                        "代审核验": "未移交，仍由原经办人办理", "本期采用": False,
                    })

            message = (
                f"公报 {gazette_id}《{gazette.get('公报年份','')}{gazette.get('公报范围','')}》"
                f"确认采用 {len(new_credentials)} 份新签章（幂等复用 {len(audit_rows) - len(new_credentials)} 份），"
                f"进入本期报告号：{'、'.join(adopted_report_nos) or '（无）'}；"
                f"代审实际范围已按回执核验，移交与留存报告可区分核对"
            )
            return {
                "ok": True,
                "gazette": gazette,
                "entry": gazette,
                "credentials": result_credentials,
                "new_credentials": new_credentials,
                "进入本期报告号": adopted_report_nos,
                "范围核对": scope_audit,
                "代审核验": [a for a in scope_audit if a.get("审理归属") == "代审"],
            }, message


flow = SurveyFlowService()
