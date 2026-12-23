// Plays recordings of the real app: the text it sent to a terminal, frame by frame, in time with the song.
const $ = id => document.getElementById(id);
const canvas = $("canvas"), ctx = canvas.getContext("2d", { alpha: false }), audio = $("audio"), screenBox = $("screen");
const narrow = matchMedia("(max-width: 720px)"), BG = "#101013", POSTER = 9.4;
const VIEWS = ["album", "dancer", "lyrics", "party"], THEMES = ["ember", "neon", "rose", "mono", "matrix", "album"];
const SONGS = ["ball", "moon", "alex"];
const state = { song: "ball", view: "album", theme: "ember", tape: null, frame: -1 };
const tapes = new Map(), covers = {};
let cells = [], cw = 10, ch = 20, ask = 0;

function load(name) {
  if (!tapes.has(name)) {
    const tape = fetch(`demo/tape-${name}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
    tape.catch(() => tapes.delete(name));
    tapes.set(name, tape);
  }
  return tapes.get(name);
}

async function choose() {
  const mine = ++ask, party = state.view === "party";
  document.documentElement.dataset.sleeve = state.theme;
  for (const b of document.querySelectorAll("[data-view]")) b.setAttribute("aria-pressed", b.dataset.view === state.view);
  for (const b of document.querySelectorAll("button[data-theme]")) {
    b.setAttribute("aria-pressed", !party && b.dataset.theme === state.theme);
    b.disabled = party;
  }
  for (const b of document.querySelectorAll("[data-song]")) b.setAttribute("aria-pressed", b.dataset.song === state.song);
  if (!covers[state.song]) {
    covers[state.song] = new Image();
    covers[state.song].onload = size;
    covers[state.song].src = `demo/tape-${state.song}.jpg`;
  }
  const name = (narrow.matches ? "tall-" : "wide-") + state.song + "-" + (party ? "party" : `${state.view}-${state.theme}`);
  try {
    const tape = await load(name);
    if (mine !== ask) return;
    state.tape = tape;
    const root = document.documentElement.style;
    state.theme === "album" ? root.setProperty("--sleeve", `rgb(${tape.tint})`) : root.removeProperty("--sleeve");
    size();
  } catch {
    if (mine === ask) $("note").textContent = "The demo couldn't be loaded. Check your connection and reload the page.";
  }
}

function size() {
  const tape = state.tape;
  if (!tape) return;
  const scale = Math.min(devicePixelRatio || 1, 2) * canvas.clientWidth;
  cw = Math.max(5, Math.round(scale / tape.w));
  ch = cw * 2;
  canvas.width = cw * tape.w;
  canvas.height = ch * tape.h;
  rewind();
  draw();
}

function rewind() {
  state.frame = -1;
  cells = [];
}

function draw() {
  const tape = state.tape;
  if (!tape) return;
  const cover = covers[state.song], time = audio.currentTime || (screenBox.classList.contains("playing") ? 0 : POSTER);
  const goal = Math.min(tape.frames.length - 1, Math.floor(time * tape.fps));
  if (goal < state.frame) rewind();
  const touched = new Set();
  while (state.frame < goal) read(tape.frames[++state.frame], touched);
  for (const i of touched) paint(i);
  if (tape.picture && touched.size && cover.complete && cover.naturalWidth) picture(cover, touched);
}

// Follow the terminal codes the app uses: move, colour, clear, and text.
let at = 0, look = {};
function read(text, touched) {
  const { w, h } = state.tape, code = /\x1b\[([\d;]*)([A-Za-z])/y;
  for (let i = 0; i < text.length;) {
    code.lastIndex = i;
    const m = code.exec(text);
    if (m) {
      i = code.lastIndex;
      const n = m[1].split(";").map(Number);
      if (m[2] === "H") at = (n[0] - 1) * w + n[1] - 1;
      else if (m[2] === "J") { cells = Array(w * h).fill(null); for (let k = 0; k < w * h; k++) touched.add(k); }
      else if (m[2] === "m") {
        look = {};
        for (let k = 0; k < n.length; k++) {
          if (n[k] === 1) look.bold = true;
          else if (n[k] === 3) look.italic = true;
          else if (n[k] === 38 || n[k] === 48) { look[n[k] === 38 ? "fg" : "bg"] = `rgb(${n[k + 2]},${n[k + 3]},${n[k + 4]})`; k += 4; }
        }
      }
      continue;
    }
    if (text.startsWith("\x1b]66;s=2;", i)) {  // a letter of double size, over a block of four cells
      const end = text.indexOf("\x07", i);
      for (const k of [1, w, w + 1]) cells[at + k] = { part: true };
      cells[at] = { c: text.slice(i + 9, end), big: true, ...look };
      touched.add(at);
      i = end + 1;
      continue;
    }
    const c = String.fromCodePoint(text.codePointAt(i));
    i += c.length;
    cells[at] = c === " " && !look.bg ? null : { c, ...look };
    touched.add(at++);
  }
}

const LEFT = "▏▎▍▌▋▊▉█", UP = "▁▂▃▄▅▆▇█";
function paint(i) {
  const w = state.tape.w, x = i % w * cw, y = Math.floor(i / w) * ch, cell = cells[i];
  if (cell?.part) return;
  ctx.fillStyle = cell?.bg || BG;
  ctx.fillRect(x, y, cell?.big ? cw * 2 : cw, cell?.big ? ch * 2 : ch);
  if (!cell) return;
  const { c } = cell, line = Math.max(1, Math.round(cw / 6)), mx = x + Math.floor((cw - line) / 2), my = y + Math.floor((ch - line) / 2);
  ctx.fillStyle = ctx.strokeStyle = cell.fg || "#ddd";
  let n;
  if ((n = UP.indexOf(c)) >= 0) { const t = Math.round(ch * (n + 1) / 8); ctx.fillRect(x, y + ch - t, cw, t); }
  else if ((n = LEFT.indexOf(c)) >= 0) ctx.fillRect(x, y, Math.round(cw * (n + 1) / 8), ch);
  else if (c === "▀") ctx.fillRect(x, y, cw, ch / 2);
  else if (c === "░") ctx.fillRect(x, y, cw, ch);
  else if (c === "━") ctx.fillRect(x, my, cw, line);
  else if ("┃┣┫".includes(c)) {
    ctx.fillRect(mx, y, line, ch);
    if (c === "┣") ctx.fillRect(mx, my, x + cw - mx, line);
    if (c === "┫") ctx.fillRect(x, my, mx - x, line);
  } else if ("╭╮╰╯".includes(c)) {
    const right = c === "╭" || c === "╰", down = c === "╭" || c === "╮", ax = mx + line / 2, ay = my + line / 2;
    ctx.lineWidth = line;
    ctx.beginPath();
    ctx.moveTo(ax, down ? y + ch : y);
    ctx.arcTo(ax, ay, right ? x + cw : x, ay, cw / 2 - line / 2);
    ctx.lineTo(right ? x + cw : x, ay);
    ctx.stroke();
  } else if (c === "▰" || c === "▱") {
    ctx.fillRect(x, y + ch * .36, cw - Math.max(1, cw * .2), ch * .28);
  } else {
    const k = cell.big ? 2 : 1;
    ctx.save();
    ctx.beginPath();
    ctx.rect(x, y, cw * k, ch * k);
    ctx.clip();
    ctx.font = `${cell.italic ? "italic " : ""}${cell.bold ? 700 : 450} ${ch * .8 * k}px JBMono, "DejaVu Sans Mono", "Noto Sans Symbols 2", "Segoe UI Symbol", "Apple Symbols", monospace`;
    ctx.textAlign = "center";
    ctx.textBaseline = "alphabetic";
    ctx.fillText(c + "\ufe0e", x + cw * k / 2, y + ch * k * .76, cw * k * 1.15);
    ctx.restore();
  }
}

function picture(cover, touched) {
  const [x, y, cols, rows] = state.tape.picture, w = state.tape.w;
  for (const i of touched) {
    const cx = i % w, cy = Math.floor(i / w);
    if (cx >= x && cx < x + cols && cy >= y && cy < y + rows) {
      ctx.drawImage(cover, x * cw, y * ch, cols * cw, rows * ch);
      return;
    }
  }
}

function loop() {
  draw();
  if (!audio.paused) requestAnimationFrame(loop);
}

function pick(song) {
  const sing = !audio.paused || state.song === song;
  if (state.song !== song) {
    state.song = song;
    audio.src = `demo/${song}.mp3`;
    rewind();
    choose();
  }
  if (sing && audio.paused) toggle();
}

async function toggle() {
  if (audio.paused) {
    screenBox.classList.add("playing");
    try { await audio.play(); } catch { $("note").textContent = "Your browser didn't allow the sound to play. Try pressing Play again."; screenBox.classList.remove("playing"); }
  } else audio.pause();
}
audio.addEventListener("play", () => { $("play").textContent = "Pause"; loop(); });
audio.addEventListener("pause", () => { $("play").textContent = "Play"; });

$("play").addEventListener("click", toggle);
screenBox.addEventListener("click", toggle);
document.querySelectorAll("[data-song]").forEach(b => b.addEventListener("click", () => pick(b.dataset.song)));
document.querySelectorAll("[data-view]").forEach(b => b.addEventListener("click", () => { state.view = b.dataset.view; choose(); }));
document.querySelectorAll("button[data-theme]").forEach(b => b.addEventListener("click", () => { state.theme = b.dataset.theme; choose(); }));
screenBox.addEventListener("keydown", e => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const next = (list, now) => list[(list.indexOf(now) + 1) % list.length], key = e.key.toLowerCase();
  if (key === " " || key === "enter" && e.target === screenBox) { if (e.target !== screenBox) return; toggle(); }
  else if (key === "v") state.view = next(VIEWS.slice(0, 3), state.view);
  else if (key === "t" && state.view !== "party") state.theme = next(THEMES, state.theme);
  else if (key === "z") state.view = state.view === "party" ? "album" : "party";
  else return;
  e.preventDefault();
  if (key !== " " && key !== "enter") choose();
});

document.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", async () => {
  const code = $(b.dataset.copy);
  try { await navigator.clipboard.writeText(code.textContent); b.textContent = "Copied"; }
  catch { getSelection().selectAllChildren(code); b.textContent = "Selected"; }
  setTimeout(() => { b.textContent = "Copy"; }, 1800);
}));

narrow.addEventListener("change", choose);
let resize;
addEventListener("resize", () => { clearTimeout(resize); resize = setTimeout(size, 150); });
audio.src = "demo/ball.mp3";
Promise.all(["450 16px JBMono", "700 16px JBMono"].map(f => document.fonts.load(f))).catch(() => {}).then(size);
choose();
