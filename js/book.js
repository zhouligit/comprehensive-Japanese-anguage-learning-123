(function () {
  const state = { course: null, unitId: "", query: "" };

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  function units() {
    return state.course.lessons.flatMap((lesson) => lesson.units.map((unit) => ({ lesson, unit })));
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
    if (!id || !state.course) return false;
    if (id === "cast") return true;
    return units().some((item) => item.unit.id === id);
  }

  function sheetPages(pages) {
    const list = [...new Set((pages || []).map(Number).filter((n) => n > 0))].sort((a, b) => a - b);
    if (list.length >= 3 && list[1] - list[0] > 2) return list.slice(1);
    return list;
  }

  function pageLabel(unit) {
    const pages = sheetPages(unit.pages);
    if (!pages.length) return "";
    if (pages.length === 1) return `第${pages[0]}页`;
    return `第${pages[0]}–${pages[pages.length - 1]}页`;
  }

  function unitLabel(unit) {
    if (unit.no > 0) return `单元${unit.no}　${unit.title || ""}`.trim();
    return unit.title || "学习目标";
  }

  function queryHit(text) {
    const q = state.query.trim().toLowerCase();
    if (!q) return true;
    return String(text || "").toLowerCase().includes(q);
  }

  function renderToc(compact) {
    const q = state.query.trim();
    const castOn = state.unitId === "cast" ? " on" : "";
    const cast = !q || queryHit("主要出场人物 人物 目录")
      ? `<button type="button" class="sec toc-front${castOn}" data-act="open" data-id="cast">主要出场人物<small>课文前面</small></button>`
      : "";
    const lessons = state.course.lessons.map((lesson) => {
      const title = lesson.title ? `第${lesson.id}课　${lesson.title}` : `第${lesson.id}课`;
      const lessonHit = queryHit(title) || queryHit(`第${lesson.id}课`);
      const unitsHtml = lesson.units.map((unit) => {
        const label = unitLabel(unit);
        if (q && !lessonHit && !queryHit(label) && !queryHit(unit.title)) return "";
        const on = unit.id === state.unitId ? " on" : "";
        return `<button type="button" class="sec${on}" data-act="open" data-id="${esc(unit.id)}"><span>${esc(label)}</span><small>${esc(pageLabel(unit))}</small></button>`;
      }).join("");
      if (!unitsHtml) return "";
      return `<section class="book"><h2>${esc(title)}</h2><div class="secs">${unitsHtml}</div></section>`;
    }).join("");
    if (compact) {
      return `<div class="catalog catalog-rail"><p class="toc-label">目录</p>${cast}${lessons || `<p class="foot">没有找到。</p>`}</div>`;
    }
    return `<div class="catalog">
      <div class="toc-head">
        <h2>目录</h2>
        <p>点一行就打开这一节的原书页，顺序和版面都按书上的来。</p>
        <input id="find" type="search" placeholder="找课名或单元，例如 五十音、家族" value="${esc(state.query)}" aria-label="在目录里查找">
      </div>
      ${cast}
      ${lessons || `<p class="foot">没有找到这一课。换个词再试试。</p>`}
    </div>`;
  }

  function sheetHtml(pages) {
    const list = sheetPages(pages);
    if (!list.length) return `<p class="foot">这一节没有对应的原书页。</p>`;
    return `<div class="sheet-pages">${list.map((page, i) => `<figure class="sheet-page">
      <figcaption>第 ${page} 页</figcaption>
      <div class="sheet-frame">
        <img src="/api/sheet?src=book&page=${page}" alt="第${page}页" loading="${i === 0 ? "eager" : "lazy"}">
        <div class="sheet-text" data-src="book" data-page="${page}"></div>
      </div>
    </figure>`).join("")}</div>`;
  }

  function pageSpan(list) {
    if (!list.length) return "";
    if (list.length === 1) return `教材第 ${list[0]} 页`;
    const span = list[list.length - 1] - list[0] + 1;
    if (span > list.length + 2) return `教材 ${list.length} 页`;
    return `教材第 ${list[0]}–${list[list.length - 1]} 页`;
  }

  function renderStudy() {
    const item = current();
    if (!item) return `<p class="foot">这一节没有内容。</p>`;
    const { lesson, unit } = item;
    const flat = units();
    const index = flat.findIndex((row) => row.unit.id === unit.id);
    const prev = index > 0 ? flat[index - 1].unit.id : "";
    const next = index < flat.length - 1 ? flat[index + 1].unit.id : "";
    const list = sheetPages(unit.pages);
    const pages = pageSpan(list);
    return `<article class="stage">
      <p class="kicker">第${lesson.id}课 ${esc(lesson.title)}${pages ? "　" + pages : ""}</p>
      <h2 class="study-title">${esc(unit.title || "单元" + unit.no)}</h2>
      ${discMarkup("book", unit.id)}
      ${sheetHtml(list)}
      <div class="transport">
        <button type="button" data-act="prev" data-id="${esc(prev)}" ${prev ? "" : "disabled"}>上一节</button>
        <button type="button" data-act="back">回目录</button>
        <button type="button" data-act="next" data-id="${esc(next)}" ${next ? "" : "disabled"}>下一节</button>
      </div>
    </article>`;
  }

  function renderCast() {
    return `<article class="stage">
      <p class="kicker">课文前面　教材第 14 页</p>
      <h2 class="study-title">主要出场人物</h2>
      ${discMarkup("book", "cast")}
      ${sheetHtml([14])}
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
    if (!state.course) {
      app.innerHTML = `<p class="foot">正在读课文…</p>`;
      return;
    }
    const viewing = state.unitId === "cast" || current();
    const kept = document.querySelector(".rail")?.scrollTop ?? null;
    const held = holdDisc();
    app.innerHTML = viewing
      ? `<div class="study-layout"><aside class="rail">${renderToc(true)}</aside><button type="button" class="rail-toggle" data-act="rail" aria-label="隐藏目录"></button><div class="study-main">${state.unitId === "cast" ? renderCast() : renderStudy()}</div></div>`
      : renderToc(false);
    document.body.classList.toggle("studying", Boolean(viewing));
    const flat = state.course ? units() : [];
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
    history.pushState(null, "", "book.html");
    render();
  }

  function onClick(event) {
    const button = event.target.closest("[data-act]");
    if (!button) return;
    const act = button.dataset.act;
    if (act === "open") openUnit(button.dataset.id);
    if (act === "back") showCatalog();
    if ((act === "prev" || act === "next") && button.dataset.id) openUnit(button.dataset.id);
  }

  async function init() {
    document.body.addEventListener("click", onClick);
    document.getElementById("back").addEventListener("click", showCatalog);
    window.addEventListener("popstate", () => {
      const id = location.hash.replace("#", "");
      state.unitId = knownId(id) ? id : "";
      render();
    });
    const res = await fetch("/api/course");
    if (!res.ok) {
      SogoBoot.fail();
      document.getElementById("app").innerHTML = `<p class="foot">课文还没准备好。</p>`;
      return;
    }
    state.course = await res.json();
    const id = location.hash.replace("#", "");
    if (knownId(id)) state.unitId = id;
    render();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
