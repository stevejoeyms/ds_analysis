import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { fileURLToPath } from "node:url";
import { apply, buildRuntimeEnv, discoverPythonBin } from "../plugins/data-expert/index.js";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
// Checkouts on Windows may use CRLF; the assertion is about structure, not line endings.
const patchText = readFileSync(path.join(root, "plugins/data-expert/cordis.patch.yml"), "utf8").replace(/\r\n/g, "\n");
assert.match(patchText, /^- insert:\n\s+- id: data-expert\n\s+name: '@local\/data-expert'\n\s+config: \{\}/);

let registered;
apply({ tools: { register: (payload) => { registered = payload; } } }, { pythonBin: "override-python", workspaceRoot: root });
assert.equal(registered.name, "data_expert_exec");
assert.equal(typeof registered.execute, "function");
assert.equal("handler" in registered, false);
assert.deepEqual(registered.output.schema, { type: "object" });
assert.match(registered.output.render({}, { ok: true })[0].text, /"ok": true/);

let registrations = 0;
assert.throws(() => apply({ tools: { register: () => { registrations++; throw new Error("host rejects output"); } } }), /host rejects output/);
assert.equal(registrations, 1);
assert.doesNotThrow(() => apply({}));

const customPath = path.join(os.tmpdir(), "harness", "python.exe");
assert.equal(discoverPythonBin({}, { DSH_NODE_EXECUTABLE: path.join(os.tmpdir(), "harness", "dsh.exe") }, "win32"), "python");
assert.equal(discoverPythonBin({ pythonBin: customPath }, {}, "win32"), customPath);
const runtimeEnv = buildRuntimeEnv({ PATH: "existing-path", PYTHONPATH: "existing-python-path" }, "win32");
assert.match(runtimeEnv.PYTHONPATH, /existing-python-path/);
assert.match(runtimeEnv.PATH, /existing-path/);
assert.match(runtimeEnv.PATH, /pywin32_system32/);

// Build and exercise the actual npm archive from a cwd unrelated to this checkout.
const temporary = await mkdtemp(path.join(os.tmpdir(), "data expert installed-"));
try {
  const { execFileSync } = await import("node:child_process");
  execFileSync(process.env.PYTHON || "python", [path.join(root, "scripts/build_plugin_package.py"), "--out-dir", temporary], { cwd: temporary, stdio: "inherit" });
  const { version } = JSON.parse(readFileSync(path.join(root, "plugins/data-expert/package.json")));
  const archive = path.join(temporary, `local-data-expert-${version}.tgz`);
  const extractDir = path.join(temporary, "installed");
  const unrelatedCwd = path.join(temporary, "unrelated working directory");
  await mkdir(extractDir);
  await mkdir(unrelatedCwd);
  await writeFile(path.join(unrelatedCwd, "ba_da_engine.py"), "raise RuntimeError('workspace shadowed engine')");

  execFileSync("npm", ["install", "--offline", "--ignore-scripts", "--prefix", extractDir, archive, "--cache", path.join(temporary, "npm cache")], { cwd: temporary, stdio: "ignore", shell: process.platform === "win32" });
  const installRoot = path.join(extractDir, "node_modules/@local/data-expert");
  const tarballPlugin = await import(pathToFileURL(path.join(installRoot, "index.js")));
  let installedTool;
  const originalCwd = process.cwd();
  process.chdir(unrelatedCwd);
  tarballPlugin.apply({ tools: { register: (tool) => { installedTool = tool; } } }, { pythonBin: process.env.PYTHON || "python" });
  const result = await installedTool.execute({ command: "list-ops" });
  process.chdir(originalCwd);
  assert.equal(result.ok, true, JSON.stringify(result));
  assert.equal(result.operators.length, 8, JSON.stringify(result));
  const packedManifest = JSON.parse(readFileSync(path.join(installRoot, "package-integrity.json"), "utf8"));
  for (const [name, digest] of Object.entries(packedManifest.files)) {
    assert.equal(createHash("sha256").update(readFileSync(path.join(installRoot, name))).digest("hex"), digest, name);
  }
  await assert.rejects(installedTool.execute({ command: "unknown" }), /Invalid data-expert/);
  assert.ok(packedManifest.files["engine/ba_da_engine/cli.py"]);
  assert.ok(packedManifest.files["package.json"]);
  assert.ok(packedManifest.files["README.md"]);
  assert.ok(packedManifest.files["skills/ba-da-delivery/SKILL.md"]);
  assert.ok(packedManifest.files["vendor/yaml/__init__.py"]);
  assert.deepEqual(JSON.parse(readFileSync(path.join(installRoot, "package.json"), "utf8")).dependencies || {}, {});
} finally {
  await rm(temporary, { recursive: true, force: true });
}

const { review } = await import("../plugins/data-expert/index.js");
const calls = [];
const verdict = await review({ forward: { goals: { question: "利润" }, calculation: { results: { E01: {} } } }, report: { title: "收入" }, claims: ["title"], fingerprint: "x" }, async (_, body) => {
  calls.push(body);
  return JSON.stringify(calls.length === 1
    ? { assessment: [{ id: "question", result: "limited", basis: "仅核对利润目标", evidence: [] }] }
    : { checks: [{ id: "title", result: "supported", basis: "依据 E01", evidence: ["E01"] }], coverage: [{ id: "question", result: "limited", basis: "缺利润分解", evidence: [] }] });
});
assert.equal(calls.length, 2);
assert.equal(calls[0].report, undefined);
assert.deepEqual(calls[1].assessment, verdict.assessment);
assert.equal(calls[1].report.title, "收入");
assert.equal(verdict.fingerprint, "x");
