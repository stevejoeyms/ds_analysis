# 0.1.3 验证记录

基线 b384db0，macOS arm64，Python 3.13、Node 26。分发包已用 0.1.2，本次源码版本选择 0.1.3 避免同号异物。Gate 指纹 5579d63bdac2f3db8008a14ac32fad5088c5a226b193637ba0064be09103c2dc。

- SC-DE-05 旧 Gate 调用 handler 失败，已迁移为实际 execute、output 契约。tests/plugin-contract.test.js 检查 loader 数组、注册异常、无宿主服务和非法命令。
- SC-DE-07 执行 `PYTHON=$(which python) node tests/plugin-contract.test.js`。离线构建和安装 npm tgz，逐个校验清单 SHA256，工作目录含同名 Python 文件时仍从安装目录返回 8 个算子。Windows wheel 只做完整性检查，macOS 功能测试使用本机依赖。早期系统 Python 3.9 不支持 PYTHONSAFEPATH，测试需用 3.11+。
- SC-DE-01 至 07 执行 `python scripts/run_gate.py --run-id gate-plugin-013`，7/7 PASS，Python 14/14，含 CLI 数据接入至渲染 E2E。报告 .gate/gate-plugin-013/report.json。`python scripts/run_gate.py --archive-check .gate/gate-plugin-013/report.json` 通过。
- `openspec validate --all --strict --no-interactive` 和 `openspec validate --archived --strict --no-interactive` 均通过。Windows DSH 真实插件加载、Excel COM、独立双审待验收。未归档。
