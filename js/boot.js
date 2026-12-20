window.SogoBoot = (function () {
  function page() {
    return document.documentElement.dataset.page || "";
  }

  function hashId() {
    const raw = (location.hash || "").replace(/^#/, "");
    try { return decodeURIComponent(raw); }
    catch (error) { return raw; }
  }

  function known(id) {
    if (!id) return false;
    const kind = page();
    if (kind === "vocab" || kind === "vocab-scan") return /^\d+-\d+$/.test(id) || /^cast-\d+$/.test(id);
    return id === "cast" || /^\d+-\d+$/.test(id) || /^\d+-goal$/.test(id);
  }

  function guess(id) {
    if (id === "cast") return "出场人名";
    let match = /^cast-(\d+)$/.exec(id);
    if (match) return "第" + match[1] + "课";
    match = /^(\d+)-goal$/.exec(id);
    if (match) return "第" + match[1] + "课-学习目标";
    match = /^(\d+)-(\d+)$/.exec(id);
    if (match) return "第" + match[1] + "课-" + match[2] + "单元";
    return "";
  }

  function readJson(key) {
    try { return JSON.parse(sessionStorage.getItem(key) || "null"); }
    catch (error) { return null; }
  }

  function paintBody() {
    const id = hashId();
    if (!known(id)) return;
    document.documentElement.classList.add("boot-study");
    document.body.classList.add("studying");
    try {
      if (sessionStorage.getItem("sogo-rail-hidden") === "1") document.body.classList.add("rail-hidden");
      if (sessionStorage.getItem("sogo-play-hidden") === "1") document.body.classList.add("play-hidden");
    } catch (error) {
      /* 记不住目录和播放栏状态时，先按展开显示 */
    }
  }

  function paintHeader() {
    const id = hashId();
    if (!known(id) || !document.body.classList.contains("studying")) return;
    const saved = readJson("sogo-here");
    const label = (saved && saved.id === id && saved.label) || guess(id);
    const here = document.getElementById("here-unit");
    if (here && label) {
      here.hidden = false;
      here.textContent = label;
    }
    const nav = document.getElementById("unit-nav");
    if (nav) nav.hidden = false;
    const flags = readJson("sogo-unit-nav");
    const same = flags && flags.id === id;
    const prevBtn = document.getElementById("prev");
    const nextBtn = document.getElementById("next");
    if (prevBtn) prevBtn.disabled = same ? !flags.prev : false;
    if (nextBtn) nextBtn.disabled = same ? !flags.next : false;
  }

  function fail() {
    document.documentElement.classList.remove("boot-study");
    document.body.classList.remove("studying");
    const here = document.getElementById("here-unit");
    const nav = document.getElementById("unit-nav");
    if (here) {
      here.hidden = true;
      here.textContent = "";
    }
    if (nav) nav.hidden = true;
  }

  if (known(hashId())) document.documentElement.classList.add("boot-study");

  return { paintBody, paintHeader, fail };
})();
