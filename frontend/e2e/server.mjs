// Starts the tracker for end-to-end tests: fresh copy of the synthetic demo
// database (scripts/e2e_setup.py), review enabled, built frontend served by
// FastAPI on port 8123. Python is taken from $PYTHON, else "python".
import { spawn, spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const backend = resolve(root, "backend");
const python = process.env.PYTHON || "python";
const setup = spawnSync(python, ["scripts/e2e_setup.py"], { cwd: backend, stdio: "inherit" });
if (setup.status !== 0) process.exit(setup.status ?? 1);
const env = {
  ...process.env,
  SUPERYOU_DB: resolve(root, "data", "e2e", "e2e.db"),
  SUPERYOU_ACCURACY_SAMPLE: resolve(root, "data", "e2e", "gold.csv"),
  SUPERYOU_READ_ONLY_DEMO: "0",
};
const server = spawn(python, ["-m", "uvicorn", "app.api:app", "--host", "127.0.0.1", "--port", "8123"], { cwd: backend, env, stdio: "inherit" });
for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => server.kill(sig));
server.on("exit", (code) => process.exit(code ?? 0));
