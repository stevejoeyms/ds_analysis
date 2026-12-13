# Tasks: harden-analysis-plugin-ux-and-resilience

- **影响类别**: `plugin-contract`, `cli-render`, `ux-docs`

## 对抗与边界测试矩阵
1. `INCOMPLETE_ISSUE` 缺失 `stage` / `impact` / `kind` 任一或多项时，`rowProblem` 精确列出缺失字段，重试提示携带该信息，两轮失败后 `execute` 返回 `REVIEW_ANSWER_INCOMPLETE`。
2. 传输/模型异常（`review unavailable: error`）时，`execute` 仍返回 `REVIEW_PENDING`（不误归类为 `REVIEW_ANSWER_INCOMPLETE`）。
3. `render --formats html,xlsx,md` 中 `report.xlsx` 抛出 `PermissionError` 时，`html` 与 `md` 仍成功写入，`deliverables` 含 `FAILED_IO` 与准确文件路径；当仅请求 `xlsx` 且抛出 `PermissionError` 时返回 `RENDER_IO_FAILED`。
4. `render --formats html,bogus` 在执行任何渲染前即以 `UNKNOWN_RENDER_FORMAT` 失败；未过 G4/G5 直接 `render` 仍 Fail-Closed。
5. `tests/plugin-contract.test.js` 真实打包 `local-data-expert-0.1.10.tgz` 并校验 `README.md`、`package-integrity.json` 与 `review()` 契约。

## 实施步骤
- [x] 1.1 修复 `tests/plugin-contract.test.js` 中 `review()` 测试桩并补充 `execute()` 错误分类单测与 `rowProblem` 缺失字段单测（`plugins/data-expert/review.test.mjs`）。
- [x] 1.2 更新 `plugins/data-expert/index.js` 实现 `INCOMPLETE_ISSUE` 字段级提示与 `REVIEW_ANSWER_INCOMPLETE` 错误分类，并将 `plugins/data-expert/package.json` 版本升至 `0.1.10`。
- [x] 1.3 更新 `ba_da_engine/cli.py` `_cmd_render` 实现格式前置校验与单文件 `PermissionError`/`OSError` 隔离，并在 `tests/test_e2e_and_adversarial.py` 增加对应单测。
- [x] 1.4 重写 `plugins/data-expert/README.md` 为面向 DSH 最终用户的通俗说明页。
- [x] 1.5 运行 `openspec validate --all --strict`、`python3 scripts/run_gate.py --run-id harden-ux-resilience`、`node --test` 与 Right-Shift 独立盲审，完成闭环。
