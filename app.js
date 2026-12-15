/* مساعد المادة — نسخة المتصفح
   كل الحساب بيحصل على جهاز الزائر: قراءة PDF، تقطيع، TF-IDF، استرجاع، إجابة، كويز.
   مفيش سيرفر ومفيش مفتاح. */
(() => {
  "use strict";
  const PDFS = [
    { name: "lecture_01_ensemble_methods.pdf", url: "sample_docs/lecture_01_ensemble_methods.pdf" },
    { name: "lecture_02_pca_arabic.pdf", url: "sample_docs/lecture_02_pca_arabic.pdf" }
  ];
  const PRESETS = [
    "إيه الفرق بين bagging و boosting؟",
    "What is out-of-bag error?",
    "إيه خطوات حساب PCA عمليًا؟",
    "ليه لازم نوحّد المقاييس قبل PCA؟",
    "إيه الفرق بين LLE و PCA؟",
    "How does AdaBoost work?"
  ];
  const STOP = new Set(("a an the is are was were be been being of in on at to for with and or not no " +
    "do does did this that these those it its as by from what which who how why when where can could " +
    "should would will shall may might must than then so such about into over under between among " +
    "من في على عن إلى الى مع أو و لكن لا ما ماذا لماذا كيف متى اين أين هو هي هم ان أن إن كان كانت " +
    "يكون تكون هذا هذه ذلك تلك التي الذي الذين كل بعض غير بين عند قد لقد ثم حتى إذا اذا كما أيضا أيضاً " +
    "قبل بعد فوق تحت اي أي إيه ايه فيه فيها بي بيه ليه ليش").split(/\s+/));

  const $ = (s) => document.querySelector(s);
  const el = (t, c, txt) => { const n = document.createElement(t); if (c) n.className = c; if (txt != null) n.textContent = txt; return n; };

  // ---------- نص عربي ----------
  const AR_DIAC = /[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]/g;
  function normalize(s) {
    return (s || "").replace(AR_DIAC, "")
      .replace(/[أإآٱ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه")
      .replace(/ؤ/g, "و").replace(/ئ/g, "ي").replace(/[ـ]/g, "")
      .replace(/[\u061F?\u060C,\u061B;:.!\u2026()\[\]{}"'“”«»\u00b7]/g, " ")
      .toLowerCase().replace(/\s+/g, " ").trim();
  }
  const hasArabic = (s) => /[\u0600-\u06FF]/.test(s || "");
  const WORD_RE = /[\u0600-\u06FF]+|[A-Za-z][A-Za-z0-9_'-]*|\d+/g;

  const LIG = { "\uFB00": "ff", "\uFB01": "fi", "\uFB02": "fl", "\uFB03": "ffi", "\uFB04": "ffl", "\uFB05": "st", "\uFB06": "st" };
  function itemsToText(items) {
    let out = "";
    let prev = null;
    for (const it of items) {
      const str = it.str || "";
      if (!str) continue;
      if (prev) {
        const sameLine = Math.abs(it.transform[5] - prev.transform[5]) < 1.5;
        const gap = it.transform[4] - (prev.transform[4] + (prev.width || 0));
        const asciiJoin = sameLine && gap < 1.3 && /[A-Za-z]$/.test(prev.str) && /^[A-Za-z]/.test(str);
        if (!asciiJoin) out += " ";
      }
      out += str;
      prev = it;
    }
    return out;
  }

  function cleanText(t) {
    let s0 = (t || "").replace(/[\uFB00-\uFB06]/g, (m) => LIG[m] || m);
    try { s0 = s0.normalize("NFKC"); } catch (e) {}
    // pdf.js sometimes inserts a space inside a word right after an fi/fl/ff ligature ("overfi t")
    s0 = s0.replace(/([A-Za-z]*)(fi|fl|ff|ffi|ffl)\s+([a-z]{1,5})\b/g, (m, a, lig, tail) =>
      (a + lig).length >= 2 ? a + lig + tail : m);
    return s0
      .replace(/\r/g, "\n")
      .replace(/[\uFB50-\uFDFF\uFE70-\uFEFF]/g, (m) => m) // presentation forms kept; normalize() handles them
      .replace(/[ \t]+/g, " ")
      .replace(/\n{3,}/g, "\n\n").trim();
  }
  function joinWrapped(t) {
    const out = [];
    const endsSent = /[.!?:؟;؛،,)\]]$|\b(and|or|of|the|to|in|for|with)$/i;
    for (const raw of t.split("\n")) {
      const line = raw.trim();
      if (!line) { if (out.length && out[out.length - 1] !== "") out.push(""); continue; }
      const prev = out[out.length - 1];
      if (prev && prev !== "" && !endsSent.test(prev) && prev.length >= 45 && !/^\s*(\d+[.)]|[-•*])/.test(line)) {
        out[out.length - 1] = prev + " " + line;
      } else out.push(line);
    }
    return out.join("\n");
  }
  function splitSentences(t) {
    const parts = t.split(/(?<=[.!?؟])\s+|\n+/);
    return parts.map((s) => s.trim()).filter((s) => s.length >= 18 && WORD_RE.test(s));
  }

  // ---------- فهرسة TF-IDF ----------
  function termsOf(text) {
    const norm = normalize(text);
    const words = norm.match(WORD_RE) || [];
    const out = [];
    for (let i = 0; i < words.length; i++) {
      const w = words[i];
      if (!STOP.has(w) && w.length >= 2) out.push("w:" + w);
      if (i + 1 < words.length) {
        const b = w + " " + words[i + 1];
        if (w.length >= 2 || words[i + 1].length >= 2) out.push("b:" + b);
      }
      if (w.length >= 3) {
        for (let n = 3; n <= 5; n++) {
          for (let j = 0; j + n <= w.length; j++) out.push("c:" + w.slice(j, j + n));
        }
      }
    }
    return out;
  }
  function vecOf(terms, idf) {
    const tf = new Map();
    for (const t of terms) tf.set(t, (tf.get(t) || 0) + 1);
    const v = new Map();
    let norm = 0;
    for (const [t, c] of tf) {
      const w = (1 + Math.log(c)) * (idf.get(t) || 1);
      v.set(t, w); norm += w * w;
    }
    norm = Math.sqrt(norm) || 1;
    for (const [t, w] of v) v.set(t, w / norm);
    return v;
  }
  function cosine(a, b) {
    let s = 0;
    const [x, y] = a.size <= b.size ? [a, b] : [b, a];
    for (const [t, w] of x) { const u = y.get(t); if (u) s += w * u; }
    return s;
  }

  const state = { pages: [], chunks: [], idf: new Map(), vectors: [], ready: false, quiz: null, stats: null };

  function buildIndex(pages) {
    const chunks = [];
    for (const p of pages) {
      const sents = splitSentences(p.text);
      let buf = [];
      let len = 0;
      const push = () => {
        if (!buf.length) return;
        chunks.push({ doc: p.doc, page: p.page, text: buf.join(" ").trim(), sents: buf.slice() });
        buf = []; len = 0;
      };
      for (const s of sents) {
        buf.push(s); len += s.length;
        if (len >= 420) push();
      }
      push();
    }
    const df = new Map();
    const docs = chunks.map((c) => termsOf(c.text));
    for (const terms of docs) {
      for (const t of new Set(terms)) df.set(t, (df.get(t) || 0) + 1);
    }
    const N = chunks.length || 1;
    const idf = new Map();
    for (const [t, d] of df) idf.set(t, Math.log((N + 1) / (d + 0.5)) + 1);
    state.chunks = chunks; state.idf = idf;
    state.vectors = docs.map((t) => vecOf(t, idf));
  }

  function intentOf(qn) {
    if (/خطوات|ازاي|إزاي|كيف|steps?|how (do|does|to|can|is)|process/.test(qn)) return "steps";
    if (/الفرق|فرق|مقارنه|difference|compare|versus|\bvs\b/.test(qn)) return "cmp";
    if (/^(what is|what are|ايه هو|ايه هي|ما هو|ما هي|define|تعريف|يعني ايه)/.test(qn)) return "def";
    if (/ليه|ليش|why|امتى|إمتى|when|حدود|limits?|مشاكل|problems?/.test(qn)) return "why";
    return null;
  }
  const INTENT_MARKERS = {
    steps: /خطوات|الخطوه|اولا|اول|بعدها|ثم |نبدا|الخطوه|step|first|then|next|process/,
    cmp: /مقارنه|الفرق|difference|compare|versus|comparison/,
    why: /لان|لأن|عشان|بسبب|لذلك|حدود|مش سهل|because|therefore|limits?|drawback|fails?/
  };

  function search(query, k = 4) {
    const qn = normalize(query);
    const intent = intentOf(qn);
    const qTerms = termsOf(query);
    const qv = vecOf(qTerms, state.idf);
    const rare = [...new Set(qTerms.filter((t) => t.startsWith("w:") && (state.idf.get(t) || 0) > 1.6))];
    const scored = state.vectors.map((v, i) => {
      let cover = 0;
      if (rare.length) {
        const terms = new Set(termsOf(state.chunks[i].text));
        for (const t of rare) if (terms.has(t)) cover++;
        cover = cover / rare.length;
      }
      let bonus = 0.35 * cover;
      const ctext = state.chunks[i].text;
      if (intent && INTENT_MARKERS[intent] && INTENT_MARKERS[intent].test(normalize(ctext))) bonus += 0.18;
      if (intent === "def") {
        const headWords = new Set((normalize(ctext).slice(0, 90).match(WORD_RE) || []));
        for (const t of qTerms) if (t.startsWith("w:") && headWords.has(t.slice(2))) { bonus += 0.22; break; }
      }
      if (intent === "cmp") {
        const cn = normalize(ctext);
        if (/مقارنه|comparison|المقارنه/.test(cn)) bonus += 0.25;
      }
      return { i, score: cosine(qv, v) + bonus };
    });
    scored.sort((a, b) => b.score - a.score);
    return scored.slice(0, k).filter((s) => s.score > 0.01)
      .map((s) => ({ ...state.chunks[s.i], score: s.score }));
  }

  function answerFor(query) {
    const hits = search(query, 4);
    if (!hits.length) return { items: [], text: "لم أجد في المحاضرات ما يجيب عن هذا السؤال. جرّب صياغة أخرى بكلمات من السلايدات.", hits: [], engine: "استرجاع" };
    const qTerms = new Set(termsOf(query).filter((t) => t.startsWith("w:")).map((t) => t.slice(2)));
    const cand = [];
    hits.forEach((h, rank) => {
      h.sents.forEach((s, si) => {
        const words = (normalize(s).match(WORD_RE) || []);
        let overlap = 0;
        for (const w of words) if (qTerms.has(w)) overlap += (state.idf.get("w:" + w) || 1);
        const score = overlap * 2 + (1 / (rank + 1)) * 0.6 - si * 0.08;
        if (s.length >= 20) cand.push({ s, score, overlap, doc: h.doc, page: h.page });
      });
    });
    const withOverlap = cand.filter((c) => c.overlap > 0);
    const ranked = (withOverlap.length ? withOverlap : cand).sort((a, b) => b.score - a.score);
    cand.length = 0; cand.push(...ranked);
    const seen = new Set();
    const picked = [];
    for (const c of cand) {
      const key = c.s.slice(0, 40);
      if (seen.has(key)) continue;
      seen.add(key); picked.push(c);
      if (picked.length >= 3) break;
    }
    const items = picked.map((c) => ({ text: c.s, doc: c.doc, page: c.page }));
    return { items, hits, engine: `استرجاع محلي · أفضل تشابه ${hits[0].score.toFixed(3)}` };
  }

  // ---------- كويز ----------
  function mulberry(seed) { return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function keywords() {
    const freq = new Map();
    for (const c of state.chunks) {
      for (const w of (c.text.match(WORD_RE) || [])) {
        const n = normalize(w);
        if (n.length < 4 || STOP.has(n) || /^\d+$/.test(n)) continue;
        if (!state.idf.has("w:" + n)) continue;
        freq.set(n, (freq.get(n) || 0) + 1);
      }
    }
    return [...freq.entries()].filter(([, c]) => c >= 1)
      .sort((a, b) => (state.idf.get("w:" + b[0]) || 0) - (state.idf.get("w:" + a[0]) || 0)).map(([w]) => w);
  }
  function buildQuiz(n, seed) {
    const rng = mulberry(seed);
    const kws = keywords();
    const out = [];
    const used = new Set();
    const pool = state.chunks.slice();
    for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(rng() * (i + 1)); [pool[i], pool[j]] = [pool[j], pool[i]]; }
    for (const chunk of pool) {
      if (out.length >= n) break;
      for (const sent of chunk.sents) {
        if (out.length >= n) break;
        if (sent.length < 60) continue;
        const words = sent.match(WORD_RE) || [];
        const cands = words.filter((w) => { const nw = normalize(w); return nw.length >= 4 && !STOP.has(nw) && state.idf.has("w:" + nw) && !used.has(nw); });
        if (!cands.length) continue;
        const term = cands[Math.floor(rng() * cands.length)];
        const norm = normalize(term);
        const stem = sent.replace(new RegExp(term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")), "______");
        if (!stem.includes("______")) continue;
        const arabic = hasArabic(term);
        const distract = kws.filter((k) => k !== norm && hasArabic(k) === arabic && k.length >= 3 && k !== norm)
          .sort(() => rng() - 0.5).slice(0, 3);
        if (distract.length < 3) continue;
        const opts = [term, ...distract].sort(() => rng() - 0.5);
        out.push({ stem: stem.slice(0, 260), options: opts, answer: term, doc: chunk.doc, page: chunk.page });
        used.add(norm);
      }
    }
    return out;
  }

  // ---------- IndexedDB: محاضرات المستخدم ----------
  const DB_NAME = "ca_docs_v1", STORE = "docs";
  function idb() {
    return new Promise((res, rej) => {
      const r = indexedDB.open(DB_NAME, 1);
      r.onupgradeneeded = () => { const db = r.result; if (!db.objectStoreNames.contains(STORE)) db.createObjectStore(STORE, { keyPath: "id" }); };
      r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
    });
  }
  async function idbAll() {
    try { const db = await idb(); return await new Promise((res) => { const q = db.transaction(STORE, "readonly").objectStore(STORE).getAll(); q.onsuccess = () => res(q.result || []); q.onerror = () => res([]); }); }
    catch { return []; }
  }
  async function idbPut(rec) {
    try { const db = await idb(); return await new Promise((res) => { const st = db.transaction(STORE, "readwrite").objectStore(STORE); const q = st.put(rec); q.onsuccess = () => res(true); q.onerror = () => res(false); }); }
    catch { return false; }
  }
  async function idbDel(id) {
    try { const db = await idb(); return await new Promise((res) => { const st = db.transaction(STORE, "readwrite").objectStore(STORE); const q = st.delete(id); q.onsuccess = () => res(true); q.onerror = () => res(false); }); }
    catch { return false; }
  }

  async function pagesFromArrayBuffer(name, buf) {
    const pdf = await pdfjsLib.getDocument({ data: buf }).promise;
    const out = [];
    for (let p = 1; p <= pdf.numPages; p++) {
      const page = await pdf.getPage(p);
      const content = await page.getTextContent();
      let text = itemsToText(content.items);
      out.push({ doc: name, page: p, text: joinWrapped(cleanText(text)) });
    }
    return out;
  }

  function reindex() {
    buildIndex(state.pages);
    state.ready = state.pages.length > 0;
    $("#askBtn").disabled = !state.ready;
    $("#genQuiz").disabled = !state.ready;
    setStatus(`جاهز · ${state.pages.length} صفحة`, "ok");
    renderDocs(); renderDash();
  }

  // ---------- تخزين محلي ----------
  const LS_Q = "ca_questions_v1", LS_T = "ca_todos_v1";
  const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) || d; } catch { return d; } };
  const save = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
  let questions = load(LS_Q, []);
  let todos = load(LS_T, []);

  function renderDash() {
    $("#cFiles").textContent = new Set(state.pages.map((p) => p.doc)).size || "—";
    $("#cPages").textContent = state.pages.length || "—";
    $("#cChunks").textContent = state.chunks.length || "—";
    $("#cQ").textContent = questions.length;
    const rec = $("#recent");
    rec.innerHTML = "";
    if (!questions.length) rec.appendChild(el("li", "muted", "لسه مفيش أسئلة."));
    questions.slice().reverse().slice(0, 6).forEach((q) => {
      const li = el("li");
      const box = el("div"); box.style.flex = "1";
      box.appendChild(el("div", "", q.text));
      box.appendChild(el("div", "meta", `${q.doc || "—"} · ${new Date(q.ts).toLocaleString("ar-EG", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" })}`));
      li.appendChild(box);
      const b = el("button", "", "+");
      b.title = "حوّلها لمهمة"; b.setAttribute("aria-label", "حوّل السؤال لمهمة");
      b.onclick = () => { addTodo("أراجع: " + q.text); switchTab("todo"); };
      li.appendChild(b);
      rec.appendChild(li);
    });
    const cov = $("#coverage");
    cov.innerHTML = "";
    const counts = new Map();
    questions.forEach((q) => { if (q.doc) counts.set(q.doc, (counts.get(q.doc) || 0) + 1); });
    if (!counts.size) cov.appendChild(el("li", "muted", "هيظهر بعد أول سؤال."));
    [...counts.entries()].sort((a, b) => b[1] - a[1]).forEach(([doc, n]) => {
      const li = el("li"); li.appendChild(el("span", "", doc));
      li.appendChild(el("span", "meta", `${n} سؤال`)); cov.appendChild(li);
    });
  }

  function renderTodos() {
    const ul = $("#todos"); ul.innerHTML = "";
    if (!todos.length) { ul.appendChild(el("li", "muted", "مفيش مهام. أضف واحدة من فوق.")); return; }
    todos.forEach((t) => {
      const li = el("li", t.done ? "done" : "");
      const b1 = el("button", "", t.done ? "✓" : "○");
      b1.setAttribute("aria-label", "تحديد كخلصت");
      b1.onclick = () => { t.done = !t.done; save(LS_T, todos); renderTodos(); };
      const txt = el("span", "txt", t.text);
      const del = el("button", "", "✕");
      del.setAttribute("aria-label", "مسح");
      del.onclick = () => { todos = todos.filter((x) => x.id !== t.id); save(LS_T, todos); renderTodos(); };
      li.append(b1, txt, del); ul.appendChild(li);
    });
  }
  function addTodo(text) {
    if (!text || !text.trim()) return;
    todos.push({ id: Date.now() + Math.random(), text: text.trim(), done: false });
    save(LS_T, todos); renderTodos();
  }

  // ---------- واجهة ----------
  function switchTab(name) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".pane").forEach((p) => p.classList.toggle("active", p.id === "pane-" + name));
    if (name === "dash") renderDash();
    if (name === "todo") renderTodos();
  }
  function setStatus(text, cls) { const s = $("#status"); s.textContent = text; s.className = "status " + (cls || ""); }

  function renderAnswer(q, res) {
    const box = $("#answer");
    box.classList.remove("empty");
    box.innerHTML = "";
    const h = el("p", "q-echo", "س: " + q); box.appendChild(h);
    if (res.items && res.items.length) {
      res.items.forEach((it) => {
        const b = el("div", "bullet");
        b.setAttribute("dir", "auto");
        b.textContent = it.text;
        const src = el("div", "bsrc");
        src.setAttribute("dir", "auto");
        src.textContent = `${it.doc} — صفحة ${it.page}`;
        box.appendChild(b); box.appendChild(src);
      });
    } else {
      const body = el("div"); body.textContent = res.text || ""; box.appendChild(body);
    }
    const eng = el("div", "src", res.engine); box.appendChild(eng);
    const src = $("#sources"); src.innerHTML = "";
    if (res.hits && res.hits.length) {
      const d = document.createElement("details"); d.className = "srcbox";
      const s = document.createElement("summary"); s.textContent = `المصادر (${res.hits.length} مقطع)`;
      d.appendChild(s);
      res.hits.forEach((h2) => {
        const p = document.createElement("p");
        p.textContent = `${h2.doc} — صفحة ${h2.page} · تشابه ${h2.score.toFixed(3)}\n${h2.text.slice(0, 220)}…`;
        p.style.whiteSpace = "pre-wrap"; d.appendChild(p);
      });
      src.appendChild(d);
    }
    const top = res.hits && res.hits[0];
    questions.push({ text: q, doc: top ? top.doc : null, page: top ? top.page : null, ts: Date.now() });
    save(LS_Q, questions);
  }

  async function ask(q) {
    if (!state.ready || !q.trim()) return;
    $("#answer").classList.add("empty");
    $("#answer").textContent = "بيدوّر في المحاضرات…";
    $("#sources").innerHTML = "";
    await new Promise((r) => setTimeout(r, 10));
    const res = answerFor(q.trim());
    renderAnswer(q.trim(), res);
  }

  function renderQuiz(qs) {
    const box = $("#quiz"); box.innerHTML = "";
    $("#quizResult").hidden = true; $("#gradeQuiz").hidden = !qs.length;
    if (!qs.length) { box.appendChild(el("div", "answer empty", "مفيش أسئلة اتولدت. جرّب تضغط الزرار تاني.")); return; }
    qs.forEach((q, i) => {
      const d = el("div", "q");
      d.appendChild(el("div", "stem", `${i + 1}. ${q.stem}`));
      q.options.forEach((o) => {
        const lab = el("label", "opt");
        const inp = document.createElement("input");
        inp.type = "radio"; inp.name = "q" + i; inp.value = o;
        lab.append(inp, el("span", "", o)); d.appendChild(lab);
      });
      d.appendChild(el("div", "src", `${q.doc} — صفحة ${q.page}`));
      box.appendChild(d);
    });
  }

  function gradeQuiz() {
    if (!state.quiz) return;
    let ok = 0;
    state.quiz.forEach((q, i) => {
      const sel = document.querySelector(`input[name="q${i}"]:checked`);
      if (sel && sel.value === q.answer) ok++;
    });
    const r = $("#quizResult");
    r.hidden = false;
    r.className = "result" + (ok === state.quiz.length ? "" : " bad");
    r.textContent = `نتيجتك: ${ok} من ${state.quiz.length}` + (ok === state.quiz.length ? " 🎉" : "");
  }

  // ---------- تحميل ----------
  async function extractPdf(item, onPage) {
    const task = pdfjsLib.getDocument(item.url);
    const pdf = await task.promise;
    const out = [];
    for (let p = 1; p <= pdf.numPages; p++) {
      const page = await pdf.getPage(p);
      const content = await page.getTextContent();
      let text = itemsToText(content.items);
      text = joinWrapped(cleanText(text));
      out.push({ doc: item.name, page: p, text });
      if (onPage) onPage(p, pdf.numPages);
    }
    return out;
  }

  async function boot() {
    if (typeof pdfjsLib === "undefined") { setStatus("مكتبة PDF مش محمّلة", ""); return; }
    pdfjsLib.GlobalWorkerOptions.workerSrc = "vendor/pdf.worker.min.js";
    const prog = el("div", "progress"); prog.innerHTML = "<i></i>";
    $("#answer").before(prog);
    let done = 0, total = 0;
    try {
      const perDoc = [];
      for (const item of PDFS) {
        const pages = await extractPdf(item, () => { done++; prog.firstChild.style.width = total ? Math.min(100, (done / total) * 100) + "%" : "30%"; });
        total += pages.length; done = done; perDoc.push(...pages);
        prog.firstChild.style.width = "60%";
      }
      const saved = await idbAll();
      for (const rec of saved) perDoc.push(...rec.pages);
      state.pages = perDoc;
      buildIndex(perDoc);
      state.ready = true;
      prog.remove();
      setStatus(`جاهز · ${perDoc.length} صفحة`, "ok");
      $("#askBtn").disabled = false;
      $("#genQuiz").disabled = false;
      renderDocs(); renderDash(); renderTodos();
      document.querySelectorAll(".chip").forEach((c) => (c.disabled = false));
    } catch (e) {
      prog.remove();
      setStatus("حصلت مشكلة في التحميل", "");
      $("#answer").textContent = "مش قادر أقرا الـPDF: " + e.message;
    }
  }

  async function renderUploaded() {
    const box = $("#docList");
    const saved = await idbAll();
    box.querySelectorAll(".docline").forEach((n) => n.remove());
    saved.forEach((rec) => {
      const line = el("div", "docline");
      const t = el("span", "", `${rec.name} — ${rec.pages.length} صفحة`);
      const del = el("button", "", "✕");
      del.setAttribute("aria-label", "امسح المحاضرة");
      del.onclick = async () => {
        await idbDel(rec.id);
        state.pages = state.pages.filter((p) => p.doc !== rec.name);
        reindex(); renderUploaded();
        $("#uploadStatus").textContent = `اتمسحت: ${rec.name}`;
      };
      line.append(t, del);
      box.prepend(line);
    });
  }

  async function handleFiles(files) {
    const list = [...files].filter((f) => /pdf$/i.test(f.type) || /\.pdf$/i.test(f.name));
    if (!list.length) return;
    const st = $("#uploadStatus");
    for (const f of list) {
      st.textContent = `بيقرا ${f.name}…`;
      try {
        const buf = await f.arrayBuffer();
        const pages = await pagesFromArrayBuffer(f.name, buf);
        if (!pages.length) { st.textContent = `${f.name}: مفيش نص مقروء (يمكن سكان صورة).`; continue; }
        state.pages = state.pages.filter((p) => p.doc !== f.name).concat(pages);
        reindex();
        await idbPut({ id: f.name, name: f.name, pages, ts: Date.now() });
        await renderUploaded();
        st.textContent = `اتضاف: ${f.name} (${pages.length} صفحة)`;
      } catch (e) {
        st.textContent = `مش قادر أقرا ${f.name}: ${e.message}`;
      }
    }
    $("#pdfInput").value = "";
  }

  function renderDocs() {
    const box = $("#docList"); box.innerHTML = "";
    const byDoc = new Map();
    state.pages.forEach((p) => { if (!byDoc.has(p.doc)) byDoc.set(p.doc, []); byDoc.get(p.doc).push(p); });
    [...byDoc.entries()].forEach(([doc, pages]) => {
      const d = document.createElement("details"); d.className = "srcbox";
      const s = document.createElement("summary"); s.textContent = `${doc} — ${pages.length} صفحة`;
      d.appendChild(s);
      pages.forEach((p) => {
        const t = document.createElement("p");
        t.textContent = `صفحة ${p.page}: ${p.text.slice(0, 180)}…`;
        d.appendChild(t);
      });
      box.appendChild(d);
    });
    renderUploaded();
  }

  // ---------- ربط ----------
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  const chips = $("#chips");
  PRESETS.forEach((q) => {
    const c = el("button", "chip", q);
    c.onclick = () => { $("#q").value = q; ask(q); };
    chips.appendChild(c);
  });
  $("#askForm").addEventListener("submit", (e) => { e.preventDefault(); ask($("#q").value); });
  $("#genQuiz").addEventListener("click", () => {
    const n = +$("#nq").value;
    state.quiz = buildQuiz(n, Math.floor(Math.random() * 100000));
    renderQuiz(state.quiz);
  });
  $("#gradeQuiz").addEventListener("click", gradeQuiz);
  $("#nq").addEventListener("input", (e) => { $("#nqVal").textContent = e.target.value; });
  $("#todoForm").addEventListener("submit", (e) => { e.preventDefault(); addTodo($("#todoInput").value); $("#todoInput").value = ""; });
  $("#pdfInput").addEventListener("change", (e) => handleFiles(e.target.files));
  $("#clearStats").addEventListener("click", () => { questions = []; save(LS_Q, questions); renderDash(); });

  window.__ca = { state, search, answerFor, termsOf, buildIndex };
  boot();
})();
