# Tasks

## 1. Plugin and package contract

- [x] 1.1 Convert Cordis patch to required top-level loader array and add fixture assertions for exact id/name/config shape.
- [x] 1.2 Register tool with execute/output and test payload shape plus zero-registration behavior for incompatible contexts.
- [x] 1.3 Add runtime path discovery and prove configured Python/workspace overrides and packaged module paths are honored.

## 2. Offline release artifact

- [x] 2.1 Stage engine, wheel import roots, skills and manifest with an offline repeatable script; test wheel path traversal rejection and required-file presence.
- [x] 2.2 Declare DSH engine range, package README, requirements and version; verify installed npm archive contents and no npm dependencies.
- [x] 2.3 Add isolated installed-artifact smoke that unpacks the actual tgz, uses unrelated cwd and verifies `list-ops` returns eight operators.

## 3. Integration and release evidence

- [x] 3.1 Run targeted tests, package smoke and the project's native gate; record evidence and unavailable Windows/DSH desktop checks in verification.md.
- [x] 3.2 Review threat boundaries and run strict OpenSpec validation before archive.

### Adversarial and boundary matrix

1. Reject malformed/non-array patch instead of silently emitting an invalid loader overlay (contract check).
2. Do not accept legacy handler-only host payloads; assert execute/output schema (contract check).
3. Reject wheel paths escaping vendor staging root (unit test).
4. Invoke CLI from unrelated cwd and with runtime directories containing spaces (installed artifact E2E).
5. Honor explicit workspaceRoot/pythonBin overrides (unit test).
6. Keep absent optional wheels (pyarrow/matplotlib) from preventing core list-ops (installed artifact E2E).

### Independent audit

Scope audit: all findings concern plugin installation and runtime packaging; implementation excludes other packages and meeting workspace. Blast radius is the published package tree and plugin registration only. Blind spots are live DSH UI behavior, actual Harness path layout, and Windows extension loading on this macOS host; these remain explicit E2E limitations.

## Workflow follow-up

- Archive only after targeted tests, package smoke, full gate, independent read-only review and strict validation pass.
- After archive, validate all current and archived specs and commit locally; do not push.

- [ ] 3.3 完成独立 1+1 只读盲审后归档。Windows DSH 与 Excel COM 在目标环境复测。
