/* 综合日语本地学习页。只听 127.0.0.1。 */
const http = require("http");
const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");

const ROOT = __dirname;
const PORT = Number(process.env.PORT) || 4188;
const BOOK = path.resolve(ROOT, "..", "综日1（第三版新批次）教材.pdf");
const VOCAB = path.resolve(ROOT, "..", "综日1（第三版新批次）单词分册 （含修改笔记）.pdf");
const SHEETS = path.join(ROOT, "data", "sheets");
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

function sheetFile(src, page) {
  const pageNo = Number(page);
  if (!Number.isInteger(pageNo) || pageNo < 1 || pageNo > 400) return null;
  if (src === "book") return { pdf: BOOK, index: pageNo - 1, file: path.join(SHEETS, `book-${pageNo}.png`) };
  if (src === "vocab") return { pdf: VOCAB, index: pageNo + 2, file: path.join(SHEETS, `vocab-${pageNo}.png`) };
  return null;
}

function renderSheet(spec) {
  if (fs.existsSync(spec.file) && fs.statSync(spec.file).size > 0) return true;
  fs.mkdirSync(SHEETS, { recursive: true });
  const bin = path.join(ROOT, "tools", "pdfpage");
  const result = spawnSync(bin, [spec.pdf, String(spec.index), spec.file, "1400"], { timeout: 20000 });
  return result.status === 0 && fs.existsSync(spec.file);
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  if (url.pathname === "/api/sheet") {
    const spec = sheetFile(url.searchParams.get("src"), url.searchParams.get("page"));
    if (!spec) {
      send(res, 400, "bad page", "text/plain; charset=utf-8");
      return;
    }
    if (!renderSheet(spec)) {
      send(res, 502, "这一页没有画出来", "text/plain; charset=utf-8");
      return;
    }
    send(res, 200, fs.readFileSync(spec.file), MIME[".png"]);
    return;
  }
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
