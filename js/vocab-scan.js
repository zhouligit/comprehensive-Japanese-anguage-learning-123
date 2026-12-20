(function () {
  const state = { book: null, unitId: "", query: "" };

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  function lessons() {
    return state.book.lessons;
  }

  function units() {
    return lessons().flatMap((lesson) => lesson.units.map((unit) => ({ lesson, unit })));
  }

  function current() {
    return units().find((item) => item.unit.id === state.unitId) || null;
  }

  function hereUnitLabel() {
    if (state.unitId === "cast") return "出场人名";
    const item = current();
    if (!item) return "";
    const { lesson, unit } = item;
    if (lesson.id === "cast") return `第${unit.no}课`;
    if (unit.no > 0) return `第${lesson.id}课-${unit.no}单元`;
    if (unit.no < 0 || /goal$/.test(unit.id)) return `第${lesson.id}课-学习目标`;
    return `第${lesson.id}课`;
  }


  function knownId(id) {
    return Boolean(id) && units().some((item) => item.unit.id === id);
  }

  function wordsOf(unit) {
    return unit.groups.flatMap((group) => group.words.map((word) => ({ ...word, group: group.name })));
  }

  function sheetPages(pages) {
    return [...new Set((pages || []).map(Number).filter((n) => n > 0))].sort((a, b) => a - b);
  }

  function renderToc(compact) {
    const query = state.query.trim();
    const head = compact ? `<p class="toc-label">目录</p>` : `<div class="toc-head">
      <h2>目录</h2>
      <p>点一行就打开这一节的原书页，顺序和版面都按书上的来。</p>
      <input id="find" type="search" placeholder="找词，例如 私、大学、出场" value="${esc(state.query)}" aria-label="搜索单词">
    </div>`;
    const blocks = lessons().map((lesson) => {
      const label = lesson.id === "cast" ? "出场人名" : `第${lesson.id}课　${lesson.title}`;
      const rows = lesson.units.map((unit) => {
        const text = lesson.id === "cast" ? `第${unit.no}课` : `单元${unit.no}`;
        const page = `第${unit.page}页`;
        const blob = `${label} ${text} ${wordsOf(unit).map((word) => `${word.jp}${word.reading}${word.zh}`).join("")}`;
        if (query && !blob.toLowerCase().includes(query.toLowerCase())) return "";
        return `<button type="button" class="sec${unit.id === state.unitId ? " on" : ""}" data-act="open" data-id="${esc(unit.id)}">
          <span>${esc(text)}</span><small>${esc(page)}</small>
        </button>`;
      }).join("");
      if (!rows.replace(/\s/g, "")) return "";
      return `<section class="book"><h2>${esc(label)}</h2><div class="secs">${rows}</div></section>`;
    }).join("");
    return `<div class="catalog">${head}${blocks || `<p class="foot">没有找到这个词。</p>`}</div>`;
  }

  function sheetHtml(pages) {
    const list = sheetPages(pages);
    if (!list.length) return `<p class="foot">这一节没有对应的原书页。</p>`;
    return `<div class="sheet-pages">${list.map((page, i) => `<figure class="sheet-page">
      <figcaption>第 ${page} 页</figcaption>
      <div class="sheet-frame">
        <img src="/api/sheet?src=vocab&page=${page}" alt="第${page}页" loading="${i === 0 ? "eager" : "lazy"}">
        <div class="sheet-text" data-src="vocab" data-page="${page}"></div>
      </div>
    </figure>`).join("")}</div>`;
  }

  function renderStudy() {
    const item = current();
    if (!item) return `<p class="foot">这一节没有内容。</p>`;
    const { lesson, unit } = item;
    const flat = units();
    const index = flat.findIndex((row) => row.unit.id === unit.id);
    const prev = index > 0 ? flat[index - 1].unit.id : "";
    const next = index < flat.length - 1 ? flat[index + 1].unit.id : "";
    const list = sheetPages(unit.pages && unit.pages.length ? unit.pages : [unit.page]);
    const pages = list.length === 1
      ? `单词分册第 ${list[0]} 页`
      : `单词分册第 ${list[0]}–${list[list.length - 1]} 页`;
    const title = lesson.id === "cast" ? `第${unit.no}课` : `单元 ${unit.no}`;
    const kicker = lesson.id === "cast"
      ? `出场人名　${pages}`
      : `第${lesson.id}课 ${esc(lesson.title)}　${pages}`;
    return `<article class="stage">
      <p class="kicker">${kicker}</p>
      <h2 class="study-title">${esc(title)}</h2>
      ${discMarkup("vocab", unit.id)}
      ${sheetHtml(list)}
      <div class="transport">
        <button type="button" data-act="prev" data-id="${esc(prev)}" ${prev ? "" : "disabled"}>上一节</button>
        <button type="button" data-act="back">回目录</button>
        <button type="button" data-act="next" data-id="${esc(next)}" ${next ? "" : "disabled"}>下一节</button>
      </div>
    </article>`;
  }

  function bindFind() {
    const find = document.getElementById("find");
    if (!find) return;
    find.addEventListener("input", () => {
      const pos = find.selectionStart;
      state.query = find.value;
      render();
      const again = document.getElementById("find");
      if (!again) return;
      again.focus();
      const at = Math.min(pos ?? again.value.length, again.value.length);
      again.setSelectionRange(at, at);
    });
  }

  function holdRail(scrollTop) {
    const rail = document.querySelector(".rail");
    const button = rail && rail.querySelector(".sec.on");
    if (!rail || !button) return;
    if (scrollTop != null) rail.scrollTop = scrollTop;
    const top = rail.getBoundingClientRect().top;
    const bottom = top + rail.clientHeight;
    const rect = button.getBoundingClientRect();
    if (rect.top >= top - 1 && rect.bottom <= bottom + 1) return;
    rail.scrollTop += rect.top - top - (rail.clientHeight - rect.height) / 2;
  }

  function render() {
    const app = document.getElementById("app");
    const viewing = Boolean(current());
    const kept = document.querySelector(".rail")?.scrollTop ?? null;
    const held = holdDisc();
    app.innerHTML = viewing
      ? `<div class="study-layout"><aside class="rail">${renderToc(true)}</aside><button type="button" class="rail-toggle" data-act="rail" aria-label="隐藏目录"></button><div class="study-main">${renderStudy()}</div></div>`
      : renderToc(false);
    document.body.classList.toggle("studying", viewing);
    const flat = units();
    const at = flat.findIndex((row) => row.unit.id === state.unitId);
    syncUnitNav(at > 0 ? flat[at - 1].unit.id : "", at >= 0 && at < flat.length - 1 ? flat[at + 1].unit.id : "");
    syncHereUnit(hereUnitLabel());
    syncPeers();
    holdRail(kept);
    bindFind();
    wakeDisc(held);
    fillSheetText();
  }

  function fillSheetText() {
    document.querySelectorAll(".sheet-text").forEach((layer) => {
      const img = layer.parentElement.querySelector("img");
      fetch(`/api/sheet-text?src=${layer.dataset.src}&page=${layer.dataset.page}`)
        .then((res) => (res.ok ? res.json() : []))
        .then((lines) => {
          const paint = (tries = 0) => {
            if (!layer.isConnected || !Array.isArray(lines)) return;
            const height = img.getBoundingClientRect().height;
            if (height < 40 && tries < 8) {
              requestAnimationFrame(() => paint(tries + 1));
              return;
            }
            layer.innerHTML = lines.map((line) => {
              const size = Math.max(1, height * (Number(line.h) || 0) / 100 * 0.82);
              return `<span style="left:${line.l}%;top:${line.t}%;width:${line.w}%;height:${line.h}%;font-size:${size}px">${esc(line.text)}\n</span>`;
            }).join("");
          };
          if (img.complete && img.naturalHeight) paint();
          else img.addEventListener("load", paint, { once: true });
        })
        .catch(() => {});
    });
  }

  function openUnit(id) {
    if (!knownId(id)) return;
    state.unitId = id;
    history.pushState(null, "", "#" + id);
    render();
    const main = document.querySelector(".study-main");
    if (main) main.scrollTop = 0;
  }

  function showCatalog() {
    state.unitId = "";
    history.pushState(null, "", "vocab-scan.html");
    render();
  }

  function onClick(event) {
    const button = event.target.closest("[data-act]");
    if (!button) return;
    const act = button.dataset.act;
    if (act === "open" || act === "prev" || act === "next") {
      if (button.dataset.id) openUnit(button.dataset.id);
    }
    if (act === "back") showCatalog();
  }

  async function init() {
    document.body.addEventListener("click", onClick);
    document.getElementById("back").addEventListener("click", showCatalog);
    window.addEventListener("popstate", () => {
      const id = location.hash.replace("#", "");
      state.unitId = knownId(id) ? id : "";
      render();
    });
    const res = await fetch("/api/vocab");
    if (!res.ok) {
      SogoBoot.fail();
      document.getElementById("app").innerHTML = `<p class="foot">单词分册还没准备好。</p>`;
      return;
    }
    state.book = await res.json();
    const id = location.hash.replace("#", "");
    if (knownId(id)) state.unitId = id;
    render();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
