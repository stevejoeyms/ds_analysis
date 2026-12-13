## ADDED Requirements

### Requirement: 复核答案不完整错误分类与字段级重试提示
插件内置 G5 `review` 在复核模型返回结构或字段不完整时，MUST 在重试提示中指出具体缺失字段，并在重试仍失败时返回区别于服务不可用的明确错误码。

#### Scenario: SC-DE-12 复核 issue 缺字段精确重试与错误分类
- **AC-22**: 当复核模型返回 `result="issue"` 但缺少 `stage`、`kind` 或 `impact` 中的任意字段时，`rowProblem` SHALL 返回包含具体缺失字段名的 `INCOMPLETE_ISSUE` 诊断；若两轮重试后仍不满足行契约，`execute()` SHALL 返回 `error_code="REVIEW_ANSWER_INCOMPLETE"` 并保留 `detail`，而模型/网络不可用仍返回 `REVIEW_PENDING`。

### Requirement: 多格式渲染单文件 IO 故障隔离
`ba_da_engine` 的 `render` 命令在批量输出多格式交付物时，单个输出文件被占用或发生 IO 错误 SHALL NOT 中断其余格式渲染，且未过门禁 MUST 仍 Fail-Closed。

#### Scenario: SC-DE-13 单文件被占用时隔离失败并继续渲染其余格式
- **AC-23**: 当 `--formats html,xlsx,md` 中 `report.xlsx` 触发 `PermissionError` 时，`render` SHALL 在 `deliverables` 中记录该格式为 `FAILED_IO`（含目标文件路径与错误原因）并继续完成 `html` 与 `md` 渲染；若所有请求格式均因 IO 失败，SHALL 返回 `RENDER_IO_FAILED`；若前置 G4/G5 门禁未通过，MUST 仍 Fail-Closed 拒绝产出。

### Requirement: 面向最终用户的插件安装页说明
`plugins/data-expert/README.md` MUST 使用最终用户可理解的自然语言说明插件定位、端到端工作逻辑与使用方式，不得以裸 CLI 参数或仓库构建脚本作为主内容。

#### Scenario: SC-DE-14 插件安装页可读性与契约完整
- **AC-24**: `plugins/data-expert/README.md` SHALL 用通俗中文描述插件用途、从提问到独立复核交付的工作逻辑及使用边界，且 `tests/plugin-contract.test.js` 与 `plugins/data-expert/review.test.mjs` 全量通过。
