/**
 * scripts/build_cf_assets.mjs
 * Zero-dependency Node script that stages frontend/ + games/* catalog JSON into dist/
 * for Cloudflare Workers Builds (matches Aether Archive / Aether Chronicle pattern).
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR = path.resolve(__dirname, "..");
const FRONTEND_DIR = path.join(ROOT_DIR, "frontend");
const GAMES_DIR = path.join(ROOT_DIR, "games");
const DIST_DIR = path.join(ROOT_DIR, "dist");

const MAX_FILES = 20_000;
const MAX_FILE_BYTES = 25 * 1024 * 1024;
const CATALOG_KEYS = ["characters", "motives", "arcs", "banners"];

if (!fs.existsSync(FRONTEND_DIR)) {
  console.error(`ERROR: Frontend directory not found: ${FRONTEND_DIR}`);
  process.exit(1);
}

fs.rmSync(DIST_DIR, { recursive: true, force: true });
fs.mkdirSync(DIST_DIR, { recursive: true });

let files = 0;
let skipped = 0;
let totalBytes = 0;

function copyTree(srcDir, dstDir) {
  for (const entry of fs.readdirSync(srcDir, { withFileTypes: true })) {
    const src = path.join(srcDir, entry.name);
    const dst = path.join(dstDir, entry.name);
    if (entry.isDirectory()) {
      copyTree(src, dst);
      continue;
    }
    if (!entry.isFile()) continue;
    const stat = fs.statSync(src);
    if (stat.size === 0 || entry.name.toLowerCase() === "readme.txt") {
      skipped++;
      continue;
    }
    if (stat.size > MAX_FILE_BYTES) {
      throw new Error(`Asset exceeds Cloudflare 25 MiB limit: ${src}`);
    }
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.copyFileSync(src, dst);
    files++;
    totalBytes += stat.size;
  }
}

copyTree(FRONTEND_DIR, DIST_DIR);

let catalogs = 0;
if (fs.existsSync(GAMES_DIR)) {
  const catDir = path.join(DIST_DIR, "catalog");
  fs.mkdirSync(catDir, { recursive: true });
  for (const entry of fs.readdirSync(GAMES_DIR, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    if (!entry.isDirectory()) continue;
    const gameDir = path.join(GAMES_DIR, entry.name);
    if (!fs.existsSync(path.join(gameDir, "game.json"))) continue;
    const out = { game_id: entry.name };
    for (const key of CATALOG_KEYS) {
      const fpath = path.join(gameDir, `${key}.json`);
      if (fs.existsSync(fpath)) {
        out[key] = JSON.parse(fs.readFileSync(fpath, "utf8"));
      }
    }
    const buf = Buffer.from(JSON.stringify(out), "utf8");
    if (buf.length > MAX_FILE_BYTES) {
      throw new Error(`Catalog exceeds 25 MiB limit: ${entry.name}`);
    }
    fs.writeFileSync(path.join(catDir, `${entry.name}.json`), buf);
    catalogs++;
    files++;
    totalBytes += buf.length;
  }
}

if (files > MAX_FILES) {
  throw new Error(`Asset count ${files} exceeds Cloudflare ${MAX_FILES} limit.`);
}

console.log(
  JSON.stringify(
    {
      mode: "build",
      files,
      skipped,
      catalogs,
      total_mb: Number((totalBytes / (1024 * 1024)).toFixed(2)),
      dist_dir: DIST_DIR,
    },
    null,
    2
  )
);
