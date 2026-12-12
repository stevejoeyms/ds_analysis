# G5 独立复核与有限回退 E2E

在仓库根目录使用 Python 3.13 和已安装的 DSH CLI。安装 requirements.txt 中的依赖。脚本默认使用 macOS 的 DeepSeek Harness.app。其他安装位置请把环境变量 `DSH_BIN` 设为可执行 CLI 的绝对路径。

```sh
python tests/dsh_probe.py
```

脚本使用临时 DSH 目录、回环服务、合成样本和模拟模型，无需真实客户数据或密钥。请允许本机回环连接，保持 Python 断言开启。以整个命令退出码为准，只有 0 表示通过。

## 验收步骤

1. 合成数据只有收入变化，原题问利润。先核对目标、计划和计算结果，再核对报告。两轮均使用独立无工具上下文，第一轮不能看到报告。
2. 依次看到 `pass PASS`、`cached PASS`、`block BLOCK`、`repaired PASS`、`block BLOCK`、`repeat BLOCK`。相同输入复用结果，不再发起两轮审查。
3. 将收入下降夸大为利润下降且归因客户流失时，模拟审查意见要求回退。恢复为证据支持的限定结论后放行。重复同一问题以 `no_progress` 停止。六次调用共 22 份 HTTP 请求。

## 验证边界

已在 macOS、DSH 0.2.2-rc.5 headless 环境通过。在 Windows 内网实际模型上复测偏题、漏答、无据归因和合理假设，核对各 Office 交付格式。此脚本验证复核流程，审查意见为预设值。
