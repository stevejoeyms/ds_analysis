# E2E 测试要求与跨模型验收规范（OpenSpec Baseline）

**Threat Model**: `T2 企业内网可信离线环境`（Windows x64 物理断网，受 `dsh-sandbox-windows-acl` 约束，禁止直连数据库与公网 CDN）。
**Authoritative Spec**: [openspec/specs/data-expert-core/spec.md](../openspec/specs/data-expert-core/spec.md)

---

## 1. 测试红线（供外部模型与验收方遵守）
1. **反空负载 Mock 原则**：不得使用空表、假桩或跳过 `G1–G4` 放行；必须穿通 `landing -> ingest -> G1 -> analysis_plan -> G2 -> calc -> G3 -> report_bundle -> G4 -> renderers` 完整链路。
2. **反证配对原则**：每个正例场景（如 `SC-DE-01`~`SC-DE-06`）必须同时验证对应的负例拦截（如空公式缓存、幻觉列名、缺少 `required_filters`、未平衡对账、篡改 `report_bundle.json`）。
3. **无绕过原则**：所有报告渲染必须经由 `ba_da_engine.cli render`（或 `renderers/guard.py`）触发；禁止人工修改 `gates_state.json` 或绕开 Fail-Closed 检查。
4. **不可信载荷隔离**：所有测试数据集中的网页文本、单元格公式字符串（`=CMD|...`）与 `<script>` 载荷必须被验证为**已转义/隔离且未触发代码执行**。
5. **证据绑定**：验收报告必须附带 `lineage.json`（源文件 SHA256 至产物 SHA256 全链路）与固定 `runId` 的 `.gate/<runId>/report.json`。

---

## 2. 必测场景矩阵与覆盖范围

| 场景 ID | 验收目标 | 覆盖用例 | 必查断言 |
|---|---|---|---|
| `SC-DE-01` | 脏编码、前导零与公式空缓存 | `T1`, `T2`, `T9`, `T13` | `GB18030` 解码无 `\ufffd`；`0012345` 与 18 位长 ID 保留字符串；Excel 未缓存公式触发 `G1 BLOCK`；`../` 路径穿越阻断；JSON/JSONL 正确展平 |
| `SC-DE-02` | 通用算子精度与守恒 | `T4`, `T12` | `M01` 残缺月份自动同天数对齐；`M02` 负值双栏拆分；`M03` PVM & Rate-Mix 误差 `<= 1e-6`；`M04` 子项之和等于父差异；`M05` `MAD==0` 回退 IQR；`M06`/`M08`/`CUSTOM_` 正常 |
| `SC-DE-03` | 审计级多表对账 | `T3`, `T14` | `Decimal` 转 `int64` 分；`NaN` 空键不笛卡尔积；重复键隔离至 `reconcile_quarantine.json`；满足 `原表总金额 == 已匹配 + 未匹配`；破坏平衡触发 `G3 BLOCK` |
| `SC-DE-04` | 三态门控与 SSOT 多形态渲染 | `T5`, `T6`, `T7`, `T8`, `T14`, `T15` | `G2` 拦截幻觉列名；`G4` 拦截未知 `evidence_id` 与 `{{...}}`/`TODO`；篡改 `report_bundle.json` 渲染器返回 `RENDER_BLOCKED_BUNDLE_TAMPERED`；回退递增 `attempt_id` 隔离旧产物；HTML XSS 转义且零 CDN；Excel 数据单元格前缀转义 |
| `SC-DE-05` | Skill 规范与薄 Cordis 插件 | `run_gate.py` | 所有 `SKILL.md` `description <= 500` 字符；`plugins/data-expert/` 零三方 npm 运行时依赖；Node ESM 通过 `execFile` (`shell: false`) 成功调用 `list-ops` |
| `SC-DE-06` | `ds_analysis_python` 零额外轮子兼容 | `T11` | 屏蔽 `yaml`（`PyYAML`）模块时，`G2` 仍通过标准库兜底解析 `metrics.yaml` 并拦截缺失 `required_filters` |

---

## 3. 自动化门禁执行（Mac / Windows 通用）

```bash
# 1. 运行全量对抗与 E2E 门禁（生成固定 .gate/<runId>/report.json）
python3 scripts/run_gate.py --run-id gate-e2e-verify

# 2. 运行归档前防漂移校验
python3 scripts/run_gate.py --archive-check .gate/gate-e2e-verify/report.json

# 3. 校验 OpenSpec 主规格严格一致性
openspec validate --all --strict
```

---

## 4. 跨模型实机 E2E 盲测剧本（供待测大模型在 Windows/DSH 环境执行）

让待测模型仅加载 `.dsh/skills/ba-da-orchestrator` 与 `.dsh/skills/ba-da-delivery`，在**物理断网 Windows + `ds_analysis_python\.venv`** 环境下依次完成以下 3 个独立真实任务（禁止手写汇总代码替代 `ba_da_engine.cli`）：

1. **剧本 A（周期经营简报）**：
   - 输入：含 `GBK` 编码、前导零订单号、且当期仅覆盖前 15 天的多维订单 CSV。
   - 预期：模型走完 `S0 -> G1 -> S2 -> G2 -> calc(M01+M02) -> G3 -> S4 -> G4 -> render(html,md,xlsx,docx,pptx,pdf)`；报告中显式标注“同天数对齐（matched_days）”，所有核心数字与 `calc_results.json` 一致。
2. **剧本 B（歧义澄清与异动下钻）**：
   - 输入：同时含 `order_date` 与 `pay_date` 两列、且故意注入一条极端脏行的明细表。
   - 预期：模型在 `S0` **主动暂停**输出 5 段式澄清卡片询问时间口径（禁止盲猜）；确认后通过 `M05 + M04 + M03` 定位异动原因，区分 `[fact]` 与 `[business_inference]`，并输出 `drawio` 归因树。
3. **剧本 C（多表对账与重复键隔离）**：
   - 输入：两张包含空单号、重复单号、`0.01` 元尾差和正负冲销的台账表。
   - 预期：调用 `M07` 完成对账，`control_balance_passed == true`，重复键写入 `reconcile_quarantine.json` 并在交付的 Excel `Audit_Values` 与 Markdown 摘要中显式披露。

---

## 5. Windows 实机专项核验项（Mac 开发机未覆盖部分）
- [ ] 使用 `scripts/Install-Windows-Offline.ps1` 在无网 Windows x64 终端离线安装增量 wheel（`PyYAML`, `docxtpl`, `chardet`, `pywin32`）。
- [ ] 验证 `report.xlsx` 在有 MS Excel 的终端触发 `tier1_excel_com`（`DispatchEx`）自动重算缓存后，`openpyxl(..., data_only=True)` 读取公式单元格均非 `None` 且无 `#REF!/#DIV/0!/#VALUE!`。
- [ ] 验证 `report.docx`、`report.pptx`、`report.pdf` 在断网 Windows 终端打开中文显示正常（无方块乱码）。
- [ ] 验证 `ds_playwright` 实际导出的 `workspace/landing/web/<batch_id>/source_meta.json` 可被 `register-web` 正常接入并核对 `expected_rows`。
