# Tasks: dsh-data-expert-core

- **Impact Categories**: `cross-repo` (ds_playwright 着陆区契约), `content-budget` (CLI 有界输出 & Skill 长度上限), `offline-windows` (纯离线打包与重算降级)
- **Mapped Scenarios**: `SC-DE-01`, `SC-DE-02`, `SC-DE-03`, `SC-DE-04`, `SC-DE-05`

## 对抗与边界测试矩阵（左移审视后固化）
| 编号 | 对抗/边界场景 | 预期行为 | 层级 |
|---|---|---|---|
| T1 | GB18030 CSV + 前导零单号 `"0012345"` + 18位长ID | 解码无乱码、前导零与末位精度100%保留 | 单测 / E2E |
| T2 | Excel 未保存公式缓存 (`None`) + 合并单元格 + 底部合计行 | G1 检出空缓存直接 `BLOCK`；合法表正确 `ffill` 并剥离合计行 | 单测 / E2E |
| T3 | 对账含 `NaN` 空键、重复键、正负反号与 `0.01` 浮点误差 | 空键不笛卡尔积、重复键隔离、总账试算 100% 平衡 | 单测 / E2E |
| T4 | 不完整月份对比 & `MAD == 0` 极偏态列 | 自动切换同天数对齐并标注；自动回退 IQR 不除零崩溃 | 单测 |
| T5 | 契约引用幻觉列名 / 无 `evidence_id` / 报告残留 `{{...}}` | G2 / G4 分别 `BLOCK` 且零副作用落盘正式交付物 | 契约校验 |
| T6 | HTML 单元格含 `<script>alert(1)</script>` XSS 载荷 | 渲染输出经过转义且单文件零外部 CDN 请求 | E2E |
| T7 | 通过 `ds_playwright` 模拟着陆区 `source_meta.json` 接入完整跑通至多形态产出 | 端到端链路 `lineage.json` SHA256 贯通、跨格式数字 100% 一致 | 真实 E2E |
| T8 | **门控跳步与回退脏状态**：未过 G4 或篡改 `report_bundle.json` 直接调渲染器；以及 S4→S3 回退后重跑 | 渲染器 Fail-Closed 拒绝产出；回退递增 `attempt_id` 隔离旧产物，不污染新轮次 | 契约校验 / E2E |
| T9 | **着陆区越权与载荷注入**：`source_meta.json` 含 `../` 路径穿越；单元格含 `=CMD\|...` 与提示词注入文本 | `ingest.py` 直接 `BLOCK` 越权路径；Excel 数据单元格做公式前缀转义，样本输出显式数据域隔离 | 单测 / 契约校验 |
| T10 | **Windows 离线降级与编码边界**：模拟无 `pyarrow`/`Excel COM` 且含中文 JSON stdout | CLI 中文无乱码，规范表自动回退 CSV/JSONL，Excel 自动降级生成 `Audit_Values` 页且无 `AF_UNIX` 报错 | 单测 / E2E |

## 原子化实施任务
- [x] 1. 搭建 `ba_da_engine` 基础框架：`cli.py`（有界 JSON 输出契约）、`contracts/` Schema、运行目录与 `lineage.json` 血缘管理器。
- [x] 2. 实现 `ba_da_engine/ingest.py`：支持 `ds_playwright` 着陆区 `source_meta.json` 注册、编码自动探测、前导零保护、Excel 合并单元格/表头/合计行/空公式缓存检测与规范表输出。
- [x] 3. 实现 `ba_da_engine/ops/` 通用分析算子（`M01–M08` + 受控自定义脚本槽位）。
- [x] 4. 实现 `ba_da_engine/gates.py`：G1–G4 三态校验引擎（`PASS`/`WARN`/`BLOCK`）。
- [x] 5. 实现 `ba_da_engine/renderers/` 与离线资产：HTML（全内联 `echarts.min.js`）、Markdown、Excel（活公式+三级重算探针）、Word、PPT、Draw.io、静态图。
- [x] 6. 编写 `.dsh/skills/`（`ba-da-orchestrator`、`ba-da-delivery` 及 `references/`）与 `domain_packs/_template/`。
- [x] 7. 编写薄 Cordis 插件 `plugins/data-expert/` 与 Windows 离线安装/打包脚本（含 Python 离线 wheel 收集脚本）。
- [x] 8. 编写并运行完整 Golden + 对抗测试集，生成 `.gate/<runId>/report.json` 与 `archive-check`。
