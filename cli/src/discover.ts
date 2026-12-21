import * as fs from "node:fs";
import * as http from "node:http";

const PORT_CACHE = "/tmp/ableton_port";
const PORT_RANGE = Array.from({ length: 11 }, (_, i) => 8766 + i);

async function probe(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(
      { hostname: "localhost", port, path: "/status", timeout: 2000 },
      (res) => { resolve(res.statusCode === 200); res.resume(); }
    );
    req.on("error", () => resolve(false));
    req.on("timeout", () => { req.destroy(); resolve(false); });
  });
}

export async function discoverPort(): Promise<number> {
  // Try cached port first
  try {
    const cached = parseInt(fs.readFileSync(PORT_CACHE, "utf8").trim(), 10);
    if (await probe(cached)) return cached;
  } catch (e: any) {
    // Cache miss or corrupted, will scan below
  }

  // Scan range
  for (const port of PORT_RANGE) {
    if (await probe(port)) {
      fs.writeFileSync(PORT_CACHE, String(port));
      return port;
    }
  }
  throw new Error("ClaudeBridge not found. Is Ableton Live running?");
}
