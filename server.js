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
function audioDir() {
  let dir = path.join(ROOT, "mp3");
  for (let i = 0; i < 4; i += 1) {
    if (fs.existsSync(path.join(dir, "正文"))) return dir;
    const nested = path.join(dir, "综合日语第一册第三版MP3");
    if (!fs.existsSync(nested)) break;
    dir = nested;
  }
  return path.join(ROOT, "mp3");
}
const AUDIO = audioDir();
const BOOK_AUDIO = {
  "4-2": "4-2课文音频.mp3",
  "4-3": "4-3课文音频.mp3",
  "10-3": "10-3课文音频.mp3",
  "11-1": "11-1课文音频.mp3",
};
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

function loadOcr(file) {
  if (!fs.existsSync(file)) return [];
  try {
    const data = JSON.parse(fs.readFileSync(file, "utf8"));
    return Array.isArray(data) ? data : [];
  } catch (error) {
    return [];
  }
}

function placeLines(items, clip) {
  const lines = [];
  for (const item of items) {
    const text = String(item.t || "").replace(/\s+/g, " ").trim();
    const x = Number(item.x);
    const y = Number(item.y);
    const w = Number(item.w);
    const h = Number(item.h);
    if (!text || ![x, y, w, h].every(Number.isFinite) || w <= 0 || h <= 0) continue;
    const top = clip.t + (1 - y - h) * clip.h;
    lines.push({
      text,
      l: clip.l + x * clip.w,
      t: top,
      w: w * clip.w,
      h: h * clip.h,
    });
  }
  return lines;
}

function sheetLines(src, page) {
  const pageNo = Number(page);
  if (!Number.isInteger(pageNo) || pageNo < 1 || pageNo > 400) return null;
  const ocr = path.join(ROOT, "data", "ocr");
  let lines = [];
  if (src === "book") {
    lines = placeLines(loadOcr(path.join(ocr, `book-${pageNo}-body.json`)), { l: 0.06, t: 0.08, w: 0.88, h: 0.86 });
    lines.push(...placeLines(loadOcr(path.join(ocr, `book-${pageNo}-head.json`)), { l: 0, t: 0, w: 1, h: 0.18 })
      .filter((line) => line.t < 0.09));
  } else if (src === "vocab") {
    const number = pageNo + 3;
    const band = { t: 0.14, h: 0.79 };
    lines = placeLines(loadOcr(path.join(ocr, `vocab-${number}-ja.json`)), { l: 0.06, ...band, w: 0.56 })
      .filter((line) => line.l < 0.55);
    lines.push(...placeLines(loadOcr(path.join(ocr, `vocab-${number}-zh.json`)), { l: 0.5, ...band, w: 0.47 })
      .filter((line) => line.l >= 0.5));
    lines.push(...placeLines(loadOcr(path.join(ocr, `vocab-${number}-head.json`)), { l: 0, t: 0, w: 1, h: 0.14 }));
  } else {
    return null;
  }
  lines.sort((a, b) => a.t - b.t || a.l - b.l);
  return lines.map((line) => ({
    text: line.text,
    l: Math.round(line.l * 10000) / 100,
    t: Math.round(line.t * 10000) / 100,
    w: Math.round(line.w * 10000) / 100,
    h: Math.round(Math.max(line.h, 0.008) * 10000) / 100,
  }));
}

function audioFile(kind, id) {
  if (kind === "book" && id === "cast") return path.join(AUDIO, "登场人物.mp3");
  if (!/^(?:[1-9]|1[0-2])-[1-3]$/.test(id || "")) return null;
  if (kind === "book") return path.join(AUDIO, "正文", BOOK_AUDIO[id] || `${id}.mp3`);
  if (kind === "vocab") {
    if (id.startsWith("1-")) return null;
    return path.join(AUDIO, "单词表", `${id}.mp3`);
  }
  return null;
}

function sendStream(req, res, file, type) {
  const total = fs.statSync(file).size;
  const header = req.headers.range;
  if (!header) {
    res.writeHead(200, {
      "Content-Type": type,
      "Content-Length": total,
      "Accept-Ranges": "bytes",
      "Cache-Control": "private, max-age=86400",
    });
    fs.createReadStream(file).pipe(res);
    return;
  }
  const match = /^bytes=(\d*)-(\d*)$/.exec(header.trim());
  if (!match || (match[1] === "" && match[2] === "")) {
    res.writeHead(416, { "Content-Range": `bytes */${total}` });
    res.end();
    return;
  }
  let start = match[1] === "" ? Math.max(0, total - Number(match[2])) : Number(match[1]);
  let end = match[1] === "" || match[2] === "" ? total - 1 : Number(match[2]);
  if (!Number.isFinite(start) || !Number.isFinite(end) || start > end || start >= total) {
    res.writeHead(416, { "Content-Range": `bytes */${total}` });
    res.end();
    return;
  }
  end = Math.min(end, total - 1);
  res.writeHead(206, {
    "Content-Type": type,
    "Content-Length": end - start + 1,
    "Content-Range": `bytes ${start}-${end}/${total}`,
    "Accept-Ranges": "bytes",
    "Cache-Control": "private, max-age=86400",
  });
  fs.createReadStream(file, { start, end }).pipe(res);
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
  if (url.pathname === "/api/audio") {
    const file = audioFile(url.searchParams.get("kind"), url.searchParams.get("id"));
    if (!file || !file.startsWith(AUDIO + path.sep) || !fs.existsSync(file)) {
      send(res, 404, "没有这一节的录音", "text/plain; charset=utf-8");
      return;
    }
    sendStream(req, res, file, "audio/mpeg");
    return;
  }
  if (url.pathname === "/api/sheet-text") {
    const lines = sheetLines(url.searchParams.get("src"), url.searchParams.get("page"));
    if (!lines) {
      send(res, 400, "bad page", "text/plain; charset=utf-8");
      return;
    }
    send(res, 200, JSON.stringify(lines), MIME[".json"]);
    return;
  }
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
