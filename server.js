/* 综合日语本地学习页。只听 127.0.0.1。 */
const http = require("http");
const fs = require("fs");
const path = require("path");

const ROOT = __dirname;
const PORT = Number(process.env.PORT) || 4188;
const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
};

function send(res, status, body, type) {
  res.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store" });
  res.end(body);
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  if (url.pathname === "/api/course" || url.pathname === "/api/vocab") {
    const name = url.pathname === "/api/vocab" ? "vocab.json" : "course.json";
    const file = path.join(ROOT, "data", name);
    if (!fs.existsSync(file)) {
      send(res, 503, JSON.stringify({ error: "还没有数据" }), MIME[".json"]);
      return;
    }
    send(res, 200, fs.readFileSync(file), MIME[".json"]);
    return;
  }
  const rel = (url.pathname === "/" ? "index.html" : url.pathname).replace(/^\/+/, "");
  const file = path.resolve(ROOT, rel);
  if (!file.startsWith(ROOT + path.sep) && file !== ROOT) {
    send(res, 403, "forbidden", "text/plain; charset=utf-8");
    return;
  }
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
    send(res, 404, "not found", "text/plain; charset=utf-8");
    return;
  }
  send(res, 200, fs.readFileSync(file), MIME[path.extname(file)] || "application/octet-stream");
});

server.listen(PORT, "127.0.0.1", () => {
  console.log("综合日语已打开：http://127.0.0.1:" + PORT);
});
