# 数据分析专家

用 Excel 或 CSV 做经营分析、查异常、跨表对账。交付前，助手会对照原问题、计算结果和报告结论再复核一遍。

**可以这样问**  「对比这两个月的退款表。退款率在哪些渠道上升？先对齐统计口径，再列出影响最大的三项，附上计算依据。」

提供表格时请先去掉无关个人信息。数字由本机计算，模型参与分析和复核。证据不足时应标出未知项，复核未完成的报告请按草稿使用。便携包可导出 Excel、HTML 等格式，PDF 需要另装可选依赖。

<details><summary>独立部署、构建和测试</summary>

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

</details>

## 更多文档

| 内容 | 路径 |
| --- | --- |
| 插件配置、技能安装与路径覆盖说明 | [插件说明](plugins/data-expert/README.md) |
| G5 独立复核与有限回退 E2E 用例 | [E2E 用例与待验项](E2E.md) |
