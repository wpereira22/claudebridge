import { HOST, loadKey, Reply, send } from "./client.js";

// The tests set another first port, so they can never reach a Live that is open.
const FIRST_PORT = Number(process.env.CLAUDEBRIDGE_FIRST_PORT) || 8766;
const PORTS = Array.from({ length: 10 }, (_, i) => FIRST_PORT + i);

export interface Bridge {
  port: number;
  key: string | null;
}

/** Look at one port without sending the key: something else may be listening there. */
async function probe(port: number): Promise<"open" | "locked" | "refused" | null> {
  let reply: Reply;
  try { reply = await send(port, "/status", { timeout: 6000 }); }
  catch { return null; }
  const { status, headers, body } = reply;
  if (status === 401 && /realm="ClaudeBridge"/.test(headers["www-authenticate"] ?? "")) return "locked";
  if (status === 403 && /bridge/.test(body?.error ?? "")) return "refused";
  if (status === 200 && body && ("track_count" in body || body.error === "timeout")) return "open";
  return null;
}

/** Find the bridge, and make sure we hold the right key if it wants one. */
export async function findBridge(): Promise<Bridge> {
  const found = await Promise.all(PORTS.map(probe));
  const i = found.findIndex((state) => state !== null);
  if (i === -1) {
    throw new Error(`ClaudeBridge not found on ${HOST}, ports ${PORTS[0]} to ${PORTS[PORTS.length - 1]}. `
      + "Is Live running there with ClaudeBridge chosen as a Control Surface?");
  }
  const port = PORTS[i];
  if (found[i] === "open") return { port, key: null };
  if (found[i] === "refused") {
    throw new Error(`ClaudeBridge on ${HOST}:${port} has no key, so it only answers to its own machine.`);
  }

  const key = loadKey();
  if (!key) {
    throw new Error(`ClaudeBridge on ${HOST}:${port} needs a key. `
      + "Put it in ~/.claudebridge/key or in CLAUDEBRIDGE_KEY.");
  }
  const check = await send(port, "/status", { key });
  if (check.status === 401) throw new Error(`ClaudeBridge on ${HOST}:${port} did not accept the key.`);
  return { port, key };
}
