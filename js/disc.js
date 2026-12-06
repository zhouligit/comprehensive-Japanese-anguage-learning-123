/* 这一节的原声。课文用正文录音，单词用单词表录音。 */
function discReady(kind, id) {
  if (kind === "book" && id === "cast") return true;
  if (!/^(?:[1-9]|1[0-2])-[1-3]$/.test(id || "")) return false;
  if (kind === "vocab" && id.startsWith("1-")) return false;
  return true;
}

function discMarkup(kind, id) {
  if (!discReady(kind, id)) return "";
  return `<div class="disc" data-disc="${kind}:${id}"><span>原声</span><audio controls preload="none" src="/api/audio?kind=${kind}&id=${encodeURIComponent(id)}"></audio></div>`;
}

function holdDisc() {
  const audio = document.querySelector(".disc audio");
  if (!audio) return null;
  return {
    key: audio.closest(".disc").dataset.disc,
    time: audio.currentTime,
    playing: !audio.paused,
  };
}

function wakeDisc(held) {
  const audio = document.querySelector(".disc audio");
  if (!audio) return;
  audio.addEventListener("play", () => {
    if (window.__slice && !window.__slice.paused) window.__slice.pause();
    document.dispatchEvent(new Event("disc-play"));
  });
  audio.addEventListener("error", () => {
    const box = audio.closest(".disc");
    if (box) box.hidden = true;
  });
  if (!held || held.key !== audio.closest(".disc").dataset.disc || held.time < 0.3) {
    if (held && held.playing && held.key === audio.closest(".disc").dataset.disc) audio.play().catch(() => {});
    return;
  }
  const resume = () => {
    audio.currentTime = held.time;
    if (held.playing) audio.play().catch(() => {});
  };
  if (audio.readyState >= 1) resume();
  else audio.addEventListener("loadedmetadata", resume, { once: true });
}

function pauseDisc() {
  const audio = document.querySelector(".disc audio");
  if (audio && !audio.paused) audio.pause();
  if (window.__slice && !window.__slice.paused) window.__slice.pause();
}

function playSlice(start, end, button) {
  const source = document.querySelector(".disc audio");
  const src = (button && button.dataset.src) || (source && source.getAttribute("src"));
  if (!src) return;
  pauseDisc();
  if (!window.__slice) {
    window.__slice = document.createElement("audio");
    window.__slice.preload = "auto";
    document.body.appendChild(window.__slice);
  }
  const slice = window.__slice;
  document.querySelectorAll(".line-play.on").forEach((el) => el.classList.remove("on"));
  if (button) button.classList.add("on");
  const begin = () => {
    slice.currentTime = Number(start);
    slice.play().catch(() => {});
  };
  slice.ontimeupdate = () => {
    if (slice.currentTime >= Number(end) - 0.04) slice.pause();
  };
  slice.onpause = () => button && button.classList.remove("on");
  if (slice.dataset.src !== src) {
    slice.dataset.src = src;
    slice.src = src;
    slice.addEventListener("loadedmetadata", begin, { once: true });
  } else {
    begin();
  }
}

function clipAt(clips, kind, id, index) {
  const row = clips && clips[kind] && clips[kind][id];
  const clip = row && row[String(index)];
  return Array.isArray(clip) && clip.length >= 2 && clip.length <= 3 ? clip : null;
}
