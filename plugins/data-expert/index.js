import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const run = promisify(execFile);
const root = fileURLToPath(new URL(".", import.meta.url));
const commands = ["init-run", "ingest", "register-web", "list-ops", "calc", "gate", "render", "bump-attempt"];

export function discoverPythonBin(config = {}, env = process.env, platform = process.platform) {
  if (config.pythonBin) return config.pythonBin;
  const host = path.dirname(env.DSH_NODE_EXECUTABLE || process.execPath);
  const python = path.join(host, "resources/runtime/primary-runtime/dependencies/python/python.exe");
  if (existsSync(python)) return python;
  return platform === "win32" ? "python" : "python3";
}

export function buildRuntimeEnv(env = process.env, platform = process.platform) {
  // Keep writable workspace and read-only engine resolution independent.
  const engine = existsSync(path.join(root, "engine")) ? path.join(root, "engine") : path.resolve(root, "../..");
  const paths = [engine];
  const child = { ...env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", PYTHONSAFEPATH: "1" };
  if (platform === "win32") {
    const vendor = path.join(root, "vendor");
    for (const sub of [".", "win32", "win32/lib", "Pythonwin", "pywin32_system32"]) paths.push(path.join(vendor, sub));
    child.PATH = [path.join(vendor, "pywin32_system32"), env.PATH].filter(Boolean).join(path.delimiter);
  }
  child.PYTHONPATH = [...paths, env.PYTHONPATH].filter(Boolean).join(path.delimiter);
  return child;
}

export async function runEngineCli({ pythonBin = discoverPythonBin(), workspaceRoot, command, args = [] }) {
  if (!commands.includes(command) || !Array.isArray(args) || args.some(arg => typeof arg !== "string")) {
    throw new TypeError("Invalid data-expert command or arguments");
  }
  try {
    const result = await run(pythonBin, ["-m", "ba_da_engine.cli", command, ...args], {
      shell: false, cwd: workspaceRoot, windowsHide: true, maxBuffer: 4 * 1024 * 1024,
      env: buildRuntimeEnv()
    });
    return JSON.parse(result.stdout);
  } catch (error) {
    if (error.stdout) {
      try {
        const response = JSON.parse(error.stdout);
        if (response?.ok === false) return response;
      } catch {
        // Keep diagnostics bounded and avoid forwarding command arguments.
      }
    }
    return { ok: false, status: "ERROR", error_code: "HOST_EXEC_FAILED",
      message: "Cannot run ba_da_engine.cli. Check pythonBin, workspaceRoot and Python dependencies.",
      cause: error.code ?? "INVALID_OUTPUT" };
  }
}

export function apply(ctx, config = {}) {
  if (typeof ctx.tools?.register !== "function") return;
  const pythonBin = discoverPythonBin(config);
  const workspaceRoot = config.workspaceRoot || process.cwd();
  ctx.tools.register({
    name: "data_expert_exec",
    description: "Run a deterministic BA+DA command in the configured workspace.",
    parameters: {
      type: "object", required: ["command"],
      properties: { command: { type: "string", enum: [...commands] }, args: { type: "array", items: { type: "string" } } }
    },
    execute: ({ command, args }) => runEngineCli({ pythonBin, workspaceRoot, command, args }),
    output: {
      schema: { type: "object" },
      render: (_args, result) => [{ type: "text", text: JSON.stringify(result, null, 2) }]
    }
  });
}

export const name = "data-expert";
export const inject = { tools: { required: false } };
