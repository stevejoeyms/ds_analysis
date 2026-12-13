# Harden Analysis Plugin UX & Resilience

- **Threat Model**: T2（单机/内网可信本地工作区，受管 DSH 宿主，输入数据与模型输出视为不可信边界）
- **Goal**:
  1. 修复 Windows 实测引入后遗留的 `tests/plugin-contract.test.js` 契约回归；
  2. 解决 `REVIEW-1.1.0-rc.9.md` 中的两项 analysis 残余问题：`P1-2 残余`（区分复核答案缺字段/格式错与模型不可用，并在重试提示中精确指出所缺字段）与 `P3-7`（多格式 `render` 时单文件被占用如 Excel 锁表不再整批崩溃，而是记录具体文件错误并继续渲染其余格式）；
  3. 重写面向最终用户的插件安装页 `plugins/data-expert/README.md`，用通俗中文讲清用途、核心闭环与使用方式；
  4. 递增插件版本至 `0.1.10`。
- **Out of Scope**: `ds_playwright`、`ds_privacy`、`aimem`、`meeting` 等其他插件与 `reportlab` 离线 wheel 打包。
