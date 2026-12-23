const AGENTS = [
  { key: "scout", label: "Scout" },
  { key: "filtre", label: "Filtre" },
  { key: "marche", label: "Marché" },
  { key: "tendance", label: "Tendance" },
  { key: "fibonacci", label: "Fibonacci" },
  { key: "risque", label: "Risque" },
  { key: "sortie", label: "Sortie" },
  { key: "maitre", label: "Maître" },
];
const FLIERS = [
  { key: "scout", label: "SCOUT" },
  { key: "filtre", label: "FILTRE" },
  { key: "marche", label: "MARCHÉ" },
  { key: "tendance", label: "TENDANCE" },
  { key: "fibonacci", label: "FIBONACCI" },
  { key: "risque", label: "RISQUE" },
  { key: "sortie", label: "SORTIE" },
];

const canvas = document.getElementById("stage");
const ctx = canvas.getContext("2d");
let state = null;
const masterImg = new Image();
const agentImg = new Image();
masterImg.src = "/static/heads/grokbot-head.png";
agentImg.src = "/static/heads/nouveau-projet-head.png";
let masterSprite = null;
let agentSprite = null;

function prepareHead(img) {
  // Les yeux des fichiers sont des découpes transparentes. On les rend blancs
  // sans recolorer ni déformer la silhouette.
  const c = document.createElement("canvas");
  c.width = img.naturalWidth;
  c.height = img.naturalHeight;
  const g = c.getContext("2d");
  g.drawImage(img, 0, 0);
  const image = g.getImageData(0, 0, c.width, c.height);
  const d = image.data;
  const w = c.width;
  const h = c.height;
  const exterior = new Uint8Array(w * h);
  const stack = [];
  for (let x = 0; x < w; x++) stack.push(x, 0, x, h - 1);
  for (let y = 0; y < h; y++) stack.push(0, y, w - 1, y);
  while (stack.length) {
    const y = stack.pop();
    const x = stack.pop();
    if (x < 0 || y < 0 || x >= w || y >= h) continue;
    const i = y * w + x;
    if (exterior[i] || d[i * 4 + 3] >= 20) continue;
    exterior[i] = 1;
    stack.push(x + 1, y, x - 1, y, x, y + 1, x, y - 1);
  }
  for (let i = 0; i < w * h; i++) {
    if (!exterior[i] && d[i * 4 + 3] < 20) {
      d[i * 4] = 255;
      d[i * 4 + 1] = 255;
      d[i * 4 + 2] = 255;
      d[i * 4 + 3] = 255;
    }
  }
  g.putImageData(image, 0, 0);
  return c;
}

function headSprite(img, which) {
  if (!img.complete || !img.naturalWidth) return null;
  if (which === "master") {
    if (!masterSprite) masterSprite = prepareHead(img);
    return masterSprite;
  }
  if (!agentSprite) agentSprite = prepareHead(img);
  return agentSprite;
}

const flights = FLIERS.map((agent, i) => ({
  key: agent.key,
  label: agent.label,
  period: 1280 + (i % 5) * 140,
  offset: i * 210,
  trail: [],
  bubbleUntil: 0,
  bubble: null,
  seenPulse: 0,
  flashUntil: 0,
}));
let masterFlashUntil = 0;
let chartGeom = null;

function resize() {
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  canvas.width = Math.max(1, Math.round(w * ratio));
  canvas.height = Math.max(1, Math.round(h * ratio));
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
}
window.addEventListener("resize", resize);
resize();

function emaSeries(values, period) {
  if (values.length < period) return [];
  const k = 2 / (period + 1);
  let prev = values.slice(0, period).reduce((a, b) => a + b, 0) / period;
  const out = new Array(period - 1).fill(null);
  out.push(prev);
  for (let i = period; i < values.length; i++) {
    prev = values[i] * k + prev * (1 - k);
    out.push(prev);
  }
  return out;
}

function verdictOf(info) {
  const s = ((info && info.state) || "").toLowerCase();
  if (!info) return { yes: null, text: "…" };
  if (s.includes("refus") || s.includes("emergency") || s === "non") return { yes: false, text: "NON" };
  if (s.includes("oui") || s.includes("achat") || s.includes("vente") || s.includes("oco") || s.includes("move")) {
    return { yes: true, text: "OUI" };
  }
  if (s.includes("scan") || s.includes("travail") || s.includes("veille")) return { yes: null, text: s ? s.toUpperCase() : "…" };
  return { yes: null, text: (info.state || "…").toUpperCase() };
}

function shortReason(info) {
  const raw = (info && info.detail) || "en vol";
  return raw.length > 42 ? raw.slice(0, 40) + "…" : raw;
}

function layout(w, h) {
  const mobile = w < 760;
  const chart = mobile
    ? { x: 10, y: 10, w: w - 20, h: Math.round(h * 0.62) }
    : { x: 18, y: 16, w: w - 36, h: Math.round(h * 0.58) };
  const masterSize = mobile ? Math.min(118, w * 0.32) : Math.min(168, h * 0.24);
  const master = mobile
    ? { x: w * 0.5, y: Math.min(h - masterSize * 0.62, chart.y + chart.h + masterSize * 0.52), size: masterSize }
    : { x: w * 0.5, y: Math.min(h - masterSize * 0.62, chart.y + chart.h + masterSize * 0.58), size: masterSize };
  return { mobile, chart, master };
}

function priceY(chart, price, min, max) {
  const top = chart.y + 28;
  const bot = chart.y + chart.h * 0.74;
  return bot - ((price - min) / (max - min || 1)) * (bot - top);
}

function drawChart(chart, focus, now) {
  chartGeom = { chart, levels: {} };
  ctx.save();
  ctx.fillStyle = "#08101c";
  ctx.strokeStyle = "rgba(120,170,255,.22)";
  ctx.lineWidth = 1;
  roundRect(chart.x, chart.y, chart.w, chart.h, 16);
  ctx.fill();
  ctx.stroke();

  const symbol = (focus && focus.symbol) || "—";
  const etat = (focus && focus.etat) || "";
  const compact = chart.w < 520;
  ctx.fillStyle = "#e8eefc";
  ctx.font = compact ? "700 13px sans-serif" : "700 16px sans-serif";
  ctx.textAlign = "left";
  ctx.fillText(symbol, chart.x + 12, chart.y + 20);
  const symbolW = ctx.measureText(symbol).width;
  ctx.fillStyle = "#8ea0c0";
  ctx.font = "600 11px sans-serif";
  if (compact) {
    ctx.fillText((etat ? etat + " · " : "") + "M1", chart.x + 12, chart.y + 36);
  } else {
    ctx.fillText((etat ? etat + " · " : "") + "M1", chart.x + 24 + symbolW, chart.y + 20);
  }
  if (focus && focus.last != null) {
    ctx.textAlign = "right";
    ctx.fillStyle = "#e8c872";
    ctx.font = compact ? "600 11px sans-serif" : "600 12px sans-serif";
    ctx.fillText(Number(focus.last).toFixed(8), chart.x + chart.w - 12, compact ? chart.y + 36 : chart.y + 20);
  }

  const candles = (focus && focus.candles) || [];
  if (candles.length < 2) {
    ctx.fillStyle = "#8ea0c0";
    ctx.textAlign = "center";
    ctx.font = "600 13px sans-serif";
    ctx.fillText("En attente des bougies M1…", chart.x + chart.w / 2, chart.y + chart.h / 2);
    ctx.restore();
    chartGeom.levels = defaultLevels(chart);
    return;
  }

  const fib = focus.fib;
  const marks = [focus.entry, focus.tp, focus.sl, focus.exit && focus.exit.price].filter((v) => v != null);
  const fibVals = fib ? [fib.L, fib.H, fib.zone_low, fib.zone_high, fib["50"], fib["61.8"], fib["78.6"]].filter((v) => v != null) : [];
  let min = Math.min(...candles.map((c) => c.l), ...marks, ...fibVals);
  let max = Math.max(...candles.map((c) => c.h), ...marks, ...fibVals);
  const pad = (max - min) * 0.08 || max * 0.01 || 1;
  min -= pad;
  max += pad;
  const plotX = chart.x + 8;
  const plotW = chart.w - 16;
  const slot = plotW / candles.length;
  const closes = candles.map((c) => c.c);
  const ema9 = emaSeries(closes, 9);
  const ema21 = emaSeries(closes, 21);
  const maxVol = Math.max(...candles.map((c) => c.v), 1);
  const volTop = chart.y + chart.h * 0.78;
  const volBot = chart.y + chart.h - 8;

  if (fib && fib.zone_low != null && fib.zone_high != null) {
    const y1 = priceY(chart, fib.zone_high, min, max);
    const y2 = priceY(chart, fib.zone_low, min, max);
    ctx.fillStyle = "rgba(61,255,176,.12)";
    ctx.fillRect(plotX, Math.min(y1, y2), plotW, Math.abs(y2 - y1));
    chartGeom.levels.fib = (y1 + y2) / 2;
  }

  function hline(price, color, label) {
    if (price == null) return null;
    const y = priceY(chart, price, min, max);
    ctx.strokeStyle = color;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(plotX, y);
    ctx.lineTo(plotX + plotW, y);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = color;
    ctx.font = "600 10px sans-serif";
    ctx.textAlign = "left";
    ctx.fillText(label, plotX + 4, y - 3);
    return y;
  }
  if (fib) {
    chartGeom.levels.H = hline(fib.H, "#e8c872", "H");
    chartGeom.levels.L = hline(fib.L, "#8ea0c0", "L");
    hline(fib["61.8"], "#3dffb0", "61,8");
    hline(fib["78.6"], "#ff5d73", "78,6");
    hline(fib["38.2"], "#4de2ff", "38,2");
  }
  chartGeom.levels.entry = hline(focus.entry, "#4de2ff", "entrée");
  chartGeom.levels.tp = hline(focus.tp, "#3dffb0", "TP");
  chartGeom.levels.sl = hline(focus.sl, "#ff5d73", "SL");

  candles.forEach((c, i) => {
    const x = plotX + i * slot + slot * 0.5;
    const up = c.c >= c.o;
    const color = up ? "#3dffb0" : "#ff5d73";
    const yH = priceY(chart, c.h, min, max);
    const yL = priceY(chart, c.l, min, max);
    const yO = priceY(chart, c.o, min, max);
    const yC = priceY(chart, c.c, min, max);
    ctx.strokeStyle = color;
    ctx.beginPath();
    ctx.moveTo(x, yH);
    ctx.lineTo(x, yL);
    ctx.stroke();
    const bodyTop = Math.min(yO, yC);
    const bodyH = Math.max(1.5, Math.abs(yC - yO));
    ctx.fillStyle = color;
    ctx.fillRect(x - Math.max(1.2, slot * 0.28), bodyTop, Math.max(2.2, slot * 0.56), bodyH);
    const vh = ((c.v / maxVol) * (volBot - volTop));
    ctx.globalAlpha = 0.55;
    ctx.fillRect(x - Math.max(1, slot * 0.28), volBot - vh, Math.max(2, slot * 0.56), vh);
    ctx.globalAlpha = 1;
    if (focus.signal_time && c.t === focus.signal_time) {
      ctx.strokeStyle = "#e8c872";
      ctx.strokeRect(x - slot * 0.42, yH - 3, slot * 0.84, yL - yH + 6);
      ctx.fillStyle = "#e8c872";
      ctx.font = "700 10px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("SIGNAL", x, yH - 6);
      chartGeom.levels.signal = { x, y: (yH + yL) / 2 };
    }
    if (focus.exit && focus.exit.time && Math.abs((focus.exit.time || 0) - c.t) < 60000) {
      ctx.fillStyle = "#e8c872";
      ctx.beginPath();
      ctx.arc(x, priceY(chart, focus.exit.price, min, max), 4, 0, Math.PI * 2);
      ctx.fill();
      chartGeom.levels.exit = { x, y: priceY(chart, focus.exit.price, min, max) };
    }
  });

  function strokeEma(series, color) {
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    let started = false;
    series.forEach((v, i) => {
      if (v == null) return;
      const x = plotX + i * slot + slot * 0.5;
      const y = priceY(chart, v, min, max);
      if (!started) { ctx.moveTo(x, y); started = true; }
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.lineWidth = 1;
  }
  strokeEma(ema9, "#4de2ff");
  strokeEma(ema21, "#e8c872");
  chartGeom.levels.ema = priceY(chart, ema9[ema9.length - 1] || closes[closes.length - 1], min, max);
  chartGeom.levels.volume = (volTop + volBot) / 2;
  chartGeom.levels.depthX = chart.x + chart.w - 28;
  chartGeom.levels.depthY = chart.y + chart.h * 0.42;
  chartGeom.levels.scanY = chart.y + chart.h * 0.38;

  // Bande spread / profondeur, zone de travail du FILTRE.
  ctx.fillStyle = "rgba(77,226,255,.08)";
  ctx.fillRect(chart.x + chart.w - 46, chart.y + 32, 36, chart.h * 0.4);
  ctx.fillStyle = "#4de2ff";
  ctx.font = "600 9px sans-serif";
  ctx.textAlign = "center";
  const spread = focus.spread == null ? "—" : Number(focus.spread).toFixed(3) + "%";
  ctx.fillText("spread", chart.x + chart.w - 28, chart.y + 44);
  ctx.fillText(spread, chart.x + chart.w - 28, chart.y + 56);

  const emaLabelY = chart.w < 520 ? chart.y + 50 : chart.y + 36;
  ctx.fillStyle = "#8ea0c0";
  ctx.font = "600 10px sans-serif";
  ctx.textAlign = "left";
  ctx.fillText("EMA9", plotX + 4, emaLabelY);
  ctx.fillStyle = "#e8c872";
  ctx.fillText("EMA21", plotX + 40, emaLabelY);
  ctx.restore();
}

function defaultLevels(chart) {
  return {
    volume: chart.y + chart.h * 0.86,
    fib: chart.y + chart.h * 0.42,
    ema: chart.y + chart.h * 0.32,
    depthX: chart.x + chart.w - 28,
    depthY: chart.y + chart.h * 0.4,
    scanY: chart.y + chart.h * 0.36,
    entry: chart.y + chart.h * 0.48,
    tp: chart.y + chart.h * 0.28,
    sl: chart.y + chart.h * 0.62,
  };
}

function workPoint(flight, chart, levels, now) {
  const t = now / 1000;
  const bob = Math.sin(t * 9 + flight.offset) * 6;
  const drift = Math.sin(t * 5 + flight.offset) * 10;
  const midX = chart.x + chart.w * 0.5;
  if (flight.key === "scout") return { x: chart.x + chart.w * 0.38 + drift, y: (levels.volume || chart.y + chart.h * 0.86) + bob };
  if (flight.key === "fibonacci") return { x: chart.x + chart.w * 0.58 + drift, y: (levels.fib || chart.y + chart.h * 0.42) + bob };
  if (flight.key === "tendance") return { x: chart.x + chart.w * 0.7 + drift, y: (levels.ema || chart.y + chart.h * 0.32) + bob };
  if (flight.key === "filtre") return { x: (levels.depthX || chart.x + chart.w - 28) + Math.sin(t * 6) * 4, y: (levels.depthY || chart.y + chart.h * 0.4) + bob };
  if (flight.key === "marche") {
    const sweep = (Math.sin(t * 2.4 + flight.offset) + 1) / 2;
    return { x: chart.x + chart.w * (0.16 + sweep * 0.68), y: (levels.scanY || chart.y + chart.h * 0.36) + bob };
  }
  if (flight.key === "risque") return { x: chart.x + chart.w * 0.74 + drift, y: (levels.entry || chart.y + chart.h * 0.5) + bob };
  const exitY = levels.tp || levels.sl || chart.y + chart.h * 0.3;
  return { x: chart.x + chart.w * 0.8 + drift * 0.6, y: exitY + bob };
}

function ease(u) {
  return u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
}

function homePoint(master, index) {
  // Les agents reviennent sous le Maître, pour laisser les yeux visibles.
  const spread = (index - 3) * Math.max(16, master.size * 0.2);
  return { x: master.x + spread, y: master.y + master.size * 0.46 };
}

function flightPose(flight, home, target, now) {
  const cycle = ((now + flight.offset) % flight.period) / flight.period;
  let x;
  let y;
  let phase;
  if (cycle < 0.34) {
    phase = "up";
    const u = ease(cycle / 0.34);
    x = home.x + (target.x - home.x) * u;
    y = home.y + (target.y - home.y) * u - Math.sin(u * Math.PI) * 28;
  } else if (cycle < 0.58) {
    phase = "work";
    const u = (cycle - 0.34) / 0.24;
    x = target.x + Math.sin(u * Math.PI * 2) * 8;
    y = target.y + Math.cos(u * Math.PI * 2) * 5;
  } else if (cycle < 0.92) {
    phase = "down";
    const u = ease((cycle - 0.58) / 0.34);
    x = target.x + (home.x - target.x) * u;
    y = target.y + (home.y - target.y) * u + Math.sin(u * Math.PI) * 18;
  } else {
    phase = "report";
    const u = (cycle - 0.92) / 0.08;
    x = home.x + Math.sin(u * Math.PI * 2) * 10;
    y = home.y - 8 + Math.cos(u * Math.PI * 2) * 4;
  }
  return { x, y, phase, cycle };
}

function drawHead(img, x, y, size, alpha, which) {
  const sprite = headSprite(img, which || "agent");
  if (!sprite) return;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.drawImage(sprite, x - size / 2, y - size / 2, size, size);
  ctx.restore();
}

function roundRect(x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function draw(now) {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  ctx.clearRect(0, 0, w, h);
  const scene = layout(w, h);
  const focus = state && state.focus_chart;
  drawChart(scene.chart, focus, now);
  const levels = (chartGeom && chartGeom.levels) || defaultLevels(scene.chart);

  const pulse = 1 + Math.sin(now / 280) * 0.035;
  const flash = now < masterFlashUntil;
  const size = scene.master.size * pulse;
  ctx.save();
  const glow = ctx.createRadialGradient(scene.master.x, scene.master.y, size * 0.2, scene.master.x, scene.master.y, size * 0.72);
  glow.addColorStop(0, flash ? "rgba(255,255,255,.35)" : "rgba(190,230,255,.22)");
  glow.addColorStop(1, "rgba(190,230,255,0)");
  ctx.fillStyle = glow;
  ctx.beginPath();
  ctx.arc(scene.master.x, scene.master.y, size * 0.72, 0, Math.PI * 2);
  ctx.fill();
  ctx.shadowColor = flash ? "rgba(255,255,255,.95)" : "rgba(210,240,255,.95)";
  ctx.shadowBlur = flash ? 36 : 20;
  ctx.strokeStyle = flash ? "rgba(255,255,255,.95)" : "rgba(220,245,255,.9)";
  ctx.lineWidth = flash ? 3 : 2;
  ctx.beginPath();
  ctx.arc(scene.master.x, scene.master.y, size * 0.5, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
  drawHead(masterImg, scene.master.x, scene.master.y, size, 1, "master");
  ctx.fillStyle = "#e8eefc";
  ctx.font = "700 12px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("MAÎTRE", scene.master.x, scene.master.y + size * 0.58);

  flights.forEach((flight) => {
    const info = state && state.agents ? state.agents[flight.key] : null;
    if (info && info.pulse && info.pulse !== flight.seenPulse) {
      flight.seenPulse = info.pulse;
    }
    const target = workPoint(flight, scene.chart, levels, now);
    const home = homePoint(scene.master, FLIERS.findIndex((a) => a.key === flight.key));
    const pose = flightPose(flight, home, target, now);
    flight.trail.push({ x: pose.x, y: pose.y });
    if (flight.trail.length > 10) flight.trail.shift();

    if (pose.phase === "report" && now > flight.bubbleUntil) {
      const verdict = verdictOf(info);
      const ms = state && state.latency_ms != null ? Number(state.latency_ms).toFixed(1) : "—";
      flight.bubble = {
        text: verdict.text,
        yes: verdict.yes,
        reason: shortReason(info),
        ms,
      };
      flight.bubbleAt = now;
      flight.bubbleUntil = now + 640;
      flight.flashUntil = now + 280;
      masterFlashUntil = now + 220;
    }

    flight.trail.forEach((pt, i) => {
      const alpha = ((i + 1) / flight.trail.length) * 0.28;
      drawHead(agentImg, pt.x, pt.y, 18 + i, alpha, "agent");
    });
    const headSize = pose.phase === "work" ? 34 : 30;
    drawHead(agentImg, pose.x, pose.y, headSize, 1, "agent");
    ctx.fillStyle = "#e8eefc";
    ctx.font = scene.mobile ? "600 9px sans-serif" : "600 11px sans-serif";
    ctx.textAlign = "center";
    const labelY = pose.y + headSize * 0.62 + (pose.phase === "report" || pose.phase === "down" && pose.y > scene.master.y ? 8 : 0);
    ctx.fillText(flight.label, pose.x, labelY);

    const newest = flights
      .filter((item) => item.bubble && now < item.bubbleUntil)
      .sort((a, b) => (b.bubbleAt || 0) - (a.bubbleAt || 0))
      .slice(0, 2)
      .some((item) => item.key === flight.key);
    if (flight.bubble && now < flight.bubbleUntil && newest) {
      const slot = FLIERS.findIndex((a) => a.key === flight.key);
      const side = slot % 2 === 0 ? -1 : 1;
      const bx = scene.master.x + side * (scene.master.size * 0.78 + 8);
      const by = scene.master.y - 28 + (slot % 3) * 18;
      const bw = scene.mobile ? 108 : 132;
      ctx.fillStyle = "rgba(8,16,28,.92)";
      ctx.strokeStyle = flight.bubble.yes === false ? "#ff5d73" : "#3dffb0";
      roundRect(bx - bw / 2, by - 14, bw, 32, 8);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#e8eefc";
      ctx.font = "700 10px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(flight.bubble.text + " · " + flight.bubble.ms + " ms", bx, by - 1);
      ctx.font = "600 9px sans-serif";
      ctx.fillStyle = "#8ea0c0";
      ctx.fillText(flight.bubble.reason, bx, by + 12);
    }
  });

  requestAnimationFrame(draw);
}
requestAnimationFrame(draw);

function fmt(n, d = 2) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return Number(n).toFixed(d);
}

function renderTables(s) {
  document.getElementById("kpiCash").textContent = fmt(s.bot_cash) + " USDT";
  document.getElementById("kpiEq").textContent = fmt(s.bot_equity) + " USDT";
  const pnl = document.getElementById("kpiPnl");
  pnl.textContent = (s.daily_pnl >= 0 ? "+" : "") + fmt(s.daily_pnl) + " USDT";
  pnl.style.color = s.daily_pnl >= 0 ? "#3dffb0" : "#ff5d73";
  document.getElementById("latPill").textContent = "Latence " + fmt(s.latency_ms, 1) + " ms";
  document.getElementById("kpiFlux").textContent = s.streams_connected ? "connecté" : "reconnexion";
  document.getElementById("modePill").textContent = s.buys_halted ? "STOP" : (s.execution_mode === "PAPER" ? "DÉMO VIRTUEL" : "DEMO AUTO");
  const badge = document.getElementById("demoBadge");
  if (badge) {
    badge.hidden = s.execution_mode !== "PAPER";
    badge.textContent = "MODE DÉMO VIRTUEL – 100 USDT";
  }
  const modeLine = document.getElementById("modeLine");
  if (modeLine && s.execution_mode === "PAPER") {
    modeLine.textContent = "MODE DÉMO VIRTUEL – 100 USDT · capital bot 100 USDT · données Binance réelles · achat seul";
  }
  const strategyModeLine = document.getElementById("strategyModeLine");
  if (strategyModeLine) {
    strategyModeLine.textContent = "MODE " + (s.strategy_mode || "GROK");
  }
  const setupLine = document.getElementById("setupLine");
  if (setupLine) {
    setupLine.textContent = s.setup_actif || (s.strategy_mode === "V3" ? "Stratégie unique : repli Fibonacci V3" : "Mode GROK : décisions discrétionnaires, exécution papier");
  }
  const grokList = document.getElementById("grokList");
  if (grokList) {
    grokList.innerHTML = (s.grok_decisions || []).slice(0, 20).map(d => {
      const when = d.ts_ms ? new Date(d.ts_ms).toLocaleTimeString("fr-FR") : "—";
      const verdict = d.ok ? "OK" : "REFUS";
      return `<li>${when} · ${d.action || "—"} · ${d.symbol || "—"} · ${verdict} · ${d.reason || "—"}</li>`;
    }).join("") || "<li>Aucune décision GROK</li>";
  }
  const zoneLine = document.getElementById("zoneLine");
  if (zoneLine) {
    const grok = (s.strategy_mode || "GROK") !== "V3";
    zoneLine.hidden = grok;
    zoneLine.textContent = grok ? "" : (s.zone || "ZONE : 38,2 % – 61,8 %");
  }
  document.getElementById("resumeBtn").hidden = !s.buys_halted;

  const scanBody = document.querySelector("#scanTable tbody");
  scanBody.innerHTML = (s.scan || []).map(r => `<tr><td>${r.symbol}</td><td>${fmt(r.price, 8)}</td><td>${fmt(r.ratio, 2)}x</td><td>${r.spread == null ? "—" : fmt(r.spread, 3) + " %"}</td><td>${r.etat || (r.signal ? "SIGNAL" : "veille")}</td></tr>`).join("") || "<tr><td colspan='5'>En attente du scan réel…</td></tr>";

  const coinBody = document.querySelector("#coinTable tbody");
  if (coinBody) {
    coinBody.innerHTML = (s.coins || []).map(r => `<tr><td>${r.symbol}</td><td>${r.etat}</td></tr>`).join("") || "<tr><td colspan='2'>Aucun coin suivi</td></tr>";
  }

  const posBody = document.querySelector("#posTable tbody");
  posBody.innerHTML = (s.positions || []).map(p => `<tr><td>${p.symbol}${p.proof ? " · preuve" : ""}</td><td>${p.setup || "—"}</td><td>${fmt(p.entry, 8)}</td><td>${fmt(p.last, 8)}</td><td>${fmt(p.pnl_pct, 2)} %</td><td>${fmt(p.tp, 8)} / ${fmt(p.sl, 8)}</td></tr>`).join("") || "<tr><td colspan='6'>Aucune position</td></tr>";

  const tradeBody = document.querySelector("#tradeTable tbody");
  tradeBody.innerHTML = (s.trades || []).map(t => `<tr><td>${t.symbol}${t.proof ? " · preuve" : ""}</td><td>${t.setup || "—"}</td><td>${t.status}</td><td>${t.pnl_net == null ? "—" : fmt(t.pnl_net, 4)}</td><td>${t.fees == null ? "—" : fmt(t.fees, 4)}</td><td>${t.reason || "—"}</td></tr>`).join("") || "<tr><td colspan='6'>Aucun trade</td></tr>";

  const rejCounts = document.getElementById("rejCounts");
  if (rejCounts) {
    rejCounts.innerHTML = (s.rejection_counts || []).slice(0, 12).map(r => `<li>${r.agent} · ${r.rule} · ${r.count}</li>`).join("") || "<li>Aucun compteur</li>";
  }
  const rejBody = document.querySelector("#rejTable tbody");
  rejBody.innerHTML = (s.rejections || []).map(r => `<tr><td>${r.ts_ms ? new Date(r.ts_ms).toLocaleTimeString("fr-FR") : "—"}</td><td>${r.agent}</td><td>${r.symbol}</td><td>${r.rule || "—"}</td><td>${r.value || "—"}</td><td>${r.threshold || "—"}</td><td>${r.reason}</td></tr>`).join("") || "<tr><td colspan='7'>Aucun refus</td></tr>";

  const cards = document.getElementById("agentCards");
  cards.innerHTML = AGENTS.map(a => {
    const info = (s.agents || {})[a.key] || {};
    return `<div class="agent-card"><b>${a.label}</b><small>${info.state || "veille"}</small><div>${info.detail || ""}</div></div>`;
  }).join("");

  const charts = document.getElementById("charts");
  const entries = Object.entries(s.charts || {});
  charts.innerHTML = entries.map(([sym]) => `<div class="chart"><span>${sym}</span><canvas data-sym="${sym}" width="280" height="120"></canvas><small class="fib-legend" data-fib="${sym}"></small></div>`).join("");
  entries.forEach(([sym, payload]) => {
    const c = charts.querySelector(`canvas[data-sym="${sym}"]`);
    const series = Array.isArray(payload) ? payload : (payload && payload.closes) || [];
    const fib = payload && !Array.isArray(payload) ? payload.fib : null;
    if (!c || !series || series.length < 2) return;
    const g = c.getContext("2d");
    g.clearRect(0, 0, c.width, c.height);
    const fibVals = fib ? [fib.L, fib.H, fib["38.2"], fib["50"], fib["61.8"], fib["78.6"]].filter(v => v != null) : [];
    const min = Math.min(...series, ...fibVals);
    const max = Math.max(...series, ...fibVals);
    const yOf = (v) => c.height - ((v - min) / (max - min || 1)) * (c.height - 8) - 4;
    g.strokeStyle = series[series.length - 1] >= series[0] ? "#3dffb0" : "#ff5d73";
    g.beginPath();
    series.forEach((v, i) => {
      const x = (i / (series.length - 1)) * c.width;
      const y = yOf(v);
      if (i === 0) g.moveTo(x, y); else g.lineTo(x, y);
    });
    g.stroke();
    const legend = charts.querySelector(`small[data-fib="${sym}"]`);
    if (fib && fib.H != null) {
      const lines = [["H", fib.H, "#e8c872"], ["38.2", fib["38.2"], "#4de2ff"], ["61.8", fib["61.8"], "#3dffb0"], ["78.6", fib["78.6"], "#ff5d73"], ["L", fib.L, "#8ea0c0"]];
      lines.forEach(([label, value, color]) => {
        if (value == null) return;
        const y = yOf(value);
        g.strokeStyle = color;
        g.beginPath();
        g.moveTo(0, y);
        g.lineTo(c.width, y);
        g.stroke();
      });
      if (legend) {
        const zone = "ZONE 38,2–61,8 %";
        legend.textContent = [zone, ...lines.filter(([, value]) => value != null).map(([label, value]) => `${label} ${fmt(value, 8)}`)].filter(Boolean).join(" · ");
      }
    } else if (legend) {
      legend.textContent = "";
    }
  });

  document.getElementById("eventList").innerHTML = (s.events || []).map(e => `<li>${new Date(e.ts_ms).toLocaleTimeString("fr-FR")} · ${e.kind} · ${JSON.stringify(e.payload)}</li>`).join("");

  const banner = document.getElementById("banner");
  const bits = [];
  if (s.execution_mode === "PAPER") {
    bits.push("MODE DÉMO VIRTUEL – 100 USDT. Prix et carnets Binance réels. Aucun ordre envoyé à Binance.");
  } else {
    if (!s.demo_ok) bits.push("API démo injoignable depuis cet hôte : affichage des données publiques Binance, aucun ordre hors démo.");
    if (!s.keys_present) bits.push("Clés API démo absentes : le scan peut tourner, les ordres attendent les clés.");
  }
  if (s.last_error) bits.push(s.last_error);
  if (s.target_reached) bits.push("Objectif du jour atteint : plus d'achat jusqu'à 00:00 heure du Koweït.");
  if (s.stopped_until_next_day) bits.push("Arrêt jusqu'au lendemain après -10 USDT.");
  banner.textContent = bits.join(" ");
}

async function poll() {
  try {
    const res = await fetch("/api/state");
    if (res.status === 401) { location.href = "/login"; return; }
    state = await res.json();
    renderTables(state);
  } catch (e) {}
}
setInterval(poll, 800);
poll();

document.getElementById("stopBtn").addEventListener("click", async () => {
  if (!confirm("STOP : arrêter les achats et liquider les positions ?")) return;
  await fetch("/api/stop", { method: "POST" });
  poll();
});
document.getElementById("resumeBtn").addEventListener("click", async () => {
  await fetch("/api/resume", { method: "POST" });
  poll();
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}

document.getElementById("pushBtn").addEventListener("click", async () => {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
    alert("Les alertes iPhone demandent iOS 16.4 ou plus, et l'app ajoutée à l'écran d'accueil.");
    return;
  }
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return;
  const keyRes = await fetch("/api/push/key");
  const { publicKey } = await keyRes.json();
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: urlBase64ToUint8Array(publicKey),
  });
  await fetch("/api/push/subscribe", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(sub),
  });
  alert("Alertes activées sur cet iPhone.");
});
