/* 读一句日语。浏览器若报读到第几个字，就点亮那个字。 */
(function (root) {
  const SILENT = new Set(["interrupted", "canceled", "cancelled"]);

  function create(opts) {
    const synth = root.speechSynthesis;
    let generation = 0;
    let pinned = [];
    let keepAlive = 0;

    function voices() {
      if (!synth) return [];
      const rank = (voice) => {
        const name = voice.name || "";
        if (/Kyoko/i.test(name)) return 0;
        if (/O-ren|Oren/i.test(name)) return 1;
        if (/Otoya/i.test(name)) return 2;
        return 4;
      };
      return synth.getVoices()
        .filter((voice) => /^ja([-_]|$)/i.test(voice.lang || ""))
        .sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
    }

    function chosen() {
      const list = voices();
      if (!list.length) return null;
      return list.find((voice) => voice.voiceURI === opts.getVoiceURI()) || list[0];
    }

    function arm() {
      if (keepAlive || !synth) return;
      keepAlive = root.setInterval(() => {
        if (synth.paused) synth.resume();
      }, 4000);
    }

    function stop() {
      generation += 1;
      if (synth) synth.cancel();
    }

    function speak(text, hooks) {
      const gen = (generation += 1);
      hooks = hooks || {};
      if (!synth) {
        hooks.onError?.("这个浏览器没有语音合成。");
        hooks.onDone?.();
        return;
      }
      if (!text) {
        hooks.onDone?.();
        return;
      }
      let closed = false;
      let tries = 0;
      const finish = (error) => {
        if (closed || gen !== generation) return;
        closed = true;
        if (error) hooks.onError?.(error);
        hooks.onDone?.();
      };
      const kick = () => {
        if (gen !== generation || closed) return;
        if (synth.speaking || synth.pending) {
          synth.cancel();
          root.setTimeout(kick, 40);
          return;
        }
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = "ja-JP";
        utter.rate = opts.getRate();
        const voice = chosen();
        if (voice) utter.voice = voice;
        pinned.push(utter);
        if (pinned.length > 8) pinned.shift();
        let heard = false;
        utter.onstart = () => { heard = true; };
        utter.onboundary = (event) => {
          if (gen !== generation) return;
          if (event.charIndex > 0) hooks.onIndex?.(event.charIndex);
        };
        utter.onend = () => finish();
        const utteredAt = root.performance ? root.performance.now() : Date.now();
        utter.onerror = (event) => {
          const reason = event.error || "";
          const elapsed = (root.performance ? root.performance.now() : Date.now()) - utteredAt;
          if (SILENT.has(reason) && !heard && elapsed < 150 && tries < 6 && gen === generation) {
            tries += 1;
            root.setTimeout(kick, 50);
            return;
          }
          if (!SILENT.has(reason)) finish(reason === "not-allowed" ? "浏览器拦住了自动朗读。再按一次播放。" : "朗读中断了。");
          else finish();
        };
        synth.speak(utter);
        arm();
      };
      kick();
    }

    return { voices, stop, speak };
  }

  root.SogoPlayer = { create };
})(typeof window !== "undefined" ? window : globalThis);
