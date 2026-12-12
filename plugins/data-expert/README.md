# `@local/data-expert`

DSH Cordis plugin for the deterministic BA+DA engine. Supported host range: DSH `>=0.2.2-rc.5 <0.3.0`.

## Offline release

From the repository root, run:

```sh
python3 scripts/build_plugin_package.py --out-dir dist
```

The resulting tgz contains the Python engine, its domain/contracts/assets, both BA+DA skills, and the checked-in Windows wheels for PyYAML, chardet, docxtpl, Jinja2, MarkupSafe, python-docx, lxml, pywin32 and typing_extensions. The plugin adds its packaged engine and `vendor/` directory to `PYTHONPATH`. Core pandas, numpy and openpyxl remain Harness Python prerequisites; pyarrow and matplotlib are optional and are not bundled. No npm runtime dependencies or online installation are required.

Install the tgz with DSH's normal plugin command. To install the included skills, copy `skills/ba-da-delivery` and `skills/ba-da-orchestrator` into `%USERPROFILE%\.dsh\skills\` (the `package-integrity.json` records the included skill and wheel versions and file hashes). `workspaceRoot` and `pythonBin` plugin configuration override the host cwd and discovered Harness Python.

Python selection uses `DSH_NODE_EXECUTABLE` when set, otherwise the Node executable, and prefers the adjacent DSH primary runtime Python before falling back to `python` on Windows or `python3` elsewhere. On Windows, pywin32 paths are included so `win32com.client` can import; Excel COM recalculation still requires installed Microsoft Excel.
