# Design: Harden Analysis Plugin UX & Resilience

## 1. 威胁模型与边界
- **T2 边界**：本地工作区可信，但输入文件锁状态（Windows Excel 占用 `report.xlsx`）和 G5 复核模型输出不可信。
- **Fail-Closed 原则不变**：G1–G5 任何阻断条件依然阻止正式交付；`render` 入口的 `assert_ready_for_render` 校验保持前置强制，不因单格式 IO 隔离而放行未过门禁的交付。

## 2. 权威归属与不变量
1. **G5 复核答案校验与错误分类（`plugins/data-expert/index.js`）**
   - `rowProblem(rows, ids, evidence)` 是插件侧复核行契约的唯一校验函数：
     - 当 `row.result === "issue"` 时，逐一检查 `stage`（须在 `["G1","G2","G3","G4"]`）、`kind`（须在 `["scope","coverage","calculation","unsupported","omission","contradiction"]`）与非空 `impact`，返回精确缺失列表，例如 `INCOMPLETE_ISSUE <id> missing=["stage","impact"]`，使 `askJson` 第二轮重试提示可指向具体缺失字段。
   - `execute()` 的错误分类：
     - 若异常消息匹配复核答案契约错误码（`EMPTY_REVIEW_ANSWER`、`BAD_REVIEW_ANSWER`、`BAD_REVIEW_SHAPE`、`ID_MISMATCH`、`DUPLICATE_IDS`、`BAD_RESULT`、`EMPTY_BASIS`、`BAD_EVIDENCE`、`SUPPORTED_WITHOUT_EVIDENCE`、`INCOMPLETE_ISSUE`、`MISSING_ROWS`），返回 `error_code: "REVIEW_ANSWER_INCOMPLETE"`（中文提示「独立复核返回格式或字段不完整，请重试或检查模型输出」），并保留 `detail`；
     - 其余传输/模型服务/超时异常仍返回 `error_code: "REVIEW_PENDING"`（「独立复核暂不可用，暂停交付」）。
2. **多格式渲染单文件 IO 隔离（`ba_da_engine/cli.py`）**
   - `_cmd_render` 在进入格式循环前先校验 `formats` 非法格式名（保持 `UNKNOWN_RENDER_FORMAT` 快速失败，不半途产出）。
   - 每个格式渲染时明确其目标输出路径 `target`，若触发 `PermissionError` / `OSError`（典型场景：Windows Excel 打开了 `report.xlsx`），捕获后记录 `{ "format": fmt, "path": str(target), "status": "FAILED_IO", "error": f"{type(exc).__name__}: {exc}" }`，继续渲染后续格式。
   - 若请求的所有格式均因 `FAILED_IO` 失败（没有任何成功或仅跳过可选依赖外的成功件），`record_lineage` 仍记录结果并以 `EngineError("RENDER_IO_FAILED", ...)` 返回结构化失败；若至少有一个格式成功产出，返回 `ok: True` 并在顶层附带 `failed_formats`（仅在存在失败时出现），保持现有调用方兼容。
   - **注意**：`assert_ready_for_render` 抛出的 `EngineError` 不在此 `except (PermissionError, OSError)` 捕获范围内，确保 G4/G5 阻断语义不被吞掉。
3. **面向用户的插件安装页（`plugins/data-expert/README.md`）**
   - 将开发者构建/CLI 参数文档保留在仓库根 `README.md`；`plugins/data-expert/README.md` 专注向 DSH 最终用户用自然语言说明：插件能做什么、5 步工作闭环（锁定原题→接入体检→先定口径再算→独立复核纠偏→多格式交付）、如何在对话中 `@local/data-expert` 使用，以及使用边界与可选依赖说明。
4. **插件版本与契约测试**
   - 修复 `tests/plugin-contract.test.js` 中 `review()` 桩函数返回 JSON 字符串并满足 `rowProblem` 契约。
   - `plugins/data-expert/package.json` 版本升级为 `0.1.10`。
