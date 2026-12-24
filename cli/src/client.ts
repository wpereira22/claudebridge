import * as fs from "node:fs";
import * as http from "node:http";
import * as os from "node:os";
import * as path from "node:path";

/** The machine Live runs on. Set CLAUDEBRIDGE_HOST to control another one. */
export const HOST = process.env.CLAUDEBRIDGE_HOST?.trim() || "127.0.0.1";

export interface Reply {
  status: number;
  headers: http.IncomingHttpHeaders;
  body: any;
}

/** The shared key: CLAUDEBRIDGE_KEY first, then a file. Null when there is none. */
export function loadKey(): string | null {
  const fromEnv = process.env.CLAUDEBRIDGE_KEY?.trim();
  if (fromEnv) return fromEnv;
  const file = process.env.CLAUDEBRIDGE_KEY_FILE
    || path.join(os.homedir(), ".claudebridge", "key");
  try {
    return fs.readFileSync(file, "utf8").trim() || null;
  } catch (e: any) {
    if (e.code === "ENOENT" && !process.env.CLAUDEBRIDGE_KEY_FILE) return null;
    throw new Error(`Could not read the key file ${file} (${e.code})`);
  }
}

export function send(
  port: number, route: string,
  opts: { body?: object; key?: string | null; timeout?: number } = {}
): Promise<Reply> {
  const payload = opts.body === undefined ? undefined : JSON.stringify(opts.body);
  const headers: http.OutgoingHttpHeaders = {};
  if (payload !== undefined) {
    headers["Content-Type"] = "application/json";
    headers["Content-Length"] = Buffer.byteLength(payload);
  }
  if (opts.key) headers["Authorization"] = `Bearer ${opts.key}`;

  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        hostname: HOST, port, path: route, headers,
        method: payload === undefined ? "GET" : "POST",
        timeout: opts.timeout ?? 60000,
      },
      (res) => {
        let data = "";
        res.setEncoding("utf8");
        res.on("data", (chunk) => (data += chunk));
        res.on("error", reject);
        res.on("end", () => {
          try { resolve({ status: res.statusCode ?? 0, headers: res.headers, body: JSON.parse(data) }); }
          catch { reject(new Error(`${HOST}:${port} did not answer with JSON`)); }
        });
      }
    );
    req.on("timeout", () => req.destroy(new Error(`${HOST}:${port} did not answer in time`)));
    req.on("error", reject);
    req.end(payload);
  });
}
