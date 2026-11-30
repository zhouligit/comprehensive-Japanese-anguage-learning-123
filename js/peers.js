function syncPeers() {
  const hash = location.hash || "";
  document.querySelectorAll("a[data-peer]").forEach((link) => {
    link.href = link.dataset.peer + hash;
  });
}
