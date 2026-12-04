// Agent Canvas listens on loopback, where it enforces its Host and Origin
// checks. This forwarder is the pod's only listening port. It passes each
// request through unchanged except for Host, which it sets to the public name,
// so Canvas sees the same request the browser sent to openhands.jacob-neel.dev.
// The network policy lets only Authentik's proxy reach it.
import http from "node:http";
import net from "node:net";

const LISTEN_PORT = Number(process.env.OH_FORWARD_PORT ?? 8080);
const TARGET_PORT = Number(process.env.OH_CANVAS_PORT ?? 3000);
const PUBLIC_HOST = process.env.OH_PUBLIC_HOST;
if (!PUBLIC_HOST) throw new Error("OH_PUBLIC_HOST is required");

function headersFor(req) {
  const headers = { ...req.headers, host: PUBLIC_HOST };
  return headers;
}

const server = http.createServer((req, res) => {
  const upstream = http.request(
    { host: "127.0.0.1", port: TARGET_PORT, method: req.method, path: req.url, headers: headersFor(req) },
    (reply) => {
      res.writeHead(reply.statusCode ?? 502, reply.rawHeaders);
      reply.pipe(res);
    },
  );
  upstream.on("error", () => {
    if (!res.headersSent) res.writeHead(502, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Agent Canvas is not ready");
  });
  req.pipe(upstream);
});

server.on("upgrade", (req, socket, head) => {
  const upstream = net.connect(TARGET_PORT, "127.0.0.1", () => {
    const lines = [`${req.method} ${req.url} HTTP/${req.httpVersion}`];
    for (const [name, value] of Object.entries(headersFor(req))) {
      for (const v of Array.isArray(value) ? value : [value]) lines.push(`${name}: ${v}`);
    }
    upstream.write(lines.join("\r\n") + "\r\n\r\n");
    if (head?.length) upstream.write(head);
    upstream.pipe(socket);
    socket.pipe(upstream);
  });
  const close = () => { upstream.destroy(); socket.destroy(); };
  upstream.on("error", close);
  socket.on("error", close);
});

server.headersTimeout = 60_000;
server.requestTimeout = 0; // long-lived event streams
server.listen(LISTEN_PORT, "0.0.0.0", () => {
  console.log(`[forwarder] :${LISTEN_PORT} -> 127.0.0.1:${TARGET_PORT} as ${PUBLIC_HOST}`);
});
