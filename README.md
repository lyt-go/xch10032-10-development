# 水文水资源监测系统

水文工程师、测站值守员和数据分析师共同管理水文测站的流量水位监测，记录水质采样数据和洪水预警，核验报汛数据后编制水资源公报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 测站登记 | `station_register` | 测站档案 | 测站编号、测站名称、所在流域 |
| 水位监测 | `water_level` | 水位数据 | 关联测站、水位值、警戒水位 |
| 流量监测 | `flow_rate` | 流量数据 | 关联测站、流量值、流速 |
| 雨量监测 | `rainfall_monitor` | 雨量数据 | 关联测站、时段雨量、日雨量 |
| 水质监测 | `water_quality` | 水质数据 | 采样断面、采样深度、水温 |
| 泥沙测验 | `sediment_test` | 泥沙数据 | 关联测站、含沙量、输沙率 |
| 洪水预警 | `flood_warning` | 预警信息 | 预警编号、影响流域、预警等级 |
| 报汛电报 | `report_telegram` | 报汛档案 | 发报测站、发报时间、水情要素 |
| 仪器校准 | `instrument_calib` | 校准记录 | 仪器名称、仪器编号、校准参数 |
| 地下水监测 | `groundwater_level` | 地下水位 | 监测井号、井位坐标、地下水埋深 |
| 水资源公报 | `water_resource` | 公报档案 | 公报年份、公报范围、水资源量 |
| 水库运行 | `reservoir_oper` | 调度档案 | 水库名称、库水位、库容 |
| 流域调查 | `basin_survey` | 调查报告 | 调查流域、调查内容、地貌特征 |
| 代审交接单 | `survey_handover` | 代审交接单 | 交接单号、原复核人、接班人、移交/留存范围 |
| 代审交接回执 | `handover_receipt` | 代审交接回执 | 回执编号、交接单号、实际领到范围、范围核验 |
| 应急演练 | `emergency_drill` | 演练记录 | 演练方案、参与单位、演练科目 |
| 资料整编 | `hydrology_archive` | 整编档案 | 整编年度、整编项目、原始数据 |
| 污染事件 | `pollution_event` | 事件档案 | 事件编号、发生河段、污染物 |
| 经费预算 | `expend_budget` | 预算台账 | 预算项目、预算年度、预算金额 |
| 公众服务 | `public_service` | 服务记录 | 服务内容、服务对象、服务方式 |

## 代审交接与公报签章

流域调查支持**只移交一部分调查范围**的代审权限操作，领域逻辑集中在
`backend/app/services/survey_flow.py`，专用路由在 `backend/app/routers/survey_flow.py`，
前端在流域调查页的「代审交接工作台」和水资源公报页的「公报签章采用」面板。

业务链路（种子数据已预置东江 `DC-DJ-2026-009`、西江 `DC-XJ-2026-010` 两份报告，
原复核人高启明均已领取；另有交接前 2024 珠江旧公报 `id=9` 固化北江原签章凭据）：

1. **代审交接单** `POST /api/survey-handover/orders`（别名 `POST /api/basin_survey/handover/orders`、
   `POST /api/basin_survey/handover`）：传 `原复核人`、`接班人` 和 `报告id/报告号` 范围，
   仅移交勾选的报告；校验报告确属移交人且无未撤销的重复交接，同时快照 `留存范围`
   （如西江仍由原经办人办理）。
2. **代审交接回执** `POST /api/survey-handover/orders/{id}/receipts`（别名 `.../receipt`）：
   接班人按**实际领到**的报告签收回执；实际范围以回执为准并做一致性核验，
   回执覆盖的报告当前经办人切换为接班人（`审理归属=代审`），未领到的仍归原人。
3. **迟到补充报告** `POST /api/basin_survey/supplements`：同一补件按 `补件编号`
   （或报告号+旧复核单号+内容指纹）去重；非当前经办人提交会被权限拦截并留痕，
   两位经办人名下的重复提交只保留当前经办人名下的一份有效补件。
4. **复核签章** `POST /api/basin_survey/seals`：仅当前有效经办人可出具；
   同一报告只允许一份 `现行` 签章；代审签章携带交接单/回执号与实际代审范围和摘要。
5. **公报确认采用** `POST /api/water_resource/{公报id}/adopt-seals`
   （或 `POST /api/water_resource/{id}/seals`，也可走统一动作
   `POST /api/water_resource/{id}/actions` 的 `确认采用` / 带 `data` 的 `完成编制`）：
   完成编制时消费签章——按回执核验东江实际代审范围与签章人，
   同一公报对同一报告只可采用一份签章，已被其他公报消费的签章不可复用；
   凭据保存签章/报告快照与 SHA256 摘要，公报行记录 `进入本期报告号` 和 `签章凭据`。
   `GET /api/water_resource/{id}/seals` 与 `GET /api/gazette-adoptions/{凭据id}/verify`
   用于凭据核对；数据持久化在 sqlite，刷新或重启重开旧公报仍出示原签章。
6. 范围总览：`GET /api/survey-handover/custody`（别名 `GET /api/basin_survey/custody`）
   逐报告给出当前经办人、审理归属、交接/回执和现行签章，区分移交与原人留存。

交接单与回执同时注册为通用模块 `survey_handover`、`handover_receipt`，
可在统一工作台列表/登记/动作（`签收回执`、`撤销交接`、`核验回执`）中使用。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
