# Design: 零额外依赖兼容 ds_analysis_python

## 1. 模块边界与唯一权威归属
- **Domain Registry 解析权威（`ba_da_engine/gates.py`）**：
  - 优先读取 `domain_packs/<name>/metrics.json`（原生标准库 `json`），其次读取 `metrics.yaml`。
  - 若环境安装了 `PyYAML` 则调用 `yaml.safe_load`；若缺失（如 `ds_analysis_python` 锁定集），回退到轻量确定性解析器 `_parse_metrics_yaml_fallback`（解析 `metrics:` 列表下的 `id` 与 `required_filters`），遇到无法识别的复杂 YAML 语法则 Fail-Closed 报错提示改用 `metrics.json`。
- **数据接入增强（`ba_da_engine/ingest.py`）**：
  - 编码探测在 `chardet` 之外增加 `charset_normalizer`（已锁定于 `ds_analysis_python`）作为兜底。
  - `.xls` 接入：在 `xlrd` 可用时安全读取旧版 `.xls`（保持首遍 `dtype=str` 防前导零丢失），缺失时给出明确安装提示。
- **Windows 安装探测（`scripts/Install-Windows-Offline.ps1`）**：
  - 支持 `-PythonExe` 参数或自动探测 `..\ds_analysis_python\.venv\Scripts\python.exe`、`.\.venv\Scripts\python.exe`。
