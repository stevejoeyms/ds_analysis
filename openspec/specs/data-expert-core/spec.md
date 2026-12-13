# data-expert-core Specification

## Purpose
定义面向纯 Windows 企业内网离线环境的 DSH 通用 BA+DA 数据分析专家体系核心规范，包括确定性数据接入与陷阱防护、通用分析算子与受控扩展、三态质量 Gate 与 SSOT 多形态离线交付、以及标准化 Skill/Domain Pack/薄 Cordis 插件封装契约。

## Requirements

### Requirement: 通用化数据接入与陷阱防护 (Ingest & Guardrails)
系统 SHALL 提供统一的数据接入器 `ingest.py`，支持 `ds_playwright` 着陆目录注册（`source_meta.json`）及本地 CSV/TSV/Excel/JSON 文件读取，MUST 在落盘规范表前完成编码识别、前导零锁定、合并单元格还原与公式空缓存检测。

#### Scenario: SC-DE-01 脏编码、前导零与公式空缓存防护
- **AC-01**: 输入包含 `GB18030`/`GBK` 中文编码与带前导零订单号（如 `"0012345"`）的 CSV 时，`ingest.py` SHALL 正确解码且保留完整字符串前导零，并输出 `profile.json`（样本行 <= 20）及源文件 SHA256。
- **AC-02**: 输入包含未计算公式缓存（`data_only=True` 读取为 `None`）的 `.xlsx` 文件时，G1 Gate SHALL 判定为 `BLOCK` 并拒绝静默将 `None` 视为 `0` 放行，返回明确错误码与重算提示，且不产出后续计算结果。

### Requirement: 确定性通用分析算子与受控扩展 (Deterministic Ops)
系统 MUST 将算术汇总、同环比对齐、PVM/Mix-Rate 分解、异常检测与多表对账收口至确定性 Python 算子，并支持消费冻结的 `analysis_plan.json` 契约与受控自定义脚本槽位。

#### Scenario: SC-DE-02 周期对齐、PVM 守恒与异常检测回退
- **AC-03**: 对比周期天数不一致（如本月前 15 天 vs 上月全月 30 天）时，`M01` 算子 SHALL 自动切换同天数对齐（MTD vs Prior-MTD）并在结果中显式标注。
- **AC-04**: 执行 `M03` PVM 或 Mix-Rate 分解时，各拆解项贡献之和 MUST 严格等于总差异（误差 <= 1e-6）；执行 `M05` 时若目标列 `MAD == 0`，算子 SHALL 自动回退 IQR/分位数法而非除零崩溃。

#### Scenario: SC-DE-03 审计级多表对账与重复键隔离
- **AC-05**: 执行 `M07` 对账时，系统 MUST 使用 `Decimal` 转整数分计算、过滤空键（防止 `NaN == NaN` 笛卡尔积），并将重复键单独隔离至 `AMBIGUOUS_DUPLICATE_KEY` 队列；最终满足 `原表总金额 == 已匹配 + 未匹配`，否则 G3 Gate 判定为 `BLOCK`。

### Requirement: 三态质量 Gate 与 SSOT 多形态离线交付 (Gates & Renderers)
系统 MUST 通过 G1–G4 校验并冻结单一事实源 `report_bundle.json`，再派生离线交付物；任何 `BLOCK` 状态 MUST 阻断正式交付。

#### Scenario: SC-DE-04 G2/G4 拦截与 SSOT 同源离线渲染
- **AC-06**: 当 `analysis_plan.json` 引用不存在的列名时，G2 SHALL 返回 `BLOCK` 并附带可用列名清单，零计算执行。
- **AC-07**: 当结论缺少 `evidence_id` 或报告正文残留 `{{`/`TODO` 占位符时，G4 SHALL 返回 `BLOCK` 并阻止写入交付目录；若跳过 G4 或篡改 `report_bundle.json` 直接调用渲染器，渲染器 MUST Fail-Closed 拒绝产出。
- **AC-08**: 通过 G4 后，渲染器 SHALL 从同一份 `report_bundle.json` 生成纯离线单文件 HTML（内联本地 `echarts.min.js`，无外链 CDN、HTML 转义防注入）、Markdown 与 Excel（含白名单活公式、不可信数据单元格前缀转义防公式注入，与跨平台重算/审计兜底）。

### Requirement: 标准化 Skill、Domain Pack 与薄 Cordis 插件封装
系统 SHALL 提供符合 `agentskills.io` 的渐进式 Skill、零改码外挂 `domain_packs/` 模板及零三方运行时依赖的薄 Cordis ESM 插件，并配套离线校验门禁。

#### Scenario: SC-DE-05 Skill 规范、插件注册与离线验证
- **AC-09**: 所有 `SKILL.md` description 长度 MUST <= 500 字符、包含必需 frontmatter，且插件包 `plugins/data-expert/` 零三方 npm 运行时依赖并能通过阶段性离线打包与 SHA256 校验。

### Requirement: 零额外依赖兼容 ds_analysis_python 离线环境
系统 SHALL 兼容仅包含 `ds_analysis_python` 锁定依赖集（无 `PyYAML`、`pyarrow`、`chardet`、`docxtpl`）的 Python 离线环境，不得因缺少可选包而阻塞核心接入、门控与渲染流程。

#### Scenario: SC-DE-06 无 PyYAML 下的 Domain 口径校验与编码兜底
- **AC-10**: 当 `yaml`（PyYAML）不可用时，`G2` Gate SHALL 自动使用标准库兜底解析 `metrics.yaml`（或优先读取 `metrics.json`）并准确拦截缺失 `required_filters` 或未定义 `metric_id`；若存在 `metrics.json` 则优先生效。
- **AC-11**: `ingest.py` 在 `chardet` 缺失时 SHALL 尝试 `charset_normalizer` 辅助解码，且在缺少 `PyYAML` 的子进程测试中全链路 E2E 仍能 `PASS`。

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
