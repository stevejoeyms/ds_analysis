# DSH Data Expert (`dsh-data-expert`)

面向 **纯 Windows 企业内网物理断网环境** 的通用 BA+DA 专家分析 Plugin + Skill + 确定性 Python 引擎。

## 核心能力
- **标准 Skill 方法论层** (`.dsh/skills/`): 融合 IIBA/INFORMS + Anthropic (`explore-data`/`analyze`/`validate-data`/`reconciliation`) + OpenAI Context Skills/模板范式。
- **可插拔领域语义层** (`domain_packs/`): 纯文件化 `metrics.yaml` + `glossary.md` + 企业模板，通过对话 `@` 增量维护，无需前端后台。
- **确定性 Python 引擎** (`ba_da_engine/`):
  - `ingest.py`: GBK/GB18030/UTF-16 自动编码探测、前导零与长 ID 锁定、Excel 合并单元格与合计行处理、未计算公式空缓存硬阻断、`ds_playwright` 着陆区 `source_meta.json` 越权路径防穿越。
  - `ops/`: 通用算子 `M01–M08`（周期同比与半月对齐、帕累托正负双栏、PVM/Mix-Rate 守恒、差异守恒下钻、未缩放 `MAD`/IQR 异常、漏斗、整数分+隔离空键/重复键对账、受控 EDA）与注册式自定义算子槽位。
  - `gates.py`: G1–G4 三态质量 Gate（`PASS`/`WARN`/`BLOCK`）与不可变 `lineage.json`（SHA256 血缘）。
  - `renderers/`: Fail-Closed 同源多形态离线渲染（单文件全内联 `echarts.min.js` HTML + XSS 转义、Markdown、Excel 活公式+公式注入防护+Windows COM/LibreOffice/Audit_Values 三级重算、Word `w:eastAsia` 加固、PPT、Draw.io XML）。
- **薄 Cordis 插件** (`plugins/data-expert/`): 零三方 npm 运行时依赖纯 ESM Host，使用 `execFile` (`shell: false`, `PYTHONUTF8=1`) 调用引擎。

## 与 `ds_playwright` 衔接
将 `ds_playwright`（https://github.com/stevejoeyms/ds_playwright）采集的数据落盘至 `workspace/landing/web/<batch_id>/` 并附带 `source_meta.json`：
```bash
python -m ba_da_engine.cli register-web --run-dir workspace/runs/demo --landing-root workspace/landing --batch-dir workspace/landing/web/batch_001
```

## Windows 离线打包与安装
1. 在联网机器下载 Windows x64 离线 wheel：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\download_offline_wheels.ps1
   ```
2. 将整个目录拷贝至无空格路径（如 `C:\dsh-data-expert`），在内网执行：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\Install-Windows-Offline.ps1
   ```

## 运行门禁与回归测试
```bash
python3 scripts/run_gate.py
```

## DSH 插件 0.1.3

在仓库根目录执行 `python scripts/build_plugin_package.py` 生成独立插件 tgz。直接在源码目录运行 npm pack 会遗漏引擎和依赖。构建脚本离线校验仓库内 Windows CPython 3.12 x64 增量 wheel，基础环境仍需 requirements.txt。技能安装、可选依赖和路径覆盖见 [插件说明](plugins/data-expert/README.md)。用 Python 3.11+ 执行 `python scripts/run_gate.py` 可同时检查引擎、工具契约和安装后的插件。
