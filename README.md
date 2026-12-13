# DSH Data Expert（`dsh-data-expert`）

面向 **Windows 企业内网离线环境** 的 BA + DA 数据分析插件：把“提问题 → 核对口径 → 确定性算数 → 质量门禁 → 报告复核”串成一套可审计、可复现的工作流，减少大模型直接算错数或瞎编结论的风险。

---

## 它解决什么问题？

- **不让模型直接心算**：所有指标计算、同比/环比、帕累托、PVM 归因、异常检测与对账，全部交给确定性 Python 引擎计算，保留 SHA256 数据血缘。
- **强制 5 道质量门禁（G1–G5）**：从样本覆盖（G1）、口径与筛选规则（G2）、执行验算（G3）、报告数字绑定（G4）到独立双上下文复核（G5），每一步可追溯。
- **防隐私外泄**：取数前强制聚合或选列，剥离无关姓名、手机号、证件和地址；支持单文件全内联 HTML（ECharts）、Excel 活公式、Markdown、Word、PPT 等离线交付物。
- **支持接 `ds_playwright`**：可将浏览器采集落盘的数据（`source_meta.json`）直接注册进分析任务。

---

## 核心结构

| 目录 | 作用 |
| --- | --- |
| `.dsh/skills/` | 标准化数据分析方法论 Skill（探数、分析、验数、对账） |
| `domain_packs/` | 纯文件化的企业指标库（`metrics.yaml`）与业务术语表（`glossary.md`） |
| `ba_da_engine/` | 确定性 Python 引擎（编码/Excel 稳健读取、`M01–M08` 算子、G1–G5 门禁、离线渲染器） |
| `plugins/data-expert/` | DSH Cordis 插件层（零三方 npm 运行时依赖，通过 `execFile` 安全调用 Python 引擎） |

---

## 快速上手

### 1. Windows 离线打包与安装

1. 在**联网机器**下载 Windows x64 离线 wheel：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\download_offline_wheels.ps1
   ```
2. 将整个目录拷贝到**无空格路径**（如 `C:\dsh-data-expert`），在内网机执行安装：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\Install-Windows-Offline.ps1
   ```

### 2. 构建 DSH 插件包（`.tgz`）

> 请勿直接在子目录运行 `npm pack`，否则会漏掉 Python 引擎与离线依赖。

```bash
python scripts/build_plugin_package.py
```

### 3. 运行门禁与回归测试

```bash
python3 scripts/run_gate.py
```

---

## 更多文档

| 内容 | 路径 |
| --- | --- |
| 插件配置、技能安装与路径覆盖说明 | [插件说明](plugins/data-expert/README.md) |
| G5 独立复核与有限回退 E2E 用例 | [E2E 用例与待验项](E2E.md) |
