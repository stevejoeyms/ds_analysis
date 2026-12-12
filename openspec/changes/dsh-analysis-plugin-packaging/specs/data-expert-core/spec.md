# Spec Delta

## MODIFIED Requirements

### Requirement: 标准化 Skill、Domain Pack 与薄 Cordis 插件封装
系统 SHALL 提供符合 `agentskills.io` 的渐进式 Skill、零改码外挂 `domain_packs/` 模板及零三方 npm 运行时依赖的薄 Cordis ESM 插件，并配套离线校验门禁。面向 DSH `>=0.2.2-rc.5 <0.3.0` 的安装包 MUST 包含可运行的 Python 引擎、声明的离线依赖与技能文件；工具注册 MUST 使用宿主支持的执行和输出契约。

#### Scenario: SC-DE-05 Skill 规范、插件注册与离线验证
- **WHEN** 检查发布 tgz 中的 Skill 和 `data_expert_exec` 工具
- **THEN** Skill description 长度 MUST <= 500 字符且包含必需 frontmatter，包 MUST 无三方 npm 运行时依赖，并且工具以 `execute` 和 canonical `output` 注册，离线安装包通过 SHA256 校验。

#### Scenario: SC-DE-07 安装包隔离运行
- **WHEN** 将发布 tgz 解包到隔离目录并从无关 cwd 调用 `data_expert_exec list-ops`
- **THEN** 插件 MUST 使用其内置引擎和 Python 依赖并返回 8 个算子；遇到不受支持的 DSH 工具契约 MUST 拒绝注册且不得产生部分工具副作用。
