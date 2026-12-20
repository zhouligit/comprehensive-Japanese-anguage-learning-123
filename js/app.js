(function () {
  const RATES = [0.75, 0.9, 1.05];
  const state = {
    course: null,
    unitId: "",
    voiceURI: "",
    rate: 0.9,
    showZh: true,
    playing: false,
    solo: null,
    query: "",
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

  function loadPrefs() {
    try {
      const saved = JSON.parse(localStorage.getItem("sogo-yomi") || "{}");
      state.voiceURI = saved.voiceURI || "";
      state.rate = RATES.includes(saved.rate) ? saved.rate : 0.9;
      state.showZh = saved.showZh !== false;
    } catch (error) {
      state.voiceURI = "";
    }
  }

  function savePrefs() {
    localStorage.setItem("sogo-yomi", JSON.stringify({
      voiceURI: state.voiceURI, rate: state.rate, showZh: state.showZh,
    }));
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


  function notice(text) {
    const el = document.getElementById("notice");
    el.hidden = !text;
    el.textContent = text || "";
  }

  function fillVoices() {
    const list = player.voices();
    const previous = state.voiceURI;
    if (previous && list.some((voice) => voice.voiceURI === previous)) return;
    state.voiceURI = list[0] ? list[0].voiceURI : "";
    savePrefs();
  }

  function chars(text) {
    return [...text].map((ch, index) => `<span class="ch" data-i="${index}">${esc(ch)}</span>`).join("");
  }

  function pieceHtml(tokens, indexed) {
    let index = 0;
    return tokens.map((token) => {
      const body = [...token.t].map((ch) => {
        if (!indexed) return esc(ch);
        const html = `<span class="ch" data-i="${index}">${esc(ch)}</span>`;
        index += 1;
        return html;
      }).join("");
      if (!token.r) return body;
      return `<ruby class="rub"><span class="rub-base">${body}</span><rt>${esc(token.r)}</rt></ruby>`;
    }).join("");
  }

  function tidyTokens(tokens) {
    const out = [];
    for (let i = 0; i < tokens.length; i += 1) {
      const cur = tokens[i];
      const next = tokens[i + 1];
      if (next && cur.t === "で" && next.t === "す" && !cur.r && !next.r) {
        out.push({ t: "です" });
        i += 1;
        continue;
      }
      if (next && /^\d+$/.test(cur.t) && !cur.r && /^(時|分|時間|時半|時間半)$/.test(next.t) && next.r) {
        out.push({ t: cur.t + next.t, r: next.r });
        i += 1;
        continue;
      }
      out.push(cur);
    }
    return out;
  }

  function sentenceHtml(block) {
    const tokens = block.tokens;
    if (!tokens || !tokens.length) return chars(block.ja);
    return pieceHtml(tidyTokens(tokens), true);
  }

  function normAcc(raw) {
    if (!raw) return "";
    const text = String(raw).replace(/[♪♥®▶✕]/g, "");
    if (!text) return "";
    if (/^[◎〇○0０OＯoｏ@＠]$/.test(text)) return "⓪";
    const digit = { 1: "①", 2: "②", 3: "③", 4: "④", 5: "⑤", 6: "⑥", 7: "⑦", 8: "⑧", 9: "⑨" };
    if (digit[text]) return digit[text];
    const circled = text.match(/[⓪①②③④⑤⑥⑦⑧⑨⑩]/g) || [];
    if (circled.length === 1 && /^[⓪①②③④⑤⑥⑦⑧⑨⑩0-9]+$/.test(text)) return circled[0];
    if (/^[⓪①②③④⑤⑥⑦⑧⑨⑩]$/.test(text)) return text;
    if (/^[⓪①②③④⑤⑥⑦⑧⑨⑩](?:-[⓪①②③④⑤⑥⑦⑧⑨⑩])+$/.test(text)) return text;
    return null;
  }

  function cleanEdge(text) {
    return String(text || "").replace(/^[♪♥®▶✕：:：·•\s]+|[♪♥®▶✕：:：·•！？!?\s]+$/g, "");
  }

  function pronParts(ja) {
    const text = String(ja || "").trim();
    if (!text || /[。！？→]/.test(text) || [...text].length > 36) return null;
    const tagged = text.startsWith("疑问词：");
    const body = tagged ? text.slice("疑问词：".length) : text;
    const match = body.match(/^(.+?)（([ぁ-んァ-ヶー・]+)）([⓪①②③④⑤⑥⑦⑧⑨⑩◎0-9\-－]*)(?:／（([ぁ-んァ-ヶー・]+)）([⓪①②③④⑤⑥⑦⑧⑨⑩◎0-9\-－]*))?$/);
    if (!match || !match[1] || [...match[1]].length > 16) return null;
    const reads = [{ kana: match[2], acc: normAcc(match[3]) }];
    if (reads[0].acc === null) return null;
    if (match[4]) {
      const acc = normAcc(match[5]);
      if (acc === null) return null;
      reads.push({ kana: match[4], acc });
    }
    const say = [];
    reads.forEach((read) => {
      const kana = read.kana.replace(/・/g, "");
      if (!say.includes(kana)) say.push(kana);
    });
    return [{
      word: (tagged ? "疑问词：" : "") + match[1],
      wordAcc: "",
      arrow: false,
      reads,
      say: say.join("、"),
      span: tagged,
    }];
  }

  function parseWord(text) {
    const source = cleanEdge(text);
    const match = source.match(/^(.*?)([⓪①②③④⑤⑥⑦⑧⑨⑩◎〇○0-9OＯoｏ@＠♪♥®▶✕]*)$/);
    if (!match) return null;
    const acc = normAcc(match[2]);
    const body = cleanEdge(match[1]);
    if (acc === null || !body || [...body].length > 12) return null;
    if (/[。！？→（）()]/.test(body) || /[型町司河]/.test(body)) return null;
    if (!/[\u4e00-\u9fffぁ-んァ-ヶ]/.test(body)) return null;
    return { body, acc };
  }

  function parseReading(text) {
    const reads = [];
    for (const alt of String(text).split(/[／/]/)) {
      const match = cleanEdge(alt).match(/^([ぁ-んァ-ヶー・]+(?:（[ぁ-んァ-ヶー・]+）)?)([⓪①②③④⑤⑥⑦⑧⑨⑩◎〇○0-9OＯoｏ@＠♪♥®▶✕]*)$/);
      if (!match) return null;
      const acc = normAcc(match[2]);
      if (acc === null) return null;
      if (!reads.some((read) => read.kana === match[1] && read.acc === acc)) {
        reads.push({ kana: match[1], acc });
      }
    }
    return reads.length ? reads : null;
  }

  function sayOf(reads) {
    const spoken = [];
    reads.forEach((read) => {
      const kana = read.kana.replace(/・/g, "").replace(/（([^）]+)）/g, "$1");
      if (kana && !spoken.includes(kana)) spoken.push(kana);
    });
    return spoken.join("、");
  }

  function drillParts(ja) {
    let text = String(ja || "").trim();
    if (!text.includes("→")) return null;
    text = text.replace(/（[^）]*[\u4e00-\u9fff][^）]*）/g, "").trim();
    text = text.replace(/[。！？!?♪♥]+$/g, "");
    text = text.replace(/。(?=[⓪①②③④⑤⑥⑦⑧⑨⑩◎])/g, "");
    if (!text.includes("→") || /[。！？]/.test(text)) return null;
    const bits = text.split("→");
    if (bits.length < 2 || bits.length > 4) return null;
    if (bits.every((bit) => !/[\u4e00-\u9fff]/.test(bit)) && bits.length >= 3) return null;
    const items = [];
    let wordText = bits[0];
    for (let i = 1; i < bits.length; i += 1) {
      let readingText = bits[i];
      let nextWord = "";
      if (i < bits.length - 1) {
        const match = bits[i].match(/^([ぁ-んァ-ヶー・（）()／/]+?)([⓪①②③④⑤⑥⑦⑧⑨⑩◎〇○0-9OＯoｏ@＠♪♥®▶✕]*)([\u4e00-\u9fff々A-Za-z].*)$/);
        if (!match) return null;
        readingText = match[1] + match[2];
        nextWord = match[3];
      }
      const word = parseWord(wordText);
      const reads = parseReading(readingText);
      if (!word || !reads) return null;
      items.push({
        word: word.body,
        wordAcc: word.acc,
        arrow: true,
        reads,
        say: sayOf(reads),
        span: false,
      });
      wordText = nextWord;
    }
    return items.length ? items : null;
  }

  function kanaRuns(ja) {
    let rest = String(ja || "").trim();
    if (!rest || /[\u4e00-\u9fff。！？→（）()]/.test(rest)) return null;
    const reads = [];
    while (rest) {
      if (rest.startsWith("/") || rest.startsWith("／")) {
        rest = rest.slice(1);
        continue;
      }
      const match = rest.match(/^([ぁ-んァ-ヶー]{1,6})(?:\/([ぁ-んァ-ヶー]{1,6}))?([⓪①②③④⑤⑥⑦⑧⑨⑩])/);
      if (!match) return null;
      reads.push({ kana: match[1], acc: match[3] });
      if (match[2]) reads.push({ kana: match[2], acc: match[3] });
      rest = rest.slice(match[0].length);
    }
    if (reads.length < 2) return null;
    return [{
      word: "",
      wordAcc: "",
      arrow: false,
      reads,
      say: reads.map((read) => read.kana).join("、"),
      span: true,
    }];
  }

  function voiceItems(ja) {
    return pronParts(ja) || drillParts(ja) || kanaRuns(ja);
  }

  function voiceSay(ja) {
    const items = voiceItems(ja);
    if (!items) return "";
    const spoken = [];
    items.forEach((item) => {
      String(item.say || "").split("、").forEach((bit) => {
        if (bit && !spoken.includes(bit)) spoken.push(bit);
      });
    });
    return spoken.join("、");
  }

  function sectionAt(unit, index) {
    let name = "";
    for (let i = 0; i <= index; i += 1) {
      const block = unit.blocks[i];
      if (block.type === "title") name = block.text || "";
    }
    return name;
  }

  function pronItem(index, item) {
    const wordAcc = item.wordAcc ? `<sup>${esc(item.wordAcc)}</sup>` : "";
    const word = item.word ? `<span class="pron-word">${esc(item.word)}${wordAcc}</span>` : "";
    const arrow = item.arrow ? `<span class="pron-arrow">→</span>` : "";
    const reads = item.reads.map((read) => `<span class="pron-read">${esc(read.kana)}${read.acc ? `<sup>${esc(read.acc)}</sup>` : ""}</span>`).join('<span class="pron-or">/</span>');
    const play = `<span class="play-slot col-play"><button type="button" class="line-play" data-act="line" data-i="${index}" data-say="${esc(item.say)}" aria-label="读这一条">播放</button></span>`;
    const label = item.label ? `<span class="who">${esc(item.label)}：</span>` : "";
    return `<div class="pron-item${item.span ? " span-2" : ""}">${label}${word}${arrow}<span class="pron-reads">${reads}</span>${play}</div>`;
  }

  function lastId() {
    try {
      return localStorage.getItem("sogo-last") || "";
    } catch (error) {
      return "";
    }
  }

  function remember(id) {
    if (!id) return;
    try {
      localStorage.setItem("sogo-last", id);
    } catch (error) {
      /* 记住上次读到哪，失败也不影响翻页 */
    }
  }

  function knownId(id) {
    if (!id || !state.course) return false;
    if (id === "cast") return Boolean(state.course.cast && state.course.cast.length);
    return units().some((item) => item.unit.id === id);
  }

  function pageLabel(unit) {
    const pages = unit.pages || [];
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
    const castHit = !q || queryHit("主要出场人物 人物 目录");
    const cast = castHit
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
    const saved = lastId();
    const resume = knownId(saved) && saved !== state.unitId
      ? `<button type="button" class="resume" data-act="open" data-id="${esc(saved)}">继续上次读的</button>`
      : "";
    return `<div class="catalog">
      <div class="toc-head">
        <h2>目录</h2>
        <p>点一行就打开那一课。人物介绍在最上面。</p>
        <input id="find" type="search" placeholder="找课名或单元，例如 五十音、家族" value="${esc(state.query)}" aria-label="在目录里查找">
        ${resume}
      </div>
      ${cast}
      ${lessons || `<p class="foot">没有找到这一课。换个词再试试。</p>`}
    </div>`;
  }

  function chartHtml(block) {
    const cell = (value) => `<span class="chart-cell">${esc(value).replace(/\n/g, "<br>")}</span>`;
    if (block.variant === "table") {
      const cols = (block.head || []).length || ((block.rows || [])[0]?.cells || []).length;
      const head = (block.head || []).length
        ? `<div class="chart-row chart-head" style="--cols:${cols}">${block.head.map(cell).join("")}</div>`
        : "";
      const rows = (block.rows || []).map((row) => (
        `<div class="chart-row" style="--cols:${cols}">${(row.cells || []).map(cell).join("")}</div>`
      )).join("");
      return `<div class="kana-chart romaji-table">${head}${rows}</div>`;
    }
    const rows = (block.rows || []).map((row) => {
      const cells = (row.cells || []).map(cell).join("");
      const cols = (row.cells || []).length;
      return `<div class="chart-row" style="--cols:${cols}"><span class="chart-name">${esc(row.name)}</span>${cells}</div>`;
    }).join("");
    return `<div class="kana-chart">${rows}</div>`;
  }

  function plainBlock(block, follow) {
    const followClass = follow ? " follow" : "";
    const center = block.align === "center" ? " center" : "";
    const lv = block.level && block.type !== "point" && block.type !== "goal" ? ` lv${block.level}` : "";
    if (block.type === "chart") return chartHtml(block);
    if (block.type === "field") {
      return `<p class="blk blk-field${lv}${followClass}"><span class="field-name">${esc(block.name || "")}</span>${esc(block.text || "")}</p>`;
    }
    const kind = ["title", "head", "label", "goal", "point", "body"].includes(block.type) ? block.type : "body";
    return `<p class="blk blk-${kind}${center}${lv}${followClass}">${esc(block.text || "")}</p>`;
  }

  function preface(lesson, unit) {
    if (!unit.no || unit.no < 1) return "";
    const front = lesson.units.find((item) => item.no < 1);
    if (!front) return "";
    const goals = front.blocks.filter((block) => block.type === "goal");
    const points = [];
    const start = front.blocks.findIndex((block) => block.type === "head" && new RegExp(`^单元\\s*${unit.no}(?:\\s|　|$)`).test(block.text || ""));
    if (start >= 0) {
      for (let i = start + 1; i < front.blocks.length; i += 1) {
        const block = front.blocks[i];
        if (block.type === "head" || block.type === "title") break;
        if (block.type === "point" || block.type === "body") points.push(block);
      }
    }
    if (!goals.length && !points.length) return "";
    const goalHtml = goals.map((block, i) => plainBlock(block, i > 0)).join("");
    const pointHtml = points.map((block, i) => plainBlock(block, i > 0 && points[i - 1].type === block.type)).join("");
    return `<section class="preface">${goals.length ? `<h3>学习目标</h3>${goalHtml}` : ""}${points.length ? `<h3>学习要点</h3>${pointHtml}` : ""}</section>`;
  }

  function origButton(clip, label) {
    const from = clip.length > 2 ? ` data-src="/api/audio?kind=book&id=${esc(String(clip[2]))}"` : "";
    return `<button type="button" class="line-play" data-act="clip" data-start="${clip[0]}" data-end="${clip[1]}"${from} aria-label="${label}">原声</button>`;
  }

  function renderStudy() {
    const item = current();
    if (!item) return `<p class="foot">这一节没有内容。</p>`;
    const { lesson, unit } = item;
    const flat = units();
    const index = flat.findIndex((row) => row.unit.id === unit.id);
    const prev = index > 0 ? flat[index - 1].unit.id : "";
    const next = index < flat.length - 1 ? flat[index + 1].unit.id : "";
    const blocks = [];
    for (let i = 0; i < unit.blocks.length; i += 1) {
      const block = unit.blocks[i];
      if (block.type === "line" && sectionAt(unit, i).includes("语音") && voiceItems(block.ja)) {
        const cells = [];
        while (i < unit.blocks.length && unit.blocks[i].type === "line") {
          const items = voiceItems(unit.blocks[i].ja);
          if (!items) break;
          const speaker = unit.blocks[i].speaker || "";
          items.forEach((item, nth) => cells.push(pronItem(i, nth === 0 && speaker ? { ...item, label: speaker } : item)));
          i += 1;
        }
        i -= 1;
        blocks.push(`<div class="pron-grid">${cells.join("")}</div>`);
        continue;
      }
      blocks.push(blockHtml(unit, block, i));
    }
    const sheet = blocks.join("");
    function blockHtml(unit, block, i) {
      if (block.type === "chart") {
        const chart = chartHtml(block);
        const clip = clipAt(state.clips, "book", unit.id, i);
        if (!clip) return chart;
        const orig = origButton(clip, "听这一行原声");
        return `<div class="dlg-line"><div class="dlg-body">${chart}</div><div class="play-cols"><span class="play-slot">${orig}</span><span class="play-slot col-play"></span></div></div>`;
      }
      if (block.type !== "line") {
        if (i === 0 && block.type === "title" && block.text === unit.title) return "";
        const prev = unit.blocks[i - 1];
        const follow = prev && prev.type === block.type && (block.type === "goal" || block.type === "point" || block.type === "body");
        return plainBlock(block, follow);
      }
      const whoText = block.speakerTokens && block.speakerTokens.length
        ? pieceHtml(block.speakerTokens, false)
        : esc(block.speaker || "");
      const who = block.speaker ? `<span class="who">${whoText}：</span>` : "";
      const zh = block.note ? `<p class="zh">${esc(block.note)}</p>` : "";
      const tr = block.tr ? `<p class="line-tr zh">${esc(block.tr)}</p>` : "";
      const sentence = `<div class="sentence" lang="ja">${who}${sentenceHtml(block)}</div>`;
      const clip = clipAt(state.clips, "book", unit.id, i);
      const orig = clip
        ? origButton(clip, "听这一句原声")
        : "";
      const play = `<button type="button" class="line-play" data-act="line" data-i="${i}" data-say="${esc(lineSay(block))}" aria-label="读这一句">播放</button>`;
      const slots = `<div class="play-cols"><span class="play-slot">${orig}</span><span class="play-slot col-play">${play}</span></div>`;
      return `<div class="dlg">
        <div class="dlg-line">
          <div class="dlg-body">
            ${tr ? `<div class="sentence-row">${sentence}${tr}</div>` : sentence}
            ${zh}
          </div>
          ${slots}
        </div>
      </div>`;
    }
    const words = unit.words.map((word) => {
      const accent = word.accent ? `<sup>${esc(word.accent)}</sup>` : "";
      return `<div class="word-row">
        <span class="word-kana">${esc(word.reading)}${accent}</span>
        <span class="word-jp">${esc(word.jp)}</span>
        <span class="word-pos">${esc(word.pos || "")}</span>
        <span class="word-zh">${esc(word.zh || "")}</span>
        <div class="play-cols play-only"><span class="play-slot col-play"><button type="button" class="line-play" data-act="word" data-say="${esc(word.reading)}" aria-label="读这个词">播放</button></span></div>
      </div>`;
    }).join("");
    const rates = RATES.map((rate) => {
      const label = rate === 0.75 ? "慢" : rate === 0.9 ? "标准" : "快";
      return `<button type="button" data-act="rate" data-rate="${rate}" class="${state.rate === rate ? "on" : ""}">${label}</button>`;
    }).join("");
    const pages = unit.pages && unit.pages.length ? `教材第 ${unit.pages[0]}–${unit.pages[unit.pages.length - 1]} 页` : "";
    return `<article class="stage">
      <p class="kicker">第${lesson.id}课 ${esc(lesson.title)}　${pages}</p>
      <h2 class="study-title">${esc(unit.title || "单元" + unit.no)}</h2>
      ${discMarkup("book", unit.id)}
      ${preface(lesson, unit)}
      <div class="sheet">${sheet || `<p class="foot">这一节没有认出正文。</p>`}</div>
      <div class="transport">
        <button type="button" id="play" data-act="play">播放</button>
        ${rates}
        <button type="button" data-act="zh" aria-pressed="${state.showZh}">中文</button>
      </div>
      <div class="transport">
        <button type="button" data-act="prev" data-id="${esc(prev)}" ${prev ? "" : "disabled"}>上一节</button>
        <button type="button" data-act="back">回目录</button>
        <button type="button" data-act="next" data-id="${esc(next)}" ${next ? "" : "disabled"}>下一节</button>
      </div>
    </article>
    ${words ? `<div class="vocab"><h2>本课生词</h2><div class="word-head"><span>假名</span><span>单词</span><span>词性</span><span>解释</span><span class="play-cols play-only"><span class="col-play">播放</span></span></div><div class="word-list">${words}</div></div>` : ""}
    <p class="foot">选中哪些就复制哪些。文字从扫描版识别，和书上不一致时以书为准。</p>`;
  }

  function renderCast() {
    const people = (state.course.cast || []).map((person) => {
      const lines = (person.lines || []).map((line) => `<p>${esc(line)}</p>`).join("");
      return `<article class="person">
        <h3>${esc(person.name)}<span class="person-read">${esc(person.reading || "")}</span></h3>
        ${lines}
      </article>`;
    }).join("");
    return `<article class="stage">
      <p class="kicker">课文前面</p>
      <h2 class="study-title">主要出场人物</h2>
      ${discMarkup("book", "cast")}
      <p class="lead">这几位会在后面的课文里反复出现。先认一下名字，再进目录里的某一课。</p>
      <div class="people">${people}</div>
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
      ? `<div class="study-layout"><aside class="rail">${renderToc(true)}</aside><button type="button" class="rail-toggle" data-act="rail" aria-label="隐藏目录"></button><div class="study-main">${state.unitId === "cast" ? renderCast() : renderStudy()}</div><button type="button" class="play-toggle" aria-label="隐藏播放"></button></div>`
      : renderToc(false);
    document.body.classList.toggle("studying", Boolean(viewing));
    document.body.classList.toggle("zh-off", !state.showZh);
    const flat = units();
    const at = flat.findIndex((row) => row.unit.id === state.unitId);
    syncUnitNav(at > 0 ? flat[at - 1].unit.id : "", at >= 0 && at < flat.length - 1 ? flat[at + 1].unit.id : "");
    syncHereUnit(hereUnitLabel());
    syncPeers();
    holdRail(kept);
    bindFind();
    wakeDisc(held);
    savePrefs();
  }

  function openUnit(id) {
    if (!knownId(id)) return;
    player.stop();
    state.playing = false;
    state.solo = null;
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
    history.pushState(null, "", location.pathname);
    render();
  }

  function lineText(index) {
    const item = current();
    const block = item && item.unit.blocks[index];
    return block && block.type === "line" ? block.ja : "";
  }

  // 有假名标注的句子按假名读，避免「鈴木真一」这类汉字名被语音引擎念错。
  function lineSay(block) {
    const tokens = block && block.tokens;
    if (tokens && tokens.length) {
      const spoken = tokens.map((token) => token.r || token.t || "").join("");
      if (spoken.trim()) return spoken;
    }
    return speakable(block && block.ja);
  }

  // 例词行是「高い（たかい）②」或「月曜日（げつようび）③」：只读括号里的假名，声调不读。
  function speakable(ja) {
    if (!ja || /[。！？]/.test(ja)) return ja;
    const text = String(ja).replace(/^疑问词：/, "");
    const glosses = [...text.matchAll(/[（(]([ぁ-んァ-ヶー・]+)[）)]/g)].map((match) => match[1].replace(/・/g, ""));
    if (glosses.length) {
      const rest = [...text
        .replace(/[（(][ぁ-んァ-ヶー・]+[）)]/g, "")
        .replace(/[⓪①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳◎0-9\-－−–—/／\s]/g, "")];
      if (rest.length <= 12) {
        // 同一词两种读法只读第一个，避免「じゅうよじ、じゅうよじ」
        const unique = [...new Set(glosses)];
        return unique.join("、");
      }
    }
    // 「月曜日げつようび③」这种没括号的：汉字后面整段假名只读一次。
    const glued = text.match(/^[\d０-９一二三四五六七八九十百]*[\u4e00-\u9fff々]*([ぁ-んー・]+)[⓪①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳◎®0-9\-－−–—]*$/);
    if (glued) return glued[1].replace(/・/g, "");
    if (/[⓪①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳◎]/.test(text) && [...text].length <= 16 && !/[、，/／]/.test(text)) {
      return text.replace(/[⓪①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳◎]/g, "").trim();
    }
    return ja;
  }

  function paint(index, button) {
    document.querySelectorAll(".dlg, .pron-item").forEach((el) => el.classList.remove("reading"));
    document.querySelectorAll(".ch").forEach((el) => el.classList.remove("on"));
    const line = button || document.querySelector(`.line-play[data-act="line"][data-i="${index}"]`);
    const row = line && line.closest(".dlg, .pron-item");
    if (row) row.classList.add("reading");
  }

  function paintChar(index, at) {
    paint(index);
    const dlg = document.querySelector(`.line-play[data-i="${index}"]`)?.closest(".dlg");
    if (!dlg) return;
    dlg.querySelectorAll(".ch").forEach((el) => {
      if (Number(el.dataset.i) <= at) el.classList.add("on");
    });
  }

  function speakLine(index, done, say, button) {
    const item = current();
    const block = item && item.unit.blocks[index];
    const shown = block && block.type === "line" ? block.ja : "";
    const text = say || (block && lineSay(block)) || voiceSay(shown) || speakable(shown);
    if (!text) {
      done?.();
      return;
    }
    paint(index, button);
    player.speak(text, {
      onIndex: text === shown ? (at) => paintChar(index, at) : null,
      onError: (message) => notice(message),
      onDone: () => done?.(),
    });
  }

  function playFrom(start) {
    const item = current();
    if (!item) return;
    state.solo = null;
    state.playing = true;
    const button = document.getElementById("play");
    if (button) button.textContent = "停止";
    const indexes = item.unit.blocks.map((block, i) => i).filter((i) => item.unit.blocks[i].type === "line" && i >= start);
    const next = () => {
      if (!state.playing) return;
      const index = indexes.shift();
      if (index == null) {
        state.playing = false;
        if (button) button.textContent = "播放";
        document.querySelectorAll(".dlg.reading, .pron-item.reading").forEach((el) => el.classList.remove("reading"));
        return;
      }
      speakLine(index, next);
    };
    pauseDisc();
    player.stop();
    state.playing = true;
    next();
  }

  function halt() {
    state.playing = false;
    state.solo = null;
    player.stop();
    const button = document.getElementById("play");
    if (button) button.textContent = "播放";
    document.querySelectorAll(".dlg.reading, .pron-item.reading, .ch.on").forEach((el) => el.classList.remove("reading", "on"));
  }

  function onClick(event) {
    const button = event.target.closest("[data-act]");
    if (!button) return;
    const act = button.dataset.act;
    if (act === "open") openUnit(button.dataset.id);
    if (act === "back") showCatalog();
    if (act === "prev" || act === "next") {
      if (button.dataset.id) openUnit(button.dataset.id);
    }
    if (act === "rate") {
      state.rate = Number(button.dataset.rate);
      render();
    }
    if (act === "zh") {
      state.showZh = !state.showZh;
      render();
    }
    if (act === "play") {
      if (state.playing && state.solo == null) halt();
      else playFrom(0);
    }
    if (act === "clip") {
      player.stop();
      state.playing = false;
      state.solo = null;
      const main = document.getElementById("play");
      if (main) main.textContent = "播放";
      playSlice(button.dataset.start, button.dataset.end, button);
    }
    if (act === "line") {
      pauseDisc();
      const index = Number(button.dataset.i);
      const key = `${index}\n${button.dataset.say || ""}`;
      if (state.solo === key) halt();
      else {
        halt();
        state.solo = key;
        state.playing = true;
        speakLine(index, () => {
          state.playing = false;
          state.solo = null;
        }, button.dataset.say, button);
      }
    }
    if (act === "word") {
      pauseDisc();
      halt();
      player.speak(button.dataset.say, { onError: (message) => notice(message) });
    }
  }

  function onKey(event) {
    const tag = event.target.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    if (!state.unitId) return;
    if (event.code === "Space" && !event.target.closest("button")) {
      event.preventDefault();
      if (state.playing && state.solo == null) halt();
      else playFrom(0);
    }
  }

  async function init() {
    loadPrefs();
    document.body.addEventListener("click", onClick);
    document.addEventListener("disc-play", () => halt());
    document.addEventListener("keydown", onKey);
    document.getElementById("back").addEventListener("click", showCatalog);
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
    const res = await fetch("/api/course");
    if (!res.ok) {
      SogoBoot.fail();
      document.getElementById("app").innerHTML = `<p class="foot">课文还没准备好。在这个目录运行识别之后再刷新。</p>`;
      return;
    }
    state.course = await res.json();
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
