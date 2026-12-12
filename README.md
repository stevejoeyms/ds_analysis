# DSH Data Expert (`dsh-data-expert`)

## 从课题到交付

用于经营复盘、异常定位、对账和假设验证。比如销售下滑时，先核对样本和同期口径，再量化地区贡献。缺少客户历史时，不能把流失当成原因。

用户原题 → 最少取数 → G1 覆盖 → G2 口径和筛选 → G3 执行验算 → G4 报告证据 → G5 独立复核 → 交付

用 `init-run --run-dir RUN --brief-file brief.json` 固定原题，示例 `{"question":"收入为何下降","objectives":["量化区域贡献"],"approved_changes":[]}`。后续只追加用户确认的变更。计划中每个 filters 名称须有 filter_rules 定义，如 `{"exclude_test_accounts":{"column":"is_test","op":"eq","value":0}}`。G4 可用 `binding` 绑定 field、unit、text 与 baseline。
G4 后通过插件 data_expert_exec 的 review 命令传入 ["--run-dir","RUN"]。审查使用当前 DSH 模型的两个新上下文，先看原题和计算，再核对报告。需要可用的模型服务。仅在可信本地工作区使用，文件摘要用于防止误用旧结果，不能证明作者身份。模型判断可能出错。

取数前先聚合或选列。排除无关姓名、手机号、证件、地址，避免在文件名和备注携带个人信息。规则无法识别所有自由文本。ingest 的 --privacy-file 或网页文件的 privacy 按列名提供 method、scope、represents、comparable。客户去重还需来源确认 unique=true 并声明 entity=customer。号码或 VIN 只代表联系方式或车辆。

面向 **纯 Windows 企业内网物理断网环境** 的通用 BA+DA 专家分析 Plugin + Skill + 确定性 Python 引擎。

## 核心能力
- **标准 Skill 方法论层** (`.dsh/skills/`): 融合 IIBA/INFORMS + Anthropic (`explore-data`/`analyze`/`validate-data`/`reconciliation`) + OpenAI Context Skills/模板范式。
- **可插拔领域语义层** (`domain_packs/`): 纯文件化 `metrics.yaml` + `glossary.md` + 企业模板，通过对话 `@` 增量维护，无需前端后台。
- **确定性 Python 引擎** (`ba_da_engine/`):
  - `ingest.py`: GBK/GB18030/UTF-16 自动编码探测、前导零与长 ID 锁定、Excel 合并单元格与合计行处理、未计算公式空缓存硬阻断、`ds_playwright` 着陆区 `source_meta.json` 越权路径防穿越。
  - `ops/`: 通用算子 `M01–M08`（周期同比与半月对齐、帕累托正负双栏、PVM/Mix-Rate 守恒、差异守恒下钻、未缩放 `MAD`/IQR 异常、漏斗、整数分+隔离空键/重复键对账、受控 EDA）与注册式自定义算子槽位。
  - `gates.py`: G1–G5 三态质量 Gate（`PASS`/`WARN`/`BLOCK`）与不可变 `lineage.json`（SHA256 血缘）。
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

## DSH 插件 0.1.4

在仓库根目录执行 `python scripts/build_plugin_package.py` 生成独立插件 tgz。直接在源码目录运行 npm pack 会遗漏引擎和依赖。构建脚本离线校验仓库内 Windows CPython 3.12 x64 增量 wheel，基础环境仍需 requirements.txt。技能安装、可选依赖和路径覆盖见 [插件说明](plugins/data-expert/README.md)。用 Python 3.11+ 执行 `python scripts/run_gate.py` 可同时检查引擎、工具契约和安装后的插件。

## 测试与验收

[G5 独立复核与有限回退 E2E 用例、运行命令和待验项](E2E.md)
