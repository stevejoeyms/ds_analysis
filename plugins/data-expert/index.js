import { execFile } from "node:child_process";
import { promisify } from "node:util";
import path from "node:path";

const execFileAsync = promisify(execFile);

const ALLOWED_SUBCOMMANDS = new Set([
  "init-run",
  "ingest",
  "register-web",
  "list-ops",
  "calc",
  "gate",
  "render",
  "bump-attempt"
]);

/**
 * Invoke ba_da_engine.cli strictly via argument array (shell: false) with PYTHONUTF8=1.
 * Prevents command injection and Windows cp936 stdout garbling.
 */
export async function runEngineCli({ pythonBin = "python", workspaceRoot, command, args = [] }) {
  if (!ALLOWED_SUBCOMMANDS.has(command)) {
    throw new Error(`Disallowed ba_da_engine subcommand: ${command}`);
  }
  const safeArgs = ["-m", "ba_da_engine.cli", command, ...args.map((a) => String(a))];
  try {
    const { stdout } = await execFileAsync(pythonBin, safeArgs, {
      cwd: workspaceRoot,
      shell: false,
      windowsHide: true,
      maxBuffer: 4 * 1024 * 1024,
      env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" }
    });
    return JSON.parse(stdout);
  } catch (err) {
    if (err.stdout) {
      try {
        return JSON.parse(err.stdout);
      } catch {
        // Fall through with structured error
      }
    }
    return {
      ok: false,
      status: "ERROR",
      error_code: "HOST_EXEC_FAILED",
      message: err.message || "Failed to execute ba_da_engine.cli"
    };
  }
}

export function apply(ctx, config = {}) {
  const workspaceRoot = config.workspaceRoot || process.cwd();
  const pythonBin = config.pythonBin || (process.platform === "win32" ? "python" : "python3");
  const ac = new AbortController();

  if (ctx.tools && typeof ctx.tools.register === "function") {
    ctx.tools.register({
      name: "data_expert_exec",
      description: "Execute deterministic BA+DA Python CLI commands (ingest, calc, gate, render) with bounded JSON output.",
      parameters: {
        type: "object",
        required: ["command"],
        properties: {
          command: {
            type: "string",
            enum: Array.from(ALLOWED_SUBCOMMANDS)
          },
          args: {
            type: "array",
            items: { type: "string" }
          }
        }
      },
      handler: async ({ command, args = [] }) => {
        return runEngineCli({ pythonBin, workspaceRoot, command, args });
      }
    });
  }

  ctx.effect(() => {
    return () => {
      ac.abort();
    };
  });
}

export const name = "data-expert";
export const inject = { tools: { required: false } };
