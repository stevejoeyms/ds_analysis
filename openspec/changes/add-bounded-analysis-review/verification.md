## 2026-12-12 本地验证

- python -m unittest discover -s tests 共 24 项通过。test_review 覆盖全量缺行、明确抽样、过滤缺失、可加分解与均值、方向错误、VIN 与客户粒度、跨范围及同形遮罩、缺失与过期复核、修正恢复、无进展和三轮预算。test_e2e_and_adversarial T7 增加一条 999 元测试交易，实际排除后为 3300 元。T7/T15 经过共享交付校验，选装格式允许明确跳过。
- Node tests/plugin-contract.test.js 离线安装 0.1.4 通过，包含隔离上下文及证据包传递。openspec validate add-bounded-analysis-review --strict 通过。
- PYTHONPATH=. python tests/dsh_probe.py 在本机 DSH 0.2.2-rc.5 隔离 HOME、合成数据、模拟 SSE 模型下实跑。4 次 HTTP 请求，中间两次均为单消息、无工具，第一次不含报告，第二次含报告和前评，成功写回 PASS。无需 todo 工具。存在原生 todo 组件，不保证每个会话启用。
- 复核场景按模拟审查意见验证路由，不能证明真实模型识别所有偏题、无据归因或遗漏。15 次总调用由 Skill 调度。规则副本来自 ds_privacy，不能覆盖任意自由文本。信任本机工作区、用户确认记录及单写者。暂不支持多进程并发写同一 run。
- 待 Windows 真机用实际内网模型跑正常、偏题、遗漏、修正、重复停止，核验隐私回调、原生进度与全部 Office 格式。记录版本和误拦漏拦。未进行 1+1 盲审、完整 Gate、归档、远程描述发布。
