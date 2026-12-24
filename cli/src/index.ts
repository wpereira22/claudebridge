#!/usr/bin/env node
import { Bridge, findBridge } from "./discover.js";
import { send } from "./client.js";
import { listResearch, loadResearch } from "./knowledge.js";
import * as fs from "node:fs";
import * as path from "node:path";
import { execFileSync } from "node:child_process";
import * as os from "node:os";

const [,, cmd, ...rest] = process.argv;

function die(msg: string): never {
  process.stderr.write(JSON.stringify({ error: msg }) + "\n");
  process.exit(1);
}

let bridge: Bridge | undefined;

/** Call the bridge. With a body it is a POST, without one a GET. */
async function call(route: string, body?: object): Promise<any> {
  bridge ??= await findBridge();
  return (await send(bridge.port, route, { body, key: bridge.key })).body;
}

function out(data: any): void {
  process.stdout.write(JSON.stringify(data, null, 2) + "\n");
  // The bridge reports failures inside the reply, so pass them on to the shell.
  if (data && typeof data === "object" && data.error) process.exitCode = 1;
}

async function main() {
  switch (cmd) {

    case "get": {
      const [p] = rest;
      if (!p) die("cb get <path>");
      let result = await call(`/lom?path=${encodeURIComponent(p)}`);
      if (result && "value" in result) result = result.value;
      out(result);
      break;
    }

    case "set": {
      const [p, rawValue] = rest;
      if (!p || rawValue === undefined) die("cb set <path> <value>");
      let value: any;
      try { value = JSON.parse(rawValue); } catch { value = rawValue; }
      out(await call("/lom", { path: p, value }));
      break;
    }

    case "schema": {
      const [p] = rest;
      out(await call(`/lom/schema?path=${encodeURIComponent(p ?? "song")}`));
      break;
    }

    case "snapshot": {
      out(await call("/snapshot"));
      break;
    }

    case "call": {
      const [route, rawBody] = rest;
      if (!route) die("cb call <route> [json]");
      const name = route.replace(/^\/+/, "");
      out(rawBody
        ? await call(`/${name}`, JSON.parse(rawBody))
        : await call(`/${name}`));
      break;
    }

    // ── research ──────────────────────────────────────────────────────────────
    // Fetches YouTube transcripts for a query and writes to knowledge base.
    // An agent can read these files for production context.
    case "research": {
      const freshIdx = rest.indexOf("--fresh");
      const force = freshIdx !== -1;
      const queryParts = rest.filter((_, i) => i !== freshIdx);
      const query = queryParts.join(" ");
      if (!query) die("cb research <query> [--fresh]");

      const { saveResearch } = await import("./knowledge.js");

      if (!force) {
        const cached = loadResearch(query);
        if (cached) { process.stdout.write(cached + "\n"); break; }
      }

      process.stderr.write(`Fetching transcripts for "${query}"...\n`);

      // Search and download subtitles via yt-dlp
      const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "cb-research-"));
      try {
        execFileSync("yt-dlp", [
          `ytsearch4:${query} music production tutorial`,
          "--write-auto-sub", "--sub-format", "vtt",
          "--skip-download", "--no-playlist", "--quiet",
          "-o", path.join(tmpDir, "%(title)s.%(ext)s"),
        ], { timeout: 60000 });

        const vttFiles = fs.readdirSync(tmpDir).filter(f => f.endsWith(".vtt"));
        if (!vttFiles.length) die("No transcripts found");

        const transcripts = vttFiles.map(f => {
          const title = path.basename(f, ".vtt");
          const raw = fs.readFileSync(path.join(tmpDir, f), "utf8");
          const lines = [...new Set(
            raw.split("\n")
              .filter(l => !l.match(/^\d{2}:\d{2}/) && !l.match(/^WEBVTT/) && l.trim())
              .map(l => l.replace(/<[^>]+>/g, "").trim())
              .filter(Boolean)
          )];
          return `### ${title}\n${lines.join(" ")}`;
        }).join("\n\n---\n\n");

        // Write raw transcripts to knowledge base — Claude summarizes on read
        const output = `# Transcripts: ${query}\n\n${transcripts}`;
        saveResearch(query, output);
        process.stdout.write(output + "\n");
        process.stderr.write(`Saved to knowledge base.\n`);
      } finally {
        fs.rmSync(tmpDir, { recursive: true, force: true });
      }
      break;
    }

    // ── knowledge ─────────────────────────────────────────────────────────────
    case "knowledge": {
      const sub = rest[0];
      const topic = rest.slice(1).join(" ");
      if (sub === "list") {
        out({ research: listResearch().map(f => f.replace(".md", "")) });
      } else if (sub === "show" && topic) {
        const content = loadResearch(topic);
        if (!content) die(`No research found for "${topic}"`);
        process.stdout.write(content + "\n");
      } else {
        die("cb knowledge list\ncb knowledge show <topic>");
      }
      break;
    }

    default:
      die(`Unknown command: ${cmd}\nCommands: get | set | schema | snapshot | call | research | knowledge`);
  }
}

main().catch((e) => {
  process.stderr.write(JSON.stringify({ error: e.message }) + "\n");
  process.exit(1);
});
