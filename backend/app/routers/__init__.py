"""业务路由汇总：代审交接专用路由优先注册，通用资源路由按模块 key 分派。"""
from __future__ import annotations

from app.routers import cross_module, resource, survey_flow

# survey_flow 中的 /api/basin_survey/<固定段> 等路径必须先于
# resource 的 /api/{module}/{entry_id} 动态路由注册，避免被 int 校验拦截。
ROUTERS = [survey_flow, cross_module, resource]
