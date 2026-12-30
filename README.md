# StoreLens · AI 零售经营工作台 V3.0

**[在线作品集与产品演示](https://storelens-retail-ai-v20.biyyl108.chatgpt.site)** · **[直接进入交互工作台](https://storelens-retail-ai-v20.biyyl108.chatgpt.site/demo.html)** · **[GitHub Actions 云端验收](https://github.com/Gladiia8221/StoreLens/actions/runs/52708831577)**

公开演示无需登录或 API Key，使用原创模拟数据；所有业务计算在浏览器内执行，不连接 Dify 或后端。2026-12-30 云端验证任务 `verify` 与 `docker-smoke` 均已成功：199 项 Python 回归、24 组离线逻辑、11 项企业 HTTP 检查，以及 Docker 构建和容器健康检查。

**面向快消品（CPG）品牌的 AI Product Builder 作品集原型**  
终端陈列 → SFA 销售拜访 → DMS 经销渠道 → TPM 贸易促销 → 统一只读经营 Agent

StoreLens 将分散的终端执行、渠道履约、费用与制度变成可查询、可校验、可追溯的经营闭环。项目以原创虚构品牌、商品、门店、业务记录及生成货架样本为基础；用 AI 编程工具协助完成设计与研发。不是生产 SaaS、真实客户项目或商业收入证据。

## 1. 开始体验

- **单文件演示**：打开随 Release 交付的 V3.0 离线 HTML。纯浏览器运行，不需要网络请求、API Key 或安装。
- **静态作品集**：portfolio/index.html 是导览模板；用 scripts/build_portfolio.py 在验收后生成 dist/，含完整可交互工作台和可下载 JSON。GitHub Pages 工作流仅人工触发，实际公开需仓库所有者确认。
- **完整本地服务**：Python 3.12 是本版实际测试环境，首次安装需要联网下载依赖。Windows 双击 start_windows.bat，或执行：

```bash
python -m venv .venv
# 激活虚拟环境后执行
python -m pip install -r requirements.txt -c constraints-tested.txt
python run.py
```

打开 http://127.0.0.1:8788 ，Swagger 接口位于 http://127.0.0.1:8788/docs 。支持 OCR 相关回归时需另装 Tesseract 英文识别组件。浏览器、数据库均为单用户本地演示环境；不要上传真实客户数据，也不要将服务直接暴露公网。

Docker 方案（GitHub Actions 已实际构建镜像并通过容器健康检查）：安装 Docker Compose v2 后执行 `docker compose up --build`，端口仅绑定 127.0.0.1，具名卷持久化 data/。复制 .env.example 到 .env 后配置可选 API，严禁将密钥提交仓库。

## 2. 产品演示主线

**V2.3 视觉预算方案**：上传巡检时可选择本地图库候选（0 外部请求，仅人工线索）或 Dify 预算模式（最多 24 格、32 个目录项、单次工作流调用；小网格 JPEG 上限 32 KiB，大网格 64 KiB）。短别名在服务端恢复原 SKU，模型看不到计划货位；本地图库不外传。全部候选待复核，缺货只能人工确认。授权照片包装参考测试用独立脚本，不混入真实 SKU 巡检。

| 场景 | 产品功能 | 技术与交付设计 |
|---|---|---|
| 终端执行 | SKU 参考图、候选识别、人工复核、整改 | 视觉结果结构化、拒识门、确定性陈列与任务规则 |
| SFA | 销售拜访计划→签到→巡检→提交→审核 | 状态机、关联证据、时点与归属验证 |
| DMS | 经销商、订单、预留、出库、签收 | SQLite 原子事务、库存流水、历史订单归属 |
| TPM | 活动政策、目标、验收、费用核准与核销 | 预算约束、人工审核、费用记录不直接支付 |
| Agent | 日报、风险队列、制度查询 | 8 个白名单工具、固定范围与快照、可点击 E 证据、无写工具 |
| RAG | 模拟制度检索、本地上传 Markdown | 词法检索（非向量 RAG）、可追溯片段，模型不接收文档正文 |

推荐 5 分钟演示：打开经营 Agent → 今日经营日报 → 综合风险排查 → 点击 P1 订单证据 → 进入 DMS → 验证拒绝“直接确认订单并发货”。随后切换门店/经销商，展示库存和总预算不会被错误分配。

## 3. 系统结构

```mermaid
flowchart TD
    U[用户自然语言问题] --> G[意图、范围、权限门]
    G --> P[本地规则 / 可选 Dify 规划]
    P --> T[8 个只读工具]
    T --> S[SQLite 业务快照 / 原创模拟快照]
    T --> K[制度词法检索]
    S --> E[主机计算与证据引用]
    K --> E
    E --> A[确定性回答与人工处置]
```

完整版本 Python/FastAPI、SQLite、Pillow/NumPy/Tesseract、原生 JavaScript/HTML/CSS。离线与在线静态演示不连接 Python API，不调用外部模型；前端规则实际计算经营指标，视觉识别则为内置历史回放或人工录入。完整服务通过一个已发布的 Dify 统一工作流支持图片候选、工具规划和证据选择，事实由主机计算。云端应用仍保留 V2.1 名称，V2.3 为本地集成及视觉预算优化版本。

## 4. 已验收与未完成

| 本地证据 | 结果 |
|---|---|
| Python 回归 | 199/199（V3.0 本地） |
| 离线 JS 逻辑及页面结构 | 24/24 组 |
| 同一挑战集（修复前→后） | 17/24 → 24/24；开发回归，非独立模型准确率 |
| 修复后新增、未调优挑战集 | 8/12，明确保留 4 项待改进 |
| 固定经营问题 | 25/25 |
| 固定模拟指标 | 34/34 |
| V2.2 历史 Dify Service API 端到端业务检查 | 9/9；3 次真实工作流，模型效果独立评价 |
| V2.2 历史视觉效果（原创模拟、24 格） | 3/24 正确候选或合理拒识；不满足自动识别目标 |
| V2.2 授权真实照片基线（同一张照片 8 个裁切区域） | 2/8 状态或参考编号正确，0/6 正确已知参考编号；全部拒识 |
| V2.3 同图真实模型 | 3/8 状态或参考编号正确；1/6 已知参考识别；15,612 token（较基线 -58.96%） |
| V2.3 同图模型加本地参考提示 | 7/8 状态或候选命中，5/6 已知参考命中；同照片相邻参考图，非独立验证且不确认 SKU |
| 原创合成校准图本地候选 | 24/24（历史合成校准图，零外部调用，非新留出集） |
| Uvicorn 实际本地 HTTP | 7/7 |
| Chromium 交互复测（V2.2） | 浏览器二进制缺失，未启动；保留 V2.1 历史结果 |
| ASGI API 发布预检 | 7 项（版本、健康、文档、静态文件、工具与配置门） |
| 源码常见凭据模式检查 | 无匹配，非全面安全审计 |

- [V1.9 经营 Agent 验收及口径](docs/统一经营决策Agent验收_V1.9.md)
- [V2.3 Python 测试日志](docs/test_results_v23.txt) · [离线日志](docs/offline_logic_v23.txt) · [发布预检](docs/release_check_v23.json)
- [V2.3 视觉优化与成本报告](docs/视觉识别与调用成本验收_V2.3.md) · [评测汇总](docs/vision_budget_report_v23.json)
- [V2.2 真实 API 验收及效果分析](docs/真实API联调与交付报告_V2.2.md) · [去标识化验收汇总](docs/service_api_acceptance_v22.json)
- [挑战题与基线](benchmark/decision_live/v20_baseline_report.json) · [挑战回归](benchmark/decision_live/v21_regression_report.json) · [新增挑战](benchmark/decision_live/followup_report.json)
- [V2.1 联调与验收](docs/联调与验收报告_V2.1.md)
- [授权货架样本试点协议](docs/真实门店照片试点与标注协议_V2.1.md)
- [固定问题集](benchmark/decision/cases.json) · [验收结果](benchmark/decision/report.json)
- [版本历史](docs/版本历史_V1.x.md)
- [发布操作说明](docs/发布操作指南_V2.0.md)

**不应声称：** 这些开发集通过率是模型泛化准确率、真实门店运营成果、真实销售/利润、客户验证或商业收入。本版已用真实 Dify Service API 联通视觉与两阶段 Agent，视觉指标未达上线门槛，不能自动替代人工；GitHub Actions CI 和 Docker 构建/容器健康检查已经通过；GitHub Pages 工作流尚未启用。公开静态演示已独立部署。可选本地认证与租户隔离已通过专项检查；生产安全评审、跨设备测试及客户试点仍待完成。

### V3.0 新增验收
- [视觉独立种子留出](benchmark/eval_v24/report.json)：144 格，门控精确率 87.84%、召回 60.19%、目录外误接受 16.67%；未达上线要求。仅原创合成，同渲染域。
- [HTTP 企业验收](docs/enterprise_http_v30.json)：11/11 本地真实 TCP HTTP；可选认证、三角色、隔离目录、CSRF、审计。非生产安全审计。企业模式默认禁止外部模型。
- [产品 PRD](docs/PRD_V3.0.md) · [商业试点与验收](docs/商业试点与验收_V2.6.md) · [测试日志](docs/test_results_v30.txt) · [离线日志](docs/offline_logic_v30.txt)
- 定价、节省与收入只是假设；实际公司试点未启动。

## 5. 复现与自动化

在项目根目录执行：

```bash
mkdir -p release-output
python -m unittest discover -s tests -p 'test_*.py' -v
python benchmark/evaluate_decision.py
python benchmark/evaluate_decision_live.py --mode baseline
python build_offline.py release-output/demo.html
node tests/offline_logic.mjs release-output/demo.html
python scripts/release_check.py --demo release-output/demo.html --output release-output/preflight.json
```

.github/workflows/verify.yml 提供 Python 3.12、Node 22、OCR 依赖安装、回归、离线构建与发布预检。portfolio-pages.yml 为人工触发静态演示部署；不部署可写 Python API。verify.yml 已在 GitHub Actions 实际执行成功（[运行记录](https://github.com/Gladiia8221/StoreLens/actions/runs/52708831577)），包括 Docker 镜像构建与容器健康检查。portfolio-pages.yml 尚未启用；公开演示使用独立静态站点。

## 6. Dify 可选接入

优先导入 `workflow/StoreLens_V2.3_Unified.yaml`（基于 V2.2 云端导出，按已经实际发布的视觉提示词更新复现；V2.2 DSL 保留作回滚）。选择有可用额度且支持视觉的模型，发布 Workflow、打开 Backend Service API；可关闭 Web App 与 MCP，避免额外入口。仅在本机 .env 设置如下两项：

```dotenv
STORELENS_UNIFIED_DIFY_BASE=https://api.dify.ai/v1
STORELENS_UNIFIED_DIFY_KEY=
```

将第二项填为该应用自己的 Service API Key。重启本地服务后选择 Dify Mode 并确认同意。图片、PLAN、SELECT 互斥路由；未配置或配置不完整时拒绝，不回落到旧密钥。V1.5 独立 Agent 旧工作流仅保留历史实现/离线回放，未绑定 V2.2 统一凭据。禁止发送 API Key 给 HR、写进浏览器、上传 GitHub 或公开日志。

`python scripts/service_api_smoke.py --allow-live --output pilot/private/service_api_live.json` 用原创合成样本复现一次视觉和两阶段决策，最多三次工作流调用。外部调用可能消耗账户额度；没有实际计费回执时金额为 null。未授权不能上传真实照片或经营数据。真实照片和私人运行日志不包含在交付源代码中。

### V2.3 评测复现

`python scripts/local_reference_synthetic.py` 本地运行原创校准样本。私有授权裁切网格、参考目录、预标注及相邻参考图库不附在源码；使用自己的授权材料，通过 `scripts/vision_budget_eval.py --help` 和 `scripts/local_reference_eval.py --help` 了解实际模型及零调用参考检索测试。真实请求必须显式传入 --allow-live。两次开发实验累计 30,974 个 Dify 报告 token；实际计费金额未知。只比较单次同图开销，不能推出大规模费用节省。

## 7. 数据、安全和发布

- 固定原创模拟样本，不附带用户真实公司营业执照、招投标文档、客户经营数据或凭证。确认素材来源、凭据及日志后才公开；模式扫描未命中不代表零泄漏风险。
- 完整服务没有生产多租户、认证与角色授权；只适合个人本机使用。
- 公开作品集仅部署静态 HTML，浏览器本地实操可随时清除。离线文档启用 Content-Security-Policy，禁止 network connect；不得接入客户端 API Key。
- 开源许可证：MIT，见 LICENSE。发布仅包含原创模拟数据和脱敏测试汇总。
