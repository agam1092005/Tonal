import { copyFileSync, mkdirSync, rmSync } from "node:fs";
import { build, context } from "esbuild";

const isWatch = process.argv.includes("--watch");

rmSync("dist", { recursive: true, force: true });
mkdirSync("dist", { recursive: true });

const copyStatic = () => {
  copyFileSync("manifest.json", "dist/manifest.json");
  copyFileSync("src/extension.css", "dist/extension.css");
  copyFileSync("src/popup.html", "dist/popup.html");
  copyFileSync("src/options.html", "dist/options.html");
  copyFileSync("src/offscreen.html", "dist/offscreen.html");
};

const options = {
  entryPoints: [
    "src/popup.tsx",
    "src/options.tsx",
    "src/background.ts",
    "src/content.ts",
    "src/offscreen.ts",
  ],
  bundle: true,
  minify: true,
  outdir: "dist",
  format: "iife",
  platform: "browser",
  target: ["chrome114"],
  define: {
    "process.env.NODE_ENV": '"production"',
  },
};

if (isWatch) {
  copyStatic();
  const ctx = await context(options);
  await ctx.watch();
  console.log("Watching extension build...");
} else {
  await build(options);
  copyStatic();
  console.log("Extension built cleanly into dist/ with esbuild.");
}
