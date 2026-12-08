# Delta Spec: ds-analysis-python-compat

## ADDED Requirements

### Requirement: 零额外依赖兼容 ds_analysis_python 离线环境
系统 SHALL 兼容仅包含 `ds_analysis_python` 锁定依赖集（无 `PyYAML`、`pyarrow`、`chardet`、`docxtpl`）的 Python 离线环境，不得因缺少可选包而阻塞核心接入、门控与渲染流程。

#### Scenario: SC-DE-06 无 PyYAML 下的 Domain 口径校验与编码兜底
- **AC-10**: 当 `yaml`（PyYAML）不可用时，`G2` Gate SHALL 自动使用标准库兜底解析 `metrics.yaml`（或优先读取 `metrics.json`）并准确拦截缺失 `required_filters` 或未定义 `metric_id`；若存在 `metrics.json` 则优先生效。
- **AC-11**: `ingest.py` 在 `chardet` 缺失时 SHALL 尝试 `charset_normalizer` 辅助解码，且在缺少 `PyYAML` 的子进程测试中全链路 E2E 仍能 `PASS`。
