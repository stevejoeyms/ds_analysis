# Proposal

T2 企业内网可信离线环境；可观测结果：DSH 安装的 tgz 能注册工具并在任意宿主 cwd 执行 list-ops；Out of Scope：DSH UI 自动化、真实 Excel COM 回归及可选图表依赖。

## Why

The current DSH plugin patch and tool API no longer match DSH 0.2.2, while the published package omits its Python engine and skills. Users therefore cannot install or run the plugin from a packed artifact.

## What Changes

- Update the loader patch and tool registration contract for DSH 0.2.2.
- Add a deterministic offline release staging script that includes engine, Windows wheel libraries and skills in the tgz.
- Resolve the packaged engine and Harness Python at runtime, document requirements, and version the package for the supported DSH range.
- Verify the actual packed artifact from an unrelated working directory.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `data-expert-core`: define installable, relocatable DSH package behavior.

## Impact

Affected: Cordis plugin, package metadata, release script, package README, packaging smoke checks and the existing plugin contract specification. No npm runtime dependency is added.
