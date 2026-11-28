import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const home = dirname(fileURLToPath(import.meta.url));
process.chdir(home);
mkdirSync("dist/public", { recursive: true });
execFileSync(process.execPath, [
  join("node_modules", "@tailwindcss", "cli", "dist", "index.mjs"),
  "-i", "tailwind.css", "-o", "dist/public/tailwind.css", "--minify",
], { stdio: "inherit" });
for (const asset of ["index.html", "demo.js", "bolo-bhai-icon.png"]) {
  cpSync(asset, join("dist/public", asset));
}
if (process.argv.includes("--static")) process.exit(0);

mkdirSync("dist/server", { recursive: true });
mkdirSync("dist/.openai", { recursive: true });
const assets = {
  "/": { type: "text/html; charset=UTF-8", body: readFileSync("index.html", "utf8") },
  "/tailwind.css": { type: "text/css; charset=UTF-8", body: readFileSync("dist/public/tailwind.css", "utf8") },
  "/demo.js": { type: "text/javascript; charset=UTF-8", body: readFileSync("demo.js", "utf8") },
  "/bolo-bhai-icon.png": { type: "image/png", base64: readFileSync("bolo-bhai-icon.png", "base64") },
};
writeFileSync(
  "dist/server/index.js",
  "const SITE_ASSETS = " + JSON.stringify(assets) + ";\n" + readFileSync("worker.mjs", "utf8"),
);
cpSync(".openai/hosting.json", "dist/.openai/hosting.json");
