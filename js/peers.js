function syncPeers() {
  const hash = location.hash || "";
  document.querySelectorAll("a[data-peer]").forEach((link) => {
    link.href = link.dataset.peer + hash;
  });
  syncRailToggle();
  syncPlayToggle();
}

function railHidden() {
  return document.body.classList.contains("rail-hidden");
}

function syncRailToggle() {
  const hidden = railHidden();
  document.querySelectorAll(".rail-toggle").forEach((button) => {
    button.setAttribute("aria-label", hidden ? "打开目录" : "隐藏目录");
  });
}

function playHidden() {
  return document.body.classList.contains("play-hidden");
}

function syncPlayToggle() {
  const hidden = playHidden();
  document.querySelectorAll(".play-toggle").forEach((button) => {
    button.setAttribute("aria-label", hidden ? "打开播放" : "隐藏播放");
  });
}

function syncUnitNav(prev, next) {
  const nav = document.getElementById("unit-nav");
  if (!nav) return;
  const studying = document.body.classList.contains("studying");
  document.documentElement.classList.toggle("boot-study", studying);
  nav.hidden = !studying;
  const prevBtn = document.getElementById("prev");
  const nextBtn = document.getElementById("next");
  if (prevBtn) {
    prevBtn.disabled = !prev;
    prevBtn.dataset.id = prev || "";
  }
  if (nextBtn) {
    nextBtn.disabled = !next;
    nextBtn.dataset.id = next || "";
  }
  try {
    sessionStorage.setItem("sogo-unit-nav", JSON.stringify({
      id: (location.hash || "").replace(/^#/, ""),
      prev: Boolean(prev),
      next: Boolean(next),
    }));
  } catch (error) {
    /* 记不住前后页状态时，下一页再按数据纠正 */
  }
}

function syncHereUnit(text) {
  const el = document.getElementById("here-unit");
  if (!el) return;
  const label = text || "";
  el.hidden = !label;
  el.textContent = label;
  try {
    const id = (location.hash || "").replace(/^#/, "");
    if (label) sessionStorage.setItem("sogo-here", JSON.stringify({ id, label }));
  } catch (error) {
    /* 记不住单元名时，下一页用课次推算 */
  }
}

try {
  if (sessionStorage.getItem("sogo-rail-hidden") === "1") document.body.classList.add("rail-hidden");
  if (sessionStorage.getItem("sogo-play-hidden") === "1") document.body.classList.add("play-hidden");
} catch (error) {
  /* 记住目录是否收起，失败也不影响翻页 */
}

document.addEventListener("click", (event) => {
  const button = event.target.closest(".rail-toggle");
  if (!button) return;
  document.body.classList.toggle("rail-hidden", !railHidden());
  try {
    sessionStorage.setItem("sogo-rail-hidden", railHidden() ? "1" : "0");
  } catch (error) {
    /* 记不住就只在这一页生效 */
  }
  syncRailToggle();
});

document.addEventListener("click", (event) => {
  const button = event.target.closest(".play-toggle");
  if (!button) return;
  document.body.classList.toggle("play-hidden", !playHidden());
  try {
    sessionStorage.setItem("sogo-play-hidden", playHidden() ? "1" : "0");
  } catch (error) {
    /* 记不住就只在这一页生效 */
  }
  syncPlayToggle();
});
