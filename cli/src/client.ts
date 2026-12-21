import * as http from "node:http";

function request(options: http.RequestOptions, body?: string): Promise<any> {
  return new Promise((resolve, reject) => {
    const req = http.request(options, (res) => {
      let data = "";
      res.on("data", (chunk) => (data += chunk));
      res.on("end", () => {
        try { resolve(JSON.parse(data)); }
        catch { reject(new Error(`Invalid JSON: ${data}`)); }
      });
    });
    req.on("error", reject);
    if (body) req.write(body);
    req.end();
  });
}

export function get(port: number, path: string): Promise<any> {
  return request({ hostname: "localhost", port, path, method: "GET" });
}

export function post(port: number, path: string, body: object): Promise<any> {
  const payload = JSON.stringify(body);
  return request(
    {
      hostname: "localhost", port, path, method: "POST",
      headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(payload) }
    },
    payload
  );
}
