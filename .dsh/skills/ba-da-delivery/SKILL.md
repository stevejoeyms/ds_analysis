---
name: ba-da-delivery
description: BA+DA 专业报告交付规范：基于已通过 G4 校验的单一事实源 report_bundle.json，按场景按需渲染离线 HTML(ECharts)、Markdown、Excel、Word、PPT 与 Draw.io。
---

# 报告表达与多形态离线交付规范

## 表达纪律
1. **结论先行（金字塔原则）**：标题和首段直接给出核心判断与量化影响，不堆砌“本文分析了……”废话。
2. **证据闭环**：每个核心数字必须可在 `calc_results.json` 中按 `evidence_id` 复核。
3. **清零检查**：交付物中不得残留 `{{...}}`、`TODO`、`TBD`、`[insert]` 等占位符。

## 按场景默认交付组合（按需渲染，不机械全出）
- **简单查询**：`md`（按需追加 `xlsx`）
- **经营周/月报**：`html,md`（按需追加 `pptx,xlsx`）
- **专项异动排查**：`html,md,drawio`
- **多表核对及对账**：`xlsx,md`（含 `Audit_Values` 核对页）
- **正式报告/汇报**：`docx` 或 `pptx`

## 执行命令
```bash
python -m ba_da_engine.cli render --run-dir <run_dir> --formats html,md,xlsx
```
渲染器强制 Fail-Closed 校验 G1–G4 状态与 `report_bundle.json` SHA256，切勿跳过 Gate 手动修改输出文件。
