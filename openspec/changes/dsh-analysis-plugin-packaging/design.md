# Design

## Context

See proposal.md. The repository owns the engine and `.dsh/skills`; npm's package boundary is `plugins/data-expert`.

## Goals / Non-Goals

**Goals:** Make the staged npm artifact self-contained for its declared Windows Python runtime, allow workspace cwd overrides, and fail before registration when the host API is incompatible.

**Non-Goals:** Provisioning DSH itself, arbitrary Python package installation, or shipping optional pyarrow/matplotlib.

## Decisions

- A repository Python staging script assembles one temporary package tree from tracked source, checked-in Windows wheels, and skills; Python `zipfile` extracts wheel import roots without running installers or network access. The staged tree is the only release input and npm metadata is its package authority.
- Runtime module resolution uses the plugin directory plus its `vendor` folder in `PYTHONPATH`; the workspace cwd remains configurable and defaults to the host cwd. Python selection prefers the documented DSH bundled runtime adjacent to `DSH_NODE_EXECUTABLE`, then the platform default.
- Tool registration uses only DSH's `execute` and `output` fields. If registration is unavailable, plugin setup skips the optional tool; if registration throws for an incompatible host, no fallback legacy handler is attempted.
- Skills ship under the package's `skills/` with a manifest. The package README documents explicit copying into the DSH skill directory because `plugin add` does not install skills.

## Risks / Trade-offs

- Windows wheels contain platform-specific binaries and are not executable on macOS → validate archive composition on the build host and run packaged CLI smoke on the compatible target runtime when available.
- An installed Harness can change its Python path → keep `pythonBin` override and platform fallback; expose selected executable in the smoke evidence.
- DSH UI and live tool invocation are unavailable in this repository check environment → verify patch schema and registration payload structurally, and leave desktop E2E explicitly unverified.

## Migration Plan

Publish version 0.1.3 as a new tgz; retain configurable `workspaceRoot`/`pythonBin`. Existing installations remain untouched. Roll back by reinstalling the prior package; no user data migration is involved.
