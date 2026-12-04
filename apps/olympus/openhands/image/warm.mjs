// Download the exact Python backend and automation service the installed
// Agent Canvas release starts, into the image's uv cache.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const pkg = "/opt/openhands/npm/lib/node_modules/@openhands/agent-canvas";
const { buildAgentServerCommand } = await import(pathToFileURL(`${pkg}/scripts/dev-safe.mjs`).href);
const args = buildAgentServerCommand().args;
const at = args.indexOf("agent-server");
if (at < 0) throw new Error("Unexpected agent-server command layout");

const run = (cmd) => execFileSync("uvx", cmd, { stdio: "inherit", timeout: 900_000 });
run([...args.slice(0, at), "python", "-c", "import openhands.agent_server"]);

const defaults = JSON.parse(readFileSync(`${pkg}/config/defaults.json`, "utf8"));
const automation = defaults.versions.automation;
run(["--from", `openhands-automation==${automation}`, "python", "-c", "import openhands.automation.app"]);
console.log(`Warmed agent-server ${defaults.versions.agentServer} and automation ${automation}`);
