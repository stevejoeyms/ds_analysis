# Tasks: ds-analysis-python-compat

- **Impact Categories**: `offline-windows` (零新增 wheel 兼容)
- **Mapped Scenarios**: `SC-DE-06`

## 原子化任务
- [x] 1. 在 `ba_da_engine/gates.py` 实现 `metrics.json` 优先加载与无 `PyYAML` 时的标准库兜底解析器。
- [x] 2. 在 `ba_da_engine/ingest.py` 接入 `charset_normalizer` 编码兜底与 `xlrd` `.xls` 读取支持。
- [x] 3. 更新 `scripts/Install-Windows-Offline.ps1` 支持 `-PythonExe` 与自动探测 `ds_analysis_python\.venv\Scripts\python.exe`，并同步更新 `requirements.txt`。
- [x] 4. 在 `tests/test_e2e_and_adversarial.py` 增加“屏蔽 `yaml` 模块（模拟 `ds_analysis_python` 无 PyYAML 环境）”的对抗测试，运行 `run_gate.py` 与 `archive-check`。
