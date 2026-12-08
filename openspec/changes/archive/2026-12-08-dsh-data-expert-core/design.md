# Design: DSH 通用 BA+DA 数据分析专家体系

## 1. 威胁模型与运行边界
- **档位**：`T2 企业内网可信离线环境`（Windows x64 物理断网，受 `dsh-sandbox-windows-acl` 写隔离约束）。
- **信任边界**：用户输入与 `domain_packs/` 为可信配置；`workspace/landing/` 下的网页抓取物与本地数据文件视为**纯数据载荷**，HTML 渲染必须转义，禁止将单元格内容当作指令执行。

## 2. 四层架构与权威归属（SSOT）
1. **Skill 方法论层（`.dsh/skills/`）**：
   - `ba-da-orchestrator`：负责 S0–S5 状态机路由（快查 / 标准分析 / 深度诊断 / 受控探索）、方法选择与 5 段式歧义澄清；`description` <= 500 字符适配 DSH。
   - `ba-da-delivery`：负责金字塔结论表达与按需交付选择。
2. **领域语义层（`domain_packs/<domain>/`）**：
   - **SSOT**：`metrics.yaml`（OneData 原子/派生/复合口径与过滤规则）、`glossary.md`、`templates/`。新增业务域零改码接入。
3. **确定性 Python 引擎（`ba_da_engine/`）—— 唯一计算与校验权威**：
   - `ingest.py`：唯一数据入口。自动探测 `utf-8-sig`/`gb18030`/`gbk`/`utf-16`，对 `source_meta.json` 路径做 `realpath` 边界断言（严禁逃逸 `workspace/landing/`），首遍 `dtype=str` 锁前导零与长 ID，处理 Excel 合并单元格/表头定位/合计行剥离与公式空缓存告警，输出不可变规范表（Parquet 或 CSV/JSONL 回退）+ `profile.json`（样本字段显式标记为不可信数据载荷）。
   - `ops/`：通用算子 `M01–M08`（周期同比与半月对齐、帕累托正负双栏、PVM/Mix-Rate 守恒分解、差异守恒下钻、未缩放 `MAD`/IQR 异常、漏斗、整数分+`NaN`隔离+重复键分流对账、EDA 画像）+ **受控自定义槽位**（仅加载 `ops/custom/` 显式注册的只读算子，严禁对未审计文本执行 `exec`/`eval`）。
   - `gates.py`：唯一 Gate 权威（G1 接入 / G2 契约冻结含 `metrics.yaml` 口径一致性校验 / G3 计算审计 / G4 交付一致性），输出三态 `PASS`/`WARN`/`BLOCK` 并签发 `gates_state.json`；**禁止仅靠 Prompt 或易受 Windows `spawn EPERM` (Bug #9177) 影响的外部 Shell Hook 执行门控**。
   - `renderers/`：唯一报告派生层。入口 **Fail-Closed** 校验 `gates_state.json`（G1–G4 非 `BLOCK`）与 `report_bundle.json` SHA256 一致性；对不可信数据单元格执行 HTML 转义与 Excel 公式前缀（`=`/`+`/`-`/`@`）转义；Excel 重算采用 `Excel COM DispatchEx -> LibreOffice CLI -> Audit_Values 降级页` 三级探针。
4. **薄 Cordis 插件层（`plugins/data-expert/`）**：
   - 零三方 npm 运行时依赖纯 ESM Host，注册 `ctx.skills` 与强 Schema 工具，调用 Python 引擎必须采用参数数组直调（`execFile`、`shell: false`、`PYTHONUTF8=1`），提供离线打包（`minimumReleaseAge: 0`、无空格路径）与 SHA256 校验。

## 3. 核心不变量与状态恢复
- **I1 只读源数据**：`workspace/landing/` 只读，所有清洗产物落盘 `workspace/runs/<run_id>/`。
- **I2 有界上下文**：CLI stdout 仅输出紧凑 JSON（样本 <= 20 行，分组 Top20 + `**OTHER**`），任何异常/BLOCK 均输出合法 JSON 并返回非零退出码。
- **I3 算术与血缘守恒**：严禁 LLM 心算；对账金额转整数分 `int64`，满足 `原表总金额 == 已匹配 + 未匹配`；每条核心结论绑定 `evidence_id` 与源文件 SHA256。
- **I4 写后故障与回退**：阶段回退必须递增 `attempt_id`（隔离下游旧产物防脏读）；落盘采用临时文件写入后替换（Windows 下带短暂重试）；G4 BLOCK 禁止写入正式发布目录。
- **I5 离线依赖兼容**：核心引擎仅依赖 `pandas`/`numpy`/`openpyxl`/`pyyaml` + 标准库；`matplotlib`/`docxtpl`/`python-pptx`/`pyarrow`/`chardet` 未装时提供明确降级或离线 wheel 安装包。
