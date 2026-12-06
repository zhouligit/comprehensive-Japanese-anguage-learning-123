function syncPeers() {
  const hash = location.hash || "";
  document.querySelectorAll("a[data-peer]").forEach((link) => {
    link.href = link.dataset.peer + hash;
  });
  syncRailToggle();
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

try {
  if (sessionStorage.getItem("sogo-rail-hidden") === "1") document.body.classList.add("rail-hidden");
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
