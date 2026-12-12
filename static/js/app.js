/* TaxLink — logika antarmuka
   Riwayat percakapan disimpan di sessionStorage sehingga hilang saat tab ditutup
   (sesuai rancangan: riwayat hanya tersimpan selama sesi aktif). */
(() => {
  "use strict";

  const STORE_KEY = "taxlink.conversations";
  const FAQ = [
    { icon: "bi-file-earmark-check", q: "Bagaimana cara melaporkan SPT Tahunan orang pribadi di Coretax?", hint: "Alur pelaporan" },
    { icon: "bi-box-arrow-in-right", q: "Saya pengguna DJP Online. Bagaimana cara mulai mengakses Coretax DJP?", hint: "Akses awal" },
    { icon: "bi-key", q: "Bagaimana cara mendapatkan kode otorisasi DJP?", hint: "Tanda tangan elektronik" },
  ];
  const STATUS_TAG = {
    refused: ["bi-slash-circle", "Di luar cakupan TaxLink"],
    fallback: ["bi-question-circle", "Informasi belum tersedia"],
    not_in_context: ["bi-question-circle", "Informasi belum tersedia"],
    error: ["bi-exclamation-triangle", "Layanan sibuk"],
  };
  const PLACEHOLDER = {
    tanya: "Tulis pertanyaan tentang pelaporan SPT Tahunan…",
    kamus: "Ketik istilah Coretax, misalnya Posting atau kode billing…",
  };

  const $ = (sel) => document.querySelector(sel);
  const el = {
    app: $("#app"), welcome: $("#welcome"), chat: $("#chat"), messages: $("#messages"),
    composer: $("#composer"), disclaimer: $("#disclaimer"), input: $("#input"), send: $("#btnSend"),
    slotWelcome: $("#composerSlotWelcome"), slotChat: $("#composerSlotChat"),
    kamusHint: $("#kamusHint"), faqList: $("#faqList"), chatTitle: $("#chatTitle"),
    historyList: $("#historyList"), historyEmpty: $("#historyEmpty"),
    btnKamus: $("#btnKamus"), kamusPanel: $("#kamusPanel"), kamusSearch: $("#kamusSearch"), kamusList: $("#kamusList"),
    btnSearch: $("#btnSearch"), searchWrap: $("#searchWrap"), searchInput: $("#searchInput"),
  };

  let conversations = load();
  let activeId = null;
  let mode = "tanya";
  let glossary = [];
  let busy = false;

  // ---------- penyimpanan sesi ----------
  function load() {
    try { return JSON.parse(sessionStorage.getItem(STORE_KEY)) || []; } catch { return []; }
  }
  function save() {
    try { sessionStorage.setItem(STORE_KEY, JSON.stringify(conversations)); } catch { /* abaikan */ }
  }
  const active = () => conversations.find((c) => c.id === activeId) || null;

  // ---------- utilitas ----------
  const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /** Baris tabel Markdown: mengandung "|" dan menghasilkan minimal dua sel. */
  const isTableRow = (line) => line.includes("|") && splitCells(line).length >= 2;
  const isTableSep = (line) => /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$/.test(line);
  function splitCells(line) {
    let s = line.trim();
    if (s.startsWith("|")) s = s.slice(1);
    if (s.endsWith("|")) s = s.slice(0, -1);
    return s.split("|").map((c) => c.trim());
  }
  /** Tabel: baris pertama = judul kolom; baris pemisah (|---|) boleh ada atau tidak. */
  function renderTable(rows) {
    const body = rows.filter((r) => !isTableSep(r)).map(splitCells);
    const width = Math.max(...body.map((r) => r.length));
    const cells = (r, tag) => Array.from({ length: width }, (_, i) => `<${tag}>${r[i] ?? ""}</${tag}>`).join("");
    const [head, ...rest] = body;
    return `<div class="tl-table-wrap"><table class="tl-table"><thead><tr>${cells(head, "th")}</tr></thead>` +
      `<tbody>${rest.map((r) => `<tr>${cells(r, "td")}</tr>`).join("")}</tbody></table></div>`;
  }

  /** Markdown ringan: paragraf, daftar bernomor/berpoin, tabel, **tebal**. Teks di-escape lebih dulu. */
  function renderMarkdown(text) {
    const lines = escapeHtml(text).split("\n");
    let html = "", list = null;
    const close = () => { if (list) { html += `</${list}>`; list = null; } };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].trim();
      // tabel: minimal dua baris tabel berurutan
      if (isTableRow(line) && i + 1 < lines.length && isTableRow(lines[i + 1].trim())) {
        close();
        const rows = [];
        while (i < lines.length && isTableRow(lines[i].trim())) rows.push(lines[i++].trim());
        i--;
        html += renderTable(rows);
        continue;
      }
      const ol = line.match(/^\d+[.)]\s+(.*)$/);
      const ul = line.match(/^[-*•]\s+(.*)$/);
      if (ol || ul) {
        const tag = ol ? "ol" : "ul";
        if (list !== tag) { close(); html += `<${tag}>`; list = tag; }
        html += `<li>${(ol || ul)[1]}</li>`;
      } else if (line === "") {
        close();
      } else {
        close();
        html += `<p>${line}</p>`;
      }
    }
    close();
    return html
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, "$1<em>$2</em>");
  }

  function autoGrow() {
    el.input.style.height = "auto";
    el.input.style.height = Math.min(el.input.scrollHeight, 200) + "px";
    el.send.disabled = busy || el.input.value.trim() === "";
  }

  // ---------- mode ----------
  function setMode(next) {
    mode = next;
    document.querySelectorAll(".tl-mode-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
    el.composer.classList.toggle("is-kamus", mode === "kamus");
    el.kamusHint.hidden = mode !== "kamus";
    el.input.placeholder = PLACEHOLDER[mode];
    el.input.focus();
  }

  // ---------- tampilan ----------
  function mountComposer(target) {
    if (el.composer.parentElement !== target) {
      target.appendChild(el.composer);
      target.appendChild(el.disclaimer);
    }
  }

  function render() {
    const conv = active();
    const hasMessages = conv && conv.messages.length > 0;
    el.welcome.classList.toggle("d-none", hasMessages);
    el.chat.classList.toggle("d-none", !hasMessages);
    mountComposer(hasMessages ? el.slotChat : el.slotWelcome);
    el.chatTitle.textContent = hasMessages ? conv.title : "";
    renderHistory();
    if (hasMessages) renderMessages(conv);
  }

  function renderHistory() {
    const q = el.searchInput.value.trim().toLowerCase();
    const items = conversations.filter((c) => c.messages.length && (!q || c.title.toLowerCase().includes(q)));
    el.historyList.innerHTML = "";
    el.historyEmpty.hidden = items.length > 0;
    el.historyEmpty.textContent = q ? "Tidak ada percakapan yang cocok." : "Belum ada percakapan pada sesi ini.";
    for (const c of items) {
      const li = document.createElement("li");
      li.className = "tl-history-item" + (c.id === activeId ? " active" : "");
      li.innerHTML = `${c.mode === "kamus" ? '<i class="bi bi-book tl-h-mode" title="Kamus Istilah"></i>' : ""}
        <span class="tl-h-title"></span>
        <button class="tl-h-del" title="Hapus percakapan" aria-label="Hapus percakapan"><i class="bi bi-x"></i></button>`;
      li.querySelector(".tl-h-title").textContent = c.title;
      li.addEventListener("click", () => { activeId = c.id; closeSidebar(); render(); });
      li.querySelector(".tl-h-del").addEventListener("click", (e) => {
        e.stopPropagation();
        conversations = conversations.filter((x) => x.id !== c.id);
        if (activeId === c.id) activeId = null;
        save(); render();
      });
      el.historyList.appendChild(li);
    }
  }

  function renderMessages(conv) {
    el.messages.innerHTML = "";
    for (const m of conv.messages) el.messages.appendChild(messageNode(m));
    scrollToEnd();
  }

  function messageNode(m) {
    const wrap = document.createElement("div");
    if (m.role === "user") {
      wrap.className = "tl-msg tl-msg-user";
      const b = document.createElement("div");
      b.className = "tl-bubble";
      b.textContent = m.text;
      wrap.appendChild(b);
      return wrap;
    }
    wrap.className = "tl-msg tl-msg-bot";
    let inner = "";
    if (m.typing) {
      inner = '<div class="tl-typing" aria-label="TaxLink sedang menyusun jawaban"><span></span><span></span><span></span></div>';
    } else {
      const tags = [];
      if (m.mode === "kamus") tags.push('<span class="tl-mode-tag"><i class="bi bi-book"></i>Kamus Istilah</span>');
      if (STATUS_TAG[m.status]) tags.push(`<span class="tl-mode-tag tl-tag-${m.status}"><i class="bi ${STATUS_TAG[m.status][0]}"></i>${STATUS_TAG[m.status][1]}</span>`);
      if (tags.length) inner += `<div class="tl-tags">${tags.join("")}</div>`;
      if (m.term) inner += `<div class="tl-term-card"><strong>${escapeHtml(m.term.istilah)}</strong><p>${escapeHtml(m.term.definisi)}</p></div>`;
      inner += renderMarkdown(m.text || "");
      if (m.status === "not_found") {
        const chips = (m.suggestions || []).map((s) => `<button class="tl-chip" data-kamus="${escapeHtml(s)}"><i class="bi bi-book"></i>${escapeHtml(s)}</button>`).join("");
        inner += `<div class="tl-chips">${chips}<button class="tl-chip tl-chip-ask" data-ask="${escapeHtml(m.query || "")}"><i class="bi bi-chat-dots"></i>Tanyakan ke TaxLink</button></div>`;
      }
      if (m.sources && m.sources.length) {
        inner += '<div class="tl-sources"><span class="tl-sources-label">Sumber:</span>' +
          m.sources.map((s) => `<a class="tl-source" href="${escapeHtml(s.url)}" target="_blank" rel="noopener"><i class="bi bi-link-45deg"></i>${escapeHtml(s.title)}</a>`).join("") +
          "</div>";
      }
    }
    wrap.innerHTML = `<img class="tl-avatar" src="/static/img/logo-mark.svg" alt="TaxLink"><div class="tl-body">${inner}</div>`;
    return wrap;
  }

  const scrollToEnd = () => { el.messages.scrollTop = el.messages.scrollHeight; };

  // ---------- percakapan ----------
  function newConversation() {
    const conv = { id: String(Date.now()), title: "Percakapan baru", mode, messages: [], createdAt: Date.now() };
    conversations.unshift(conv);
    activeId = conv.id;
    return conv;
  }

  async function send(text, sendMode = mode) {
    text = text.trim();
    if (!text || busy) return;
    let conv = active();
    if (!conv) conv = newConversation();
    if (!conv.messages.length) {
      conv.title = text.length > 48 ? text.slice(0, 48) + "…" : text;
      conv.mode = sendMode;
    }
    conv.messages.push({ role: "user", text, mode: sendMode });
    const pending = { role: "assistant", typing: true };
    conv.messages.push(pending);
    el.input.value = "";
    busy = true; autoGrow(); save(); render();

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, mode: sendMode }),
      });
      const data = await res.json().catch(() => null);
      if (!data || typeof data.answer !== "string") throw new Error(`HTTP ${res.status}`);
      Object.assign(pending, {
        typing: false, mode: sendMode, text: data.answer, sources: data.sources || [], status: data.status,
        term: data.term || null, suggestions: data.suggestions || [], query: text,
      });
    } catch (err) {
      Object.assign(pending, { typing: false, text: "Maaf, TaxLink belum dapat terhubung ke server. Pastikan server FastAPI berjalan, lalu coba lagi." });
      console.error(err);
    } finally {
      busy = false; save(); render(); autoGrow();
    }
  }

  // ---------- kamus istilah ----------
  async function loadGlossary() {
    try {
      const res = await fetch("/static/data/istilah.json");
      const data = await res.json();
      glossary = data.kategori;
    } catch { glossary = []; }
    renderGlossary();
  }

  function renderGlossary() {
    const q = el.kamusSearch.value.trim().toLowerCase();
    el.kamusList.innerHTML = "";
    let count = 0;
    for (const cat of glossary) {
      const terms = cat.istilah.filter((t) => !q || t.istilah.toLowerCase().includes(q) || t.definisi.toLowerCase().includes(q));
      if (!terms.length) continue;
      const head = document.createElement("div");
      head.className = "tl-kamus-cat";
      head.innerHTML = `<i class="bi ${escapeHtml(cat.ikon)}"></i>${escapeHtml(cat.nama)}`;
      el.kamusList.appendChild(head);
      for (const t of terms) {
        const b = document.createElement("button");
        b.className = "tl-kamus-term";
        b.textContent = t.istilah;
        b.title = t.definisi;
        b.addEventListener("click", () => {
          setMode("kamus");
          activeId = null;
          closeSidebar();
          send(t.istilah, "kamus");
        });
        el.kamusList.appendChild(b);
        count++;
      }
    }
    if (!count) el.kamusList.innerHTML = '<p class="tl-kamus-none">Istilah tidak ditemukan. Coba ketik di kolom chat dengan mode Kamus Istilah.</p>';
  }

  // ---------- FAQ ----------
  function renderFaq() {
    el.faqList.innerHTML = "";
    for (const f of FAQ) {
      const b = document.createElement("button");
      b.className = "tl-faq-item";
      b.innerHTML = `<span class="tl-faq-icon"><i class="bi ${f.icon}"></i></span>
        <span><span class="tl-faq-q"></span><small>${escapeHtml(f.hint)}</small></span>
        <i class="bi bi-arrow-right"></i>`;
      b.querySelector(".tl-faq-q").textContent = f.q;
      b.addEventListener("click", () => { setMode("tanya"); send(f.q, "tanya"); });
      el.faqList.appendChild(b);
    }
  }

  // ---------- sidebar (layar kecil) ----------
  const openSidebar = () => el.app.classList.add("sidebar-open");
  const closeSidebar = () => el.app.classList.remove("sidebar-open");

  // ---------- event ----------
  el.input.addEventListener("input", autoGrow);
  el.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(el.input.value); }
  });
  el.composer.addEventListener("submit", (e) => { e.preventDefault(); send(el.input.value); });
  el.messages.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-kamus], [data-ask]");
    if (!chip) return;
    if (chip.dataset.kamus) { setMode("kamus"); send(chip.dataset.kamus, "kamus"); }
    else { setMode("tanya"); send(`Apa yang dimaksud dengan ${chip.dataset.ask} di Coretax?`, "tanya"); }
  });
  document.querySelectorAll(".tl-mode-btn").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));

  $("#btnNewChat").addEventListener("click", () => { activeId = null; setMode("tanya"); closeSidebar(); render(); });
  el.btnKamus.addEventListener("click", () => {
    const open = el.kamusPanel.hidden;
    el.kamusPanel.hidden = !open;
    el.btnKamus.setAttribute("aria-expanded", String(open));
    if (open) el.kamusSearch.focus();
  });
  el.kamusSearch.addEventListener("input", renderGlossary);
  el.btnSearch.addEventListener("click", () => {
    el.searchWrap.classList.toggle("d-none");
    if (!el.searchWrap.classList.contains("d-none")) el.searchInput.focus();
    else { el.searchInput.value = ""; renderHistory(); }
  });
  el.searchInput.addEventListener("input", renderHistory);
  $("#btnOpenSidebar").addEventListener("click", openSidebar);
  $("#btnCloseSidebar").addEventListener("click", closeSidebar);
  $("#backdrop").addEventListener("click", closeSidebar);

  // ---------- mulai ----------
  renderFaq();
  loadGlossary();
  render();
  autoGrow();
})();
