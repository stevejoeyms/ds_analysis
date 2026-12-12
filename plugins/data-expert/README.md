# `@local/data-expert`

## 从课题到交付

用于经营复盘、异常定位、对账和假设验证。比如销售下滑时，先核对样本和同期口径，再量化地区贡献。缺少客户历史时，不能把流失当成原因。

用户原题 → 最少取数 → G1 覆盖 → G2 口径和筛选 → G3 执行验算 → G4 报告证据 → G5 独立复核 → 交付

用 `init-run --run-dir RUN --brief-file brief.json` 固定原题，示例 `{"question":"收入为何下降","objectives":["量化区域贡献"],"approved_changes":[]}`。后续只追加用户确认的变更。计划中每个 filters 名称须有 filter_rules 定义，如 `{"exclude_test_accounts":{"column":"is_test","op":"eq","value":0}}`。G4 可用 `binding` 绑定 field、unit、text 与 baseline。
G4 后通过插件 data_expert_exec 的 review 命令传入 ["--run-dir","RUN"]。审查使用当前 DSH 模型的两个新上下文，先看原题和计算，再核对报告。需要可用的模型服务。仅在可信本地工作区使用，文件摘要用于防止误用旧结果，不能证明作者身份。模型判断可能出错。

取数前先聚合或选列。排除无关姓名、手机号、证件、地址，避免在文件名和备注携带个人信息。规则无法识别所有自由文本。ingest 的 --privacy-file 或网页文件的 privacy 按列名提供 method、scope、represents、comparable。客户去重还需来源确认 unique=true 并声明 entity=customer。号码或 VIN 只代表联系方式或车辆。

DSH Cordis plugin for the deterministic BA+DA engine. Supported host range: DSH `>=0.2.2-rc.5 <0.3.0`.

## Offline release

From the repository root, run:

```sh
python3 scripts/build_plugin_package.py --out-dir dist
```

The resulting tgz contains the Python engine, its domain/contracts/assets, both BA+DA skills, and the checked-in Windows wheels for PyYAML, chardet, docxtpl, Jinja2, MarkupSafe, python-docx, lxml, pywin32 and typing_extensions. The plugin adds its packaged engine and `vendor/` directory to `PYTHONPATH`. Core pandas, numpy and openpyxl remain Harness Python prerequisites; pyarrow and matplotlib are optional and are not bundled. No npm runtime dependencies or online installation are required.

Install the tgz with DSH's normal plugin command. To install the included skills, copy `skills/ba-da-delivery` and `skills/ba-da-orchestrator` into `%USERPROFILE%\.dsh\skills\` (the `package-integrity.json` records the included skill and wheel versions and file hashes). `workspaceRoot` and `pythonBin` plugin configuration override the host cwd and discovered Harness Python.

Python selection uses `DSH_NODE_EXECUTABLE` when set, otherwise the Node executable, and prefers the adjacent DSH primary runtime Python before falling back to `python` on Windows or `python3` elsewhere. On Windows, pywin32 paths are included so `win32com.client` can import; Excel COM recalculation still requires installed Microsoft Excel.
