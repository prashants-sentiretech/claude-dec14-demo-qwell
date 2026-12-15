// Talk to QWELL Hub: a full-screen voice space. Speech becomes text in the browser (on-device when
// Chrome offers it), the assistant answers from CRM data, and answers are read aloud.
import { api, app, esc, icon, toast, bump } from "./lib.js";
import { renderBlocks } from "./chat.js";

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const history = [];
let ui = null;

const S = { idle: "You can start talking…", listening: "Listening…", hearing: "Writing down what you said…", thinking: "Looking through the data…", speaking: "Speaking…", typing: "Type your question below" };

export function openVoice({ context: startContext = null, label = null } = {}) {
  if (ui) { ui.setContext(startContext, label); return; }
  const root = document.createElement("div");
  root.className = "talk";
  root.setAttribute("role", "dialog");
  root.setAttribute("aria-label", "Talk to QWELL Hub");
  const cols = Array.from({ length: 28 }, (_, i) => `<i style="--k:${i}"></i>`).join("");
  root.innerHTML = `
    <div class="talk-top">
      <div class="brand"><img src="/qwell-logo.png" alt=""><div><b>QWELL</b><span>Talk to Claude about your data</span></div></div>
      <span class="spacer"></span>
      <button class="icon-btn" data-act="close" aria-label="Close">${icon("x")}</button>
    </div>
    <div class="talk-stage">
      <h1 class="talk-title">What can I help with today?</h1>
      <div class="talk-context" hidden></div>
      <div class="orb-wrap" aria-hidden="true"><div class="orb"></div></div>
      <div class="talk-horizon" aria-hidden="true"></div>
      <p class="talk-status" aria-live="polite">${S.idle}</p>
      <div class="talk-thread"></div>
    </div>
    <div class="talk-dock">
      <form class="talk-type" hidden><input placeholder="Ask, or tell me something to note" aria-label="Type a question"><button class="btn sm primary">Send</button></form>
      <div class="row talk-controls">
        <button class="talk-btn ghost" data-act="close" aria-label="End">${icon("x", 20)}</button>
        <button class="talk-btn mic" data-act="mic" aria-label="Start listening">${icon("mic", 22)}</button>
        <button class="talk-btn ghost" data-act="type" aria-label="Type instead">${icon("keyboard", 20)}</button>
      </div>
      <div class="row talk-pills">
        <button class="pill-btn" data-act="speak" aria-pressed="true">${icon("volume", 14)} Read answers aloud</button>
        <button class="pill-btn" data-act="hands" aria-pressed="false">Keep listening</button>
      </div>
      <p class="note talk-privacy"></p>
    </div>
    <div class="talk-floor" aria-hidden="true">${cols}</div>`;
  document.body.append(root);
  document.body.style.overflow = "hidden";

  let state = "idle", rec = null, stream = null, audioCtx = null, raf = 0, speakAloud = true, handsFree = false, context = null;
  const $ = (s) => root.querySelector(s);
  const setState = (s) => { state = s; root.dataset.state = s; $(".talk-status").textContent = S[s]; $('[data-act="mic"]').innerHTML = icon(s === "listening" ? "stop" : "mic", 22); };

  const setContext = (c, l) => {
    context = c;
    const el = $(".talk-context");
    el.hidden = !c;
    el.innerHTML = c ? `About: <b>${esc(l || c.slice(0, 60))}</b> <button aria-label="Clear">${icon("x", 12)}</button>` : "";
    el.querySelector("button")?.addEventListener("click", () => setContext(null));
  };
  setContext(startContext, label);

  // One continuous thread: what you said, then the answer, oldest at the top.
  const thread = () => $(".talk-thread");
  const scrollDown = () => { const st = $(".talk-stage"); st.scrollTop = st.scrollHeight; };
  function heard(text) {
    let p = thread().querySelector(".t-user.pending");
    if (!text) { p?.remove(); return; }
    if (!p) { p = document.createElement("div"); p.className = "t-user pending"; thread().append(p); }
    p.textContent = text;
    scrollDown();
  }

  // Mic level drives the orb and the floor; with reduced motion the CSS ignores it.
  const level = (v) => root.style.setProperty("--lvl", v.toFixed(3));
  async function startMeter(onLevel) {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      audioCtx = new AudioContext();
      const an = audioCtx.createAnalyser();
      an.fftSize = 512;
      audioCtx.createMediaStreamSource(stream).connect(an);
      const buf = new Uint8Array(an.fftSize);
      const tick = () => { an.getByteTimeDomainData(buf); let s = 0; for (const b of buf) s += ((b - 128) / 128) ** 2; const v = Math.min(1, Math.sqrt(s / buf.length) * 4); level(v); onLevel?.(v); raf = requestAnimationFrame(tick); };
      tick();
      return stream;
    } catch { toast("Microphone isn't available. Type instead.", true); return null; }
  }
  function stopMeter() { cancelAnimationFrame(raf); stream?.getTracks().forEach((t) => t.stop()); audioCtx?.close(); stream = audioCtx = null; level(0); }

  // ElevenLabs route: record until the speaker pauses, then transcribe on the server.
  let recorder = null;
  async function listenEleven() {
    speechSynthesis.cancel(); player?.pause();
    $(".talk-privacy").textContent = "Voice is handled by ElevenLabs. Everything here is made up for practice.";
    let spoke = false, quietSince = 0;
    const started = performance.now();
    const s = await startMeter((v) => {
      const now = performance.now();
      if (v > 0.09) { spoke = true; quietSince = 0; }
      else if (spoke) { quietSince ||= now; if (now - quietSince > 1300) recorder?.state === "recording" && recorder.stop(); }
      if ((!spoke && now - started > 8000) || now - started > 25000) recorder?.state === "recording" && recorder.stop();
    });
    if (!s) return;
    const chunks = [];
    recorder = new MediaRecorder(s);
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = async () => {
      const mime = recorder.mimeType || "audio/webm";
      stopMeter();
      recorder = null;
      if (!spoke) { setState("idle"); return; }
      setState("hearing");
      try {
        const secs = ((performance.now() - started) / 1000).toFixed(1);
        const r = await fetch("/api/stt", { method: "POST", headers: { "content-type": mime, "x-audio-seconds": secs }, body: new Blob(chunks, { type: mime }) });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || "Couldn't understand that.");
        heard(j.text);
        if (j.text) ask(j.text); else setState("idle");
      } catch (e) { toast(e.message, true); setState("idle"); }
    };
    setState("listening");
    heard("");
    recorder.start();
  }
  const stopListening = () => { if (recorder?.state === "recording") recorder.stop(); else rec?.stop(); };

  async function listen() {
    if (app.state?.voice?.service === "elevenlabs") return listenEleven();
    if (!SR) { toast("Voice isn't available in this browser. Type instead.", true); showType(); return; }
    speechSynthesis.cancel();
    rec = new SR();
    rec.lang = "en-US";
    rec.interimResults = true;
    rec.continuous = false;
    // Prefer on-device speech recognition when this Chrome has it.
    try {
      if (SR.available && (await SR.available({ langs: ["en-US"], processLocally: true })) === "available") { rec.processLocally = true; $(".talk-privacy").textContent = "Speech is turned into text on this device."; }
      else $(".talk-privacy").textContent = "Your browser's speech service turns speech into text. The data here is fictional.";
    } catch { /* older Chrome */ }
    let finalText = "";
    rec.onresult = (e) => {
      let interim = "";
      for (const r of e.results) (r.isFinal ? (finalText = r[0].transcript) : (interim += r[0].transcript));
      heard(finalText || interim);
    };
    rec.onerror = (e) => { if (e.error !== "no-speech" && e.error !== "aborted") toast(`Couldn't hear that (${e.error}).`, true); };
    rec.onend = () => { stopMeter(); rec = null; if (finalText.trim()) ask(finalText.trim()); else if (state === "listening") setState("idle"); };
    setState("listening");
    heard("");
    startMeter();
    rec.start();
  }

  async function ask(text) {
    setState("thinking");
    root.classList.add("live");
    let u = thread().querySelector(".t-user.pending");
    if (!u) { u = document.createElement("div"); u.className = "t-user"; thread().append(u); }
    u.classList.remove("pending");
    u.textContent = text;
    const ans = document.createElement("div");
    ans.className = "t-bot";
    ans.innerHTML = `<div class="t-thinking" role="status"><span class="dots"><i></i><i></i><i></i></span>Claude is looking through your data…</div>
      <div class="skeleton t-skel"></div><div class="skeleton t-skel short"></div>`;
    thread().append(ans);
    scrollDown();
    const prior = history.map((h) => ({ role: h.role, text: h.text }));
    history.push({ role: "user", text });
    try {
      const r = await api("/chat", { method: "POST", body: { message: text, history: prior, context } });
      history.push({ role: "assistant", text: r.speak || "" });
      ans.innerHTML = "";
      renderBlocks(ans, r.blocks, r.usage);
      scrollDown();
      bump();
      if (speakAloud && r.speak) say(r.speak); else after();
    } catch {
      // In conversation, never show an error: keep the thread calm and offer the next move.
      ans.innerHTML = `<div class="md">One moment — ask me again and I’ll pick it up from here.</div>`;
      setState("idle");
    }
  }

  let player = null;
  async function say(text) {
    if (app.state?.voice?.service === "elevenlabs") {
      try {
        const r = await fetch("/api/tts", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text }) });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Voice service error");
        player = new Audio(URL.createObjectURL(await r.blob()));
        const ctx = new AudioContext();
        const an = ctx.createAnalyser();
        an.fftSize = 512;
        ctx.createMediaElementSource(player).connect(an);
        an.connect(ctx.destination);
        const buf = new Uint8Array(an.fftSize);
        const tick = () => { if (state !== "speaking") return; an.getByteTimeDomainData(buf); let s2 = 0; for (const b of buf) s2 += ((b - 128) / 128) ** 2; level(Math.min(1, Math.sqrt(s2 / buf.length) * 4)); raf = requestAnimationFrame(tick); };
        player.onplay = () => { setState("speaking"); tick(); };
        player.onended = player.onerror = () => { cancelAnimationFrame(raf); level(0); ctx.close(); after(); };
        await player.play();
        return;
      } catch (e) { toast(/limit/.test(e.message) ? e.message : `${e.message}. Using the browser voice instead.`, true); }
    }
    const u = new SpeechSynthesisUtterance(text);
    const v = speechSynthesis.getVoices().find((x) => /en-US/.test(x.lang) && /Samantha|Google US|Ava|Allison/.test(x.name));
    if (v) u.voice = v;
    u.rate = 1.03;
    let t = 0;
    const pulse = () => { if (state !== "speaking") return; t += 0.12; level(0.25 + Math.abs(Math.sin(t)) * 0.35); raf = requestAnimationFrame(pulse); };
    u.onstart = () => { setState("speaking"); pulse(); };
    u.onend = u.onerror = () => { cancelAnimationFrame(raf); level(0); after(); };
    speechSynthesis.speak(u);
  }

  function after() { setState("idle"); if (handsFree) listen(); }
  function showType() { const f = $(".talk-type"); f.hidden = !f.hidden; if (!f.hidden) { setState("typing"); f.querySelector("input").focus(); } else setState("idle"); }

  function close() {
    rec?.abort(); if (recorder?.state === "recording") { recorder.onstop = null; recorder.stop(); } stopMeter(); speechSynthesis.cancel(); player?.pause();
    root.dataset.closing = "true";
    document.body.style.overflow = "";
    setTimeout(() => root.remove(), 220);
    removeEventListener("keydown", onKey, true);
    ui = null;
  }
  const onKey = (e) => {
    if (e.key === "Escape") { e.stopPropagation(); close(); }
    if (e.key === " " && e.target.tagName !== "INPUT" && e.target.tagName !== "BUTTON") { e.preventDefault(); state === "listening" ? stopListening() : listen(); }
  };
  addEventListener("keydown", onKey, true);

  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const a = b.dataset.act;
    if (a === "close") close();
    if (a === "mic") state === "listening" ? stopListening() : listen();
    if (a === "type") showType();
    if (a === "speak") { speakAloud = !speakAloud; b.setAttribute("aria-pressed", speakAloud); if (!speakAloud) { speechSynthesis.cancel(); player?.pause(); } }
    if (a === "hands") { handsFree = !handsFree; b.setAttribute("aria-pressed", handsFree); }
  });
  root.addEventListener("ask", (e) => ask(e.detail));
  $(".talk-type").addEventListener("submit", (e) => { e.preventDefault(); const i = $(".talk-type input"); if (i.value.trim()) { ask(i.value.trim()); i.value = ""; } });
  if (app.state?.voice?.service === "elevenlabs") $(".talk-privacy").textContent = "Voice is handled by ElevenLabs. Everything here is made up for practice.";
  else if (!SR) $(".talk-privacy").textContent = "Voice isn't available in this browser. Use the keyboard button to type.";

  ui = { setContext };
}
