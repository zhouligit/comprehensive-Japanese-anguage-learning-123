(function () {
  const RATES = [0.75, 0.9, 1.05];
  const state = {
    book: null,
    unitId: "",
    voiceURI: "",
    rate: 0.9,
    query: "",
    freshOnly: false,
    playing: false,
    clips: {},
  };
  const player = SogoPlayer.create({
    getRate: () => state.rate,
    getVoiceURI: () => state.voiceURI,
  });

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

  function knownId(id) {
    return Boolean(id) && units().some((item) => item.unit.id === id);
  }

  function notice(text) {
    const el = document.getElementById("notice");
    el.hidden = !text;
    el.textContent = text || "";
  }

  function loadPrefs() {
    try {
      const saved = JSON.parse(localStorage.getItem("sogo-yomi") || "{}");
      state.voiceURI = saved.voiceURI || "";
      state.rate = RATES.includes(saved.rate) ? saved.rate : 0.9;
    } catch (error) {
      state.voiceURI = "";
    }
  }

  function savePrefs() {
    const saved = JSON.parse(localStorage.getItem("sogo-yomi") || "{}");
    saved.voiceURI = state.voiceURI;
    saved.rate = state.rate;
    localStorage.setItem("sogo-yomi", JSON.stringify(saved));
  }

  function remember(id) {
    localStorage.setItem("sogo-vocab-last", id);
  }

  function fillVoices() {
    const select = document.getElementById("voice");
    const list = player.voices();
    document.getElementById("voicehint").hidden = list.length > 0;
    const previous = state.voiceURI;
    select.innerHTML = list.map((voice) => `<option value="${esc(voice.voiceURI)}">${esc(voice.name)}</option>`).join("");
    if (previous && list.some((voice) => voice.voiceURI === previous)) select.value = previous;
    state.voiceURI = select.value || "";
  }

  function wordsOf(unit) {
    return unit.groups.flatMap((group) => group.words.map((word) => ({ ...word, group: group.name })));
  }

  function matches(word, query) {
    if (!query) return true;
    const hay = `${word.jp} ${word.reading} ${word.zh} ${word.pos}`.toLowerCase();
    return hay.includes(query.toLowerCase());
  }

  function visibleWords(unit) {
    return wordsOf(unit).filter((word) => !state.freshOnly || word.fresh);
  }

  function wordRow(word, index) {
    const accent = word.accent ? `<sup>${esc(word.accent)}</sup>` : "";
    const classes = ["word-row"];
    if (word.fresh) classes.push("is-fresh");
    if (word.sub) classes.push("is-sub");
    if (state.query.trim() && matches(word, state.query.trim())) classes.push("hit");
    const clip = clipAt(state.clips, "vocab", state.unitId, index);
    const from = clip && clip.length > 2 ? clip[2] : "";
    const src = from ? ` data-src="/api/audio?kind=vocab&id=${esc(from)}"` : "";
    const orig = clip
      ? `<button type="button" class="line-play" data-act="clip" data-start="${clip[0]}" data-end="${clip[1]}"${src} aria-label="听这个词的原声">原声</button>`
      : "";
    const play = `<button type="button" class="line-play" data-act="word" data-say="${esc(word.reading)}" aria-label="读这个词">播放</button>`;
    return `<div class="${classes.join(" ")}" data-copy="${esc(word.reading)}" id="w-${esc(word.reading)}">
      <span class="word-kana">${esc(word.reading)}${accent}</span>
      <span class="word-jp">${esc(word.jp)}</span>
      <span class="word-pos">${esc(word.pos || "")}</span>
      <span class="word-zh">${esc(word.zh || "")}</span>
      <div class="play-cols"><span class="play-slot">${orig}</span><span class="play-slot col-play">${play}</span></div>
    </div>`;
  }

  function renderToc(compact) {
    const query = state.query.trim();
    const last = localStorage.getItem("sogo-vocab-last") || "";
    const resume = !compact && knownId(last)
      ? `<button type="button" class="resume" data-act="open" data-id="${esc(last)}">继续上次记的</button>`
      : "";
    const head = compact ? `<p class="toc-label">目录</p>` : `<div class="toc-head">
      <h2>目录</h2>
      <p>${esc(state.book.note)}</p>
      <input id="find" type="search" placeholder="找词，例如 私、大学、出场" value="${esc(state.query)}" aria-label="搜索单词">
      ${resume}
    </div>`;
    const blocks = lessons().map((lesson) => {
      const label = lesson.id === "cast" ? "出场人名" : `第${lesson.id}课　${lesson.title}`;
      const rows = lesson.units.map((unit) => {
        const count = wordsOf(unit).length;
        const text = lesson.id === "cast"
          ? `第${unit.no}课`
          : `单元${unit.no}`;
        const page = `第${unit.page}页`;
        const blob = `${label} ${text} ${wordsOf(unit).map((word) => `${word.jp}${word.reading}${word.zh}`).join("")}`;
        if (query && !blob.toLowerCase().includes(query.toLowerCase())) return "";
        return `<button type="button" class="sec${unit.id === state.unitId ? " on" : ""}" data-act="open" data-id="${esc(unit.id)}">
          <span>${esc(text)}</span><small>${esc(page)} · ${count}词</small>
        </button>`;
      }).join("");
      if (!rows.replace(/\s/g, "")) return "";
      return `<section class="book"><h2>${esc(label)}</h2><div class="secs">${rows}</div></section>`;
    }).join("");
    return `<div class="catalog">${head}${blocks || `<p class="foot">没有找到这个词。</p>`}</div>`;
  }

  function renderStudy() {
    const item = current();
    if (!item) return `<p class="foot">这一节没有内容。</p>`;
    const { lesson, unit } = item;
    const flat = units();
    const index = flat.findIndex((row) => row.unit.id === unit.id);
    const prev = index > 0 ? flat[index - 1].unit.id : "";
    const next = index < flat.length - 1 ? flat[index + 1].unit.id : "";
    const pages = unit.pages && unit.pages.length
      ? (unit.pages[0] === unit.pages[unit.pages.length - 1]
        ? `单词分册第 ${unit.pages[0]} 页`
        : `单词分册第 ${unit.pages[0]}–${unit.pages[unit.pages.length - 1]} 页`)
      : `目录第 ${unit.page} 页`;
    const title = lesson.id === "cast" ? `第${unit.no}课` : `单元 ${unit.no}`;
    const kicker = lesson.id === "cast"
      ? `出场人名　${pages}`
      : `第${lesson.id}课 ${esc(lesson.title)}　${pages}`;
    const shown = new Set(visibleWords(unit).map((word) => `${word.group}|${word.jp}|${word.reading}`));
    let ordinal = 0;
    const groups = unit.groups.map((group) => {
      const rows = group.words.map((word) => {
        const index = ordinal;
        ordinal += 1;
        if (!shown.has(`${group.name}|${word.jp}|${word.reading}`)) return "";
        return wordRow(word, index);
      }).join("");
      if (!rows) return "";
      const head = group.name === title ? "" : `<h3 class="group-name">${esc(group.name)}</h3>`;
      return `${head}<div class="word-list">${rows}</div>`;
    }).join("");
    const rates = RATES.map((rate) => {
      const label = rate === 0.75 ? "慢" : rate === 0.9 ? "标准" : "快";
      return `<button type="button" data-act="rate" data-rate="${rate}" class="${state.rate === rate ? "on" : ""}">${label}</button>`;
    }).join("");
    const freshCount = wordsOf(unit).filter((word) => word.fresh).length;
    return `<article class="stage">
      <p class="kicker">${kicker}</p>
      <h2 class="study-title">${esc(title)}</h2>
      ${discMarkup("vocab", unit.id)}
      <div class="unit-tools">
        <button type="button" data-act="fresh" class="${state.freshOnly ? "on" : ""}" ${freshCount || state.freshOnly ? "" : "disabled"}>只看新增${freshCount ? `（${freshCount}）` : ""}</button>
        <button type="button" id="play" data-act="play">${state.playing ? "停止" : "朗读这一节"}</button>
        ${rates}
      </div>
      <div class="vocab">
        <div class="word-head"><span>假名</span><span>单词</span><span>词性</span><span>解释</span><span class="play-cols"><span>原声</span><span class="col-play">播放</span></span></div>
        ${groups || `<p class="foot">${state.freshOnly ? "这一节没有黄底的新增词。" : "这一节没有对上的词。"}</p>`}
      </div>
      <div class="transport">
        <button type="button" data-act="prev" data-id="${esc(prev)}" ${prev ? "" : "disabled"}>上一节</button>
        <button type="button" data-act="back">回目录</button>
        <button type="button" data-act="next" data-id="${esc(next)}" ${next ? "" : "disabled"}>下一节</button>
      </div>
    </article>
    <p class="foot">复制一行得到假名。缩进的是这个词里拆出来的部分。黄底是书上标成新增的词。和书上不一致时以书为准。</p>`;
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
      ? `<div class="study-layout"><aside class="rail">${renderToc(true)}</aside><button type="button" class="rail-toggle" data-act="rail" aria-label="隐藏目录"></button><div class="study-main">${renderStudy()}</div><button type="button" class="play-toggle" aria-label="隐藏播放"></button></div>`
      : renderToc(false);
    document.body.classList.toggle("studying", viewing);
    const flat = units();
    const at = flat.findIndex((row) => row.unit.id === state.unitId);
    syncUnitNav(at > 0 ? flat[at - 1].unit.id : "", at >= 0 && at < flat.length - 1 ? flat[at + 1].unit.id : "");
    syncPeers();
    holdRail(kept);
    bindFind();
    wakeDisc(held);
    savePrefs();
    const hit = document.querySelector(".study-main .hit");
    if (hit) hit.scrollIntoView({ block: "center" });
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

  function openUnit(id) {
    if (!knownId(id)) return;
    player.stop();
    state.playing = false;
    const dest = units().find((item) => item.unit.id === id);
    if (state.freshOnly && dest && !wordsOf(dest.unit).some((word) => word.fresh)) state.freshOnly = false;
    state.unitId = id;
    remember(id);
    history.pushState(null, "", "#" + id);
    render();
    const main = document.querySelector(".study-main");
    if (main) main.scrollTop = 0;
  }

  function showCatalog() {
    player.stop();
    state.playing = false;
    state.unitId = "";
    history.pushState(null, "", "vocab.html");
    render();
  }

  function playVisible() {
    const item = current();
    if (!item) return;
    const words = visibleWords(item.unit);
    let index = 0;
    pauseDisc();
    const step = () => {
      if (!state.playing || index >= words.length) {
        state.playing = false;
        const button = document.getElementById("play");
        if (button) button.textContent = "朗读这一节";
        return;
      }
      const word = words[index];
      index += 1;
      const row = [...document.querySelectorAll(".word-row")].find((el) => el.dataset.copy === word.reading);
      document.querySelectorAll(".word-row").forEach((el) => el.classList.remove("hit"));
      if (row) {
        row.classList.add("hit");
        row.scrollIntoView({ block: "nearest" });
      }
      player.speak(word.reading, { onDone: step, onError: (message) => { notice(message); state.playing = false; } });
    };
    step();
  }

  function onClick(event) {
    const button = event.target.closest("[data-act]");
    if (!button) return;
    const act = button.dataset.act;
    if (act === "open" || act === "prev" || act === "next") openUnit(button.dataset.id);
    if (act === "back") showCatalog();
    if (act === "rate") {
      state.rate = Number(button.dataset.rate);
      savePrefs();
      render();
    }
    if (act === "fresh") {
      state.freshOnly = !state.freshOnly;
      render();
    }
    if (act === "clip") {
      player.stop();
      state.playing = false;
      const main = document.getElementById("play");
      if (main) main.textContent = "朗读这一节";
      playSlice(button.dataset.start, button.dataset.end, button);
    }
    if (act === "word") {
      pauseDisc();
      player.stop();
      state.playing = false;
      player.speak(button.dataset.say, { onError: (message) => notice(message) });
    }
    if (act === "play") {
      if (state.playing) {
        player.stop();
        state.playing = false;
        render();
      } else {
        state.playing = true;
        const buttonPlay = document.getElementById("play");
        if (buttonPlay) buttonPlay.textContent = "停止";
        playVisible();
      }
    }
  }

  function selectionOverlaps(selection, el) {
    for (let i = 0; i < selection.rangeCount; i++) {
      if (selection.getRangeAt(i).intersectsNode(el)) return true;
    }
    return false;
  }

  function onCopy(event) {
    const selection = document.getSelection();
    if (!selection || selection.isCollapsed || !selection.rangeCount || !event.clipboardData) return;
    const rows = [...document.querySelectorAll(".word-row")].filter((el) => selectionOverlaps(selection, el));
    if (!rows.length) return;
    event.preventDefault();
    event.clipboardData.setData("text/plain", rows.map((el) => el.dataset.copy || "").join("\n"));
  }

  async function init() {
    loadPrefs();
    document.body.addEventListener("click", onClick);
    document.addEventListener("disc-play", () => {
      player.stop();
      state.playing = false;
      const button = document.getElementById("play");
      if (button) button.textContent = "朗读这一节";
    });
    document.addEventListener("copy", onCopy);
    document.getElementById("back").addEventListener("click", showCatalog);
    document.getElementById("voice").addEventListener("change", (event) => {
      state.voiceURI = event.target.value;
      savePrefs();
    });
    window.addEventListener("popstate", () => {
      const id = location.hash.replace("#", "");
      state.unitId = knownId(id) ? id : "";
      render();
    });
    if (window.speechSynthesis) {
      window.speechSynthesis.addEventListener?.("voiceschanged", fillVoices);
      window.speechSynthesis.onvoiceschanged = fillVoices;
    }
    fillVoices();
    const res = await fetch("/api/vocab");
    if (!res.ok) {
      document.getElementById("app").innerHTML = `<p class="foot">单词分册还没准备好。</p>`;
      return;
    }
    state.book = await res.json();
    try {
      const clips = await fetch("/data/clips.json");
      state.clips = clips.ok ? await clips.json() : {};
    } catch (error) {
      state.clips = {};
    }
    const id = location.hash.replace("#", "");
    if (knownId(id)) state.unitId = id;
    render();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
