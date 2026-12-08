# Proposal: DSH 通用 BA+DA 数据分析专家 Plugin/Skill 体系

**Threat Model**: `T2 企业内网可信离线环境`（纯 Windows 物理断网内网，DSH 宿主运行，无直连数据库权限，外部网页/本地文件数据视作不可信数据载荷而非指令）。

## 背景与目标
为解决内网弱模型在复杂数据分析中易出现口径漂移、心算幻觉、静默数据错漏（编码乱码/前导零丢失/空公式缓存/重复键膨胀）、盲猜歧义与多格式报告数字打架的问题，建设一套通用化、可离线部署的 **Plugin + Skill + 确定性 Python 引擎** 完整方案，并与现有 `ds_playwright` 网页取数项目无缝衔接。

## 可观测结果
1. **标准 Skill 与方法论底座**：提供遵循 `agentskills.io` 三层渐进式披露的 `ba-da-orchestrator` 与 `ba-da-delivery` Skill，覆盖 IIBA/INFORMS/Anthropic(`explore-data`/`analyze`/`validate-data`/`reconciliation`) 闭环工作流及通用方法库（描述/趋势/结构/PVM分解/异常/漏斗/对账/EDA/受控自定义槽位）。
2. **薄 Cordis Plugin 与离线安装**：提供零三方 npm 运行时依赖的 `plugins/data-expert` Cordis 插件与 Windows 离线打包/安装/校验脚本。
3. **确定性 Python 引擎与质量 Gate**：提供 `ba_da_engine` CLI，实现只读着陆区接入（含 `ds_playwright` `source_meta.json` 注册）、有界 JSON 摘要输出（<=20 行）、`G1–G4` 三态门控（`PASS`/`WARN`/`BLOCK`）、全链路 `lineage.json`（SHA256）及离线依赖打包方案。
4. **SSOT 多形态离线交付**：基于同一份冻结的 `report_bundle.json`，纯离线渲染 HTML（内联本地 `echarts.min.js`）、Markdown、Excel（活公式+Windows 三级重算探针）、Word、PPT、Draw.io 及静态图。
5. **可插拔领域语义层**：提供 `domain_packs/_template/`（OneData 口径卡 `metrics.yaml`、业务词典、报告模板），支持对话增量沉淀且无需修改核心引擎代码。

## Out of Scope
- 不开发独立 Web 前端配置后台或自建 BI 调度平台。
- 不实现直连数据库/数仓 MCP（所有网页数据由独立的 `ds_playwright` 采集至着陆区）。
- 不打包重型容器/Electron 运行时；重用本机 Python 并提供离线 wheel 下载打包能力。
