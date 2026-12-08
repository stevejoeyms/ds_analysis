# Proposal: 兼容 ds_analysis_python 离线环境

**Threat Model**: `T2 企业内网可信离线环境`（复用用户既有 `ds_analysis_python` Windows x64 离线 `.venv`，零新增外部 wheel）。

## 可观测结果
1. `gates.py` 支持 `metrics.json` 并在缺少 `PyYAML` 时使用纯标准库兜底解析标准 `metrics.yaml`，无需额外安装 `PyYAML`。
2. `ingest.py` 自动利用 `ds_analysis_python` 已锁定的 `charset_normalizer` 辅助编码识别，并在存在 `xlrd` 时支持读取旧版 `.xls`。
3. `Install-Windows-Offline.ps1` 支持自动探测传入或同级 `ds_analysis_python\.venv\Scripts\python.exe`。

## Out of Scope
- 不修改 `ds_analysis_python` 仓库锁文件或下载额外 wheel 包。
