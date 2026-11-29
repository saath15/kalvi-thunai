// Kalvi Thunai main screen: Material 3 shell (app bar, nav bar, sheets, snackbar), the orb,
// live captions, topic chips from GET /topics, the idea map and the Talk button.
// Public API for the later state machine: window.kalvi (see the bottom of this file).
(() => {
  "use strict";

  const ORB_LABELS = {
    idle: "Ready",
    listening: "Listening",
    thinking: "Thinking",
    teaching: "You are the teacher",
    speaking: "Speaking",
  };
  const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  const $ = (id) => document.getElementById(id);
  const body = document.body;
  const learn = $("v-learn");
  const orb = $("orb");
  const orbLabel = $("orb-label");
  const who = $("who");
  const line = $("line");
  const partial = $("partial");
  const talk = $("talk");
  const talkText = $("talk-text");
  const talkIcon = $("talk-icon");
  const interrupt = $("interrupt");
  const banner = $("banner");
  const demoToggle = $("demo-toggle");
  const sheet = $("sheet");
  const sheetBody = $("sheet-body");
  const snackEl = $("snack");

  const el = (tag, attrs = {}, ...kids) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v);
    }
    for (const kid of kids) if (kid != null) node.append(kid);
    return node;
  };
  const icon = (name, cls = "ic") => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", cls);
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#i-${name}`);
    svg.appendChild(use);
    return svg;
  };

  // ---- ripple / state layer ---------------------------------------------------------------
  document.addEventListener("pointerdown", (ev) => {
    const target = ev.target.closest(".micfab, .chip, .btn, .map-card, .interrupt, .nb, .ditem");
    if (!target || reduceMotion()) return;
    const r = target.getBoundingClientRect();
    const size = Math.max(r.width, r.height) * 2;
    const dot = el("span", { class: "ripple" });
    dot.style.width = dot.style.height = `${size}px`;
    dot.style.left = `${ev.clientX - r.left - size / 2}px`;
    dot.style.top = `${ev.clientY - r.top - size / 2}px`;
    target.appendChild(dot);
    setTimeout(() => dot.remove(), 500);
  });

  // ---- orb + captions ---------------------------------------------------------------------
  let orbState = "idle";
  function setOrb(state) {
    if (!(state in ORB_LABELS)) state = "idle";
    orbState = state;
    orb.dataset.state = state;
    learn.dataset.state = state;
    orb.setAttribute("aria-label", ORB_LABELS[state]);
    orbLabel.textContent = ORB_LABELS[state];
  }

  // Tamil text with English (Latin script) terms highlighted.
  function rich(text) {
    const frag = document.createDocumentFragment();
    const re = /[A-Za-z][A-Za-z'\-]*(?:\s+[A-Za-z][A-Za-z'\-]*)*/g;
    let last = 0;
    for (const m of text.matchAll(re)) {
      if (m.index > last) frag.append(text.slice(last, m.index));
      frag.append(el("span", { class: "term", text: m[0] }));
      last = m.index + m[0].length;
    }
    if (last < text.length) frag.append(text.slice(last));
    return frag;
  }

  function setWho(kind) {
    who.replaceChildren(
      icon(kind === "you" ? "person" : "eco", "ic sm"),
      el("span", { text: kind === "you" ? "You" : "Kalvi Thunai" })
    );
  }

  // kind: hint | notice | app | final | partial
  function setCaption(text, kind = "app") {
    const mine = kind === "final" || kind === "partial";
    setWho(mine ? "you" : "app");
    if (kind === "partial") {
      partial.replaceChildren(rich(text));
      partial.hidden = !text;
      return;
    }
    partial.hidden = true;
    line.className = "line" + (kind === "hint" || kind === "notice" ? ` ${kind}` : "");
    line.replaceChildren(kind === "hint" || kind === "notice" ? text : rich(text));
  }

  // ---- snackbar, burst, shake -------------------------------------------------------------
  let snackTimer = 0;
  function snack(text, ms = 3200) {
    snackEl.textContent = text;
    snackEl.classList.add("show");
    clearTimeout(snackTimer);
    snackTimer = setTimeout(() => snackEl.classList.remove("show"), ms);
  }

  function burst(originEl) {
    if (reduceMotion()) return;
    const box = $("burst");
    const o = (originEl || orb).getBoundingClientRect();
    const x0 = o.left + o.width / 2;
    const y0 = o.top + o.height / 2;
    for (let k = 0; k < 22; k++) {
      const leaf = el("i");
      leaf.style.left = `${x0}px`;
      leaf.style.top = `${y0}px`;
      leaf.style.background = k % 3 ? "var(--md-sys-color-primary)" : "#8fd88a";
      box.appendChild(leaf);
      const dx = (Math.random() - 0.5) * 260;
      const dy = -60 - Math.random() * 160;
      const anim = leaf.animate(
        [
          { transform: "translate(0,0) rotate(0)", opacity: 1 },
          { transform: `translate(${dx}px,${dy}px) rotate(${Math.random() * 360}deg)`, opacity: 0 },
        ],
        { duration: 1100 + Math.random() * 500, easing: "cubic-bezier(.2,0,0,1)" }
      );
      anim.onfinish = () => leaf.remove();
    }
  }

  function shake(target = talk) {
    if (reduceMotion()) return;
    target.classList.remove("shake");
    void target.offsetWidth;
    target.classList.add("shake");
    setTimeout(() => target.classList.remove("shake"), 450);
  }

  // ---- bottom sheet -----------------------------------------------------------------------
  function openSheet(...children) {
    sheetBody.replaceChildren(...children);
    sheet.removeAttribute("inert");
    sheet.setAttribute("aria-hidden", "false");
    closeDrawer();
    body.classList.add("sheet-open");
    const first = sheetBody.querySelector("button");
    if (first) setTimeout(() => first.focus({ preventScroll: true }), 50);
  }
  function closeSheet() {
    body.classList.remove("sheet-open");
    sheet.setAttribute("aria-hidden", "true");
    sheet.setAttribute("inert", "");
  }
  const drawer = $("drawer");
  function openDrawer() {
    drawer.removeAttribute("inert");
    body.classList.add("drawer-open");
  }
  function closeDrawer() {
    body.classList.remove("drawer-open");
    drawer.setAttribute("inert", "");
  }
  $("menu-btn").addEventListener("click", openDrawer);
  $("scrim").addEventListener("click", () => { closeSheet(); closeDrawer(); });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { closeSheet(); closeDrawer(); } });

  // ---- status banner + demo switch --------------------------------------------------------
  let status = null;
  function renderStatus(s) {
    status = s;
    demoToggle.checked = !!s.demo_mode;
    const missing = [];
    if (!s.keys.sarvam) missing.push("Sarvam");
    if (!s.keys.gemini) missing.push("Gemini");
    if (!missing.length) {
      banner.hidden = true;
      return;
    }
    // Features that need a key say so instead of failing quietly.
    const mode = s.demo_mode ? "Demo mode is on." : "Demo mode is off.";
    banner.replaceChildren(
      icon("key"),
      el("span", { text: `Key not set: ${missing.join(", ")}. Features that need it are off. ${mode}` })
    );
    banner.hidden = false;
  }

  async function loadStatus() {
    try {
      const res = await fetch("/health");
      renderStatus(await res.json());
      if (!status.keys.sarvam) snack("Key not set: voice needs SARVAM_API_KEY");
    } catch (err) {
      banner.replaceChildren(el("span", { text: "Cannot reach the server." }));
      banner.hidden = false;
    }
  }

  demoToggle.addEventListener("change", async () => {
    try {
      const res = await fetch("/api/demo-mode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ on: demoToggle.checked }),
      });
      renderStatus(await res.json());
      snack(demoToggle.checked ? "Demo mode on" : "Demo mode off", 1800);
    } catch (err) {
      loadStatus();
    }
  });

  // ---- topics -----------------------------------------------------------------------------
  let topics = [];
  let selected = null;

  function selectTopic(topic) {
    selected = topic;
    for (const chip of $("topic-cards").children) {
      chip.classList.toggle("sel", chip.dataset.topicId === topic.id);
    }
  }

  function openTopicSheet(topic) {
    openSheet(
      el("h3", { id: "sheet-title", text: "Is this your lesson?" }),
      el(
        "div",
        { class: "card" },
        el("h3", {}, icon("book"), el("span", { text: topic.title_en }),
          el("span", { class: "ta", text: topic.title_ta, style: "font-weight:400;font-size:14px" })),
        el("p", { text: `Class ${topic.class} · chapter ${topic.chapter} · page ${topic.page}` })
      ),
      el(
        "div",
        { class: "row" },
        buttonEl("btn", "ஆமா · Yes, start", () => {
          closeSheet();
          selectTopic(topic);
          if (!voiceActive) toggleTalk();
        }),
        buttonEl("btn tonal", "வேற · Another topic", () => {
          closeSheet();
          snack("Pick another topic below");
        })
      )
    );
  }

  function buttonEl(cls, text, onClick) {
    const b = el("button", { class: cls, type: "button", text });
    b.addEventListener("click", onClick);
    return b;
  }

  async function loadTopics() {
    const cards = $("topic-cards");
    const empty = $("topics-empty");
    try {
      const res = await fetch("/api/topics");
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || "topics unavailable");
      cards.replaceChildren();
      topics = body.topics;
      if (!topics.length) {
        empty.textContent = "No topics yet. They load from data/topics.json.";
        empty.hidden = false;
        return;
      }
      empty.hidden = true;
      const classes = [...new Set(topics.map((t) => t.class))];
      $("topics-meta").textContent = `Class ${classes.join(", ")} Science`;
      for (const topic of topics) {
        const chip = el(
          "button",
          { class: "chip", type: "button", role: "listitem" },
          el("span", { class: "en", text: topic.title_en }),
          el("span", { class: "ta", text: topic.title_ta })
        );
        chip.dataset.topicId = topic.id;
        chip.addEventListener("click", () => openTopicSheet(topic));
        cards.appendChild(chip);
      }
    } catch (err) {
      empty.textContent = "Topics could not be loaded.";
      empty.hidden = false;
    }
  }

  // ---- idea map ---------------------------------------------------------------------------
  // ideas: [{id, label, label_ta?, status: "covered" | "partly" | "missing"}]
  let ideaMap = { ideas: [], page: null };
  const statusOf = (s) => (s === "covered" || s === "partly" ? s : "missing");

  function ideaMapNodes() {
    const ideas = ideaMap.ideas;
    if (!ideas.length) {
      return [
        el("h3", { id: "sheet-title", text: "Your idea map" }),
        el("p", { class: "muted", text: "Teach a topic and your leaves turn green here." }),
        buttonEl("btn tonal", "Close", closeSheet),
      ];
    }
    const covered = ideas.filter((i) => i.status === "covered").length;
    const list = el("div", { class: "leaves", id: "idea-map" });
    for (const idea of ideas) {
      const leaf = el(
        "div",
        { class: "leaf", "data-status": idea.status, "data-idea-id": idea.id },
        icon("eco"),
        el("span", {}, idea.label || idea.id, idea.label_ta ? el("small", { class: "ta", text: idea.label_ta }) : null)
      );
      list.appendChild(leaf);
    }
    const meter = el("div", { class: "meter", "aria-hidden": "true" });
    for (const idea of ideas) {
      meter.appendChild(el("i", { class: idea.status === "covered" ? "on" : idea.status === "partly" ? "half" : "" }));
    }
    const page = ideaMap.page ? ` · page ${ideaMap.page}` : "";
    return [
      el("h3", { id: "sheet-title", text: "Your idea map" }),
      meter,
      list,
      el("p", { class: "muted", text: `${covered} of ${ideas.length} ideas explained${page}` }),
      buttonEl("btn", "Close", closeSheet),
    ];
  }

  function setIdeaMap(ideas, opts = {}) {
    const before = new Map(ideaMap.ideas.map((i) => [i.id, i.status]));
    ideaMap = {
      ideas: (ideas || []).map((i) => ({ ...i, status: statusOf(i.status) })),
      page: opts.page ?? ideaMap.page,
    };
    const greener = ideaMap.ideas.filter((i) => i.status === "covered" && before.has(i.id) && before.get(i.id) !== "covered");
    $("map-open").hidden = !ideaMap.ideas.length;
    if (body.classList.contains("sheet-open") && $("idea-map") !== null) sheetBody.replaceChildren(...ideaMapNodes());
    for (const idea of greener) {
      const leaf = sheetBody.querySelector(`[data-idea-id="${CSS.escape(idea.id)}"]`);
      if (leaf) leaf.classList.add("pop");
      burst(leaf || orb);
    }
    return ideaMap;
  }

  function showIdeaMap() {
    openSheet(...ideaMapNodes());
  }
  $("map-open").addEventListener("click", showIdeaMap);

  // ---- streak (real days practised on this phone, kept in localStorage) --------------------
  const today = () => new Date().toISOString().slice(0, 10);
  function readDays() {
    try { return JSON.parse(localStorage.getItem("kalvi.days") || "[]"); } catch (e) { return []; }
  }
  function renderStreak() {
    const days = new Set(readDays());
    let n = 0;
    const d = new Date();
    if (!days.has(today())) d.setDate(d.getDate() - 1);
    while (days.has(d.toISOString().slice(0, 10))) { n++; d.setDate(d.getDate() - 1); }
    $("streak-days").textContent = String(n);
    $("streak").setAttribute("aria-label", `${n}-day streak`);
    $("streak").classList.toggle("lit", n > 0);
  }
  function markPractised() {
    const days = new Set(readDays());
    days.add(today());
    try { localStorage.setItem("kalvi.days", JSON.stringify([...days].slice(-60))); } catch (e) { /* ignore */ }
    renderStreak();
  }

  // ---- navigation bar ---------------------------------------------------------------------
  function showView(name) {
    for (const b of document.querySelectorAll("[data-v]")) {
      if (b.dataset.v === name) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
    for (const v of document.querySelectorAll(".view")) v.hidden = v.id !== `v-${name}`;
    closeSheet();
    closeDrawer();
    window.scrollTo(0, 0);
  }
  for (const btn of document.querySelectorAll("[data-v]")) {
    btn.addEventListener("click", () => showView(btn.dataset.v));
  }

  // ---- voice ------------------------------------------------------------------------------
  let voiceActive = false;
  let mode = "answer";
  const restingState = () => (voiceActive ? (mode === "teach" ? "teaching" : "listening") : "idle");

  function setTalkButton(on) {
    talk.classList.toggle("on", on);
    talk.setAttribute("aria-label", on ? "Stop" : "Talk");
    talkText.textContent = on ? "நிறுத்து · Tap to stop" : "பேசு · Tap to talk";
    talkIcon.firstElementChild.setAttribute("href", on ? "#i-stop" : "#i-mic");
  }

  function keyNotSet(feature) {
    setCaption(`${feature}: key not set (SARVAM_API_KEY)`, "notice");
    snack("Key not set: voice needs SARVAM_API_KEY");
  }

  const voice = new window.KalviVoice({
    caption(msg) {
      if (msg.kind === "app") setCaption(msg.text, "app");
      else if (msg.kind === "partial") setCaption(msg.text, "partial");
      else if (msg.kind === "final") setCaption(msg.transcript || msg.text, "final");
    },
    playback(msg) {
      interrupt.hidden = msg.event !== "started";
      if (msg.event === "started") setOrb("speaking");
      else setOrb(restingState());
    },
    vadmode(msg) {
      const names = { silero: "Silero VAD (on this phone)", rms: "Simple loudness detection", off: "Off until you tap Talk" };
      $("vad-mode").textContent = names[msg.mode] || msg.mode;
    },
    orb(msg) { setOrb(msg.state); },
    "stt.ready"(msg) {
      if (msg.reconnected) snack("Speech reconnected");
      if (orbState === "idle") setOrb(restingState());
    },
    "stt.reconnecting"() { snack("Reconnecting speech…"); },
    "stt.closed"() { if (voiceActive) stopTalk(); },
    error(msg) {
      if (msg.code === "key_not_set") {
        keyNotSet(msg.feature === "tts" ? "Voice output" : "Speech");
        if (msg.feature === "stt") stopTalk();
        return;
      }
      if (msg.fatal || msg.code === "stt_unavailable") {
        snack("Speech is down. Pick a topic card or try again.");
        stopTalk();
        return;
      }
      snack(msg.detail ? `${msg.code}: ${msg.detail}` : msg.code);
    },
    bargein() { interrupt.hidden = true; setOrb(restingState()); },
    notice(msg) { if (msg.code === "vad_fallback") snack("Using simple voice detection"); },
    closed() { if (voiceActive) { snack("Connection closed"); stopTalk(); } },
  });

  async function stopTalk() {
    voiceActive = false;
    setTalkButton(false);
    voice.player.stop();
    setOrb("idle");
    try { await voice.stopMic(); } catch (e) { /* ignore */ }
  }

  async function startTalk() {
    talk.disabled = true;
    try {
      const hello = await voice.connect();
      if (!hello.voice || !hello.voice.stt) {
        keyNotSet("Speech");
        shake(talk);
        return;
      }
      const keyterms = selected ? selected.key_ideas.flatMap((i) => i.terms) : [];
      voiceActive = true;
      setTalkButton(true);
      setOrb(restingState());
      setCaption("Listening…", "hint");
      await voice.startMic({ keyterms, mode });
      markPractised();
    } catch (err) {
      voiceActive = false;
      setTalkButton(false);
      setOrb("idle");
      const denied = err && (err.name === "NotAllowedError" || err.name === "SecurityError");
      snack(denied ? "Microphone permission is needed" : "Could not start the microphone");
    } finally {
      talk.disabled = false;
    }
  }

  function toggleTalk() {
    return voiceActive ? stopTalk() : startTalk();
  }
  talk.addEventListener("click", toggleTalk);
  interrupt.addEventListener("click", () => voice.bargeIn("button"));

  function setMode(next) {
    mode = next === "teach" ? "teach" : "answer";
    voice.setMode(mode);
    if (voiceActive && orbState !== "speaking") setOrb(restingState());
  }

  window.kalvi = {
    setOrb, setCaption, setIdeaMap, showIdeaMap, openSheet, closeSheet, openTopicSheet,
    snack, burst, shake, setMode, showView, voice,
    get topics() { return topics; },
    get selectedTopic() { return selected; },
  };
  setWho("app");
  renderStreak();
  loadStatus();
  loadTopics();
})();
