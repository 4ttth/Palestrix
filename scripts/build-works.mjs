// Static demo of PalestrIX for works.ssecka.tech: `node scripts/build-works.mjs` -> ./out (basePath /p/palestrix).
// Runs `next build` with WORKS_EXPORT=1 (see next.config.ts), then copies the demo's local images into out/demo.
import { spawnSync } from "node:child_process";
import { cpSync, mkdirSync, rmSync } from "node:fs";

rmSync("out", { recursive: true, force: true });
const r = spawnSync("npx", ["next", "build"], { stdio: "inherit", shell: true, env: { ...process.env, WORKS_EXPORT: "1", NEXT_PUBLIC_DEMO: "1", NEXT_PUBLIC_BASE_PATH: "/p/palestrix" } });
if (r.status) process.exit(r.status);
mkdirSync("out/demo", { recursive: true });
cpSync("lib/demo/assets", "out/demo", { recursive: true });
console.log("out/ ready for works.ssecka.tech (/p/palestrix)");
