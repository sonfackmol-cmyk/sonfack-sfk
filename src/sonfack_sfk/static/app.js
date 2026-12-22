const AGENTS = [
  { key: "scout", label: "Scout" },
  { key: "filtre", label: "Filtre" },
  { key: "marche", label: "Marché" },
  { key: "tendance", label: "Tendance" },
  { key: "sniper", label: "Sniper" },
  { key: "risque", label: "Risque" },
  { key: "sortie", label: "Sortie" },
  { key: "maitre", label: "Maître" },
];

const canvas = document.getElementById("stage");
const ctx = canvas.getContext("2d");
let state = null;
let t0 = performance.now();

function resize() {
  const ratio = window.devicePixelRatio || 1;
  const w = canvas.clientWidth;
  const h = Math.max(420, Math.round(w * 0.52));
  canvas.width = Math.round(w * ratio);
  canvas.height = Math.round(h * ratio);
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
}
window.addEventListener("resize", resize);
resize();

function agentColor(agent) {
  if (!agent) return "#8ea0c0";
  const s = (agent.state || "").toLowerCase();
  if (s.includes("refus") || s.includes("emergency")) return "#ff5d73";
  if (s.includes("achat") || s.includes("oui") || s.includes("vente") || s.includes("oco")) return "#3dffb0";
  if (s.includes("scan") || s.includes("travail")) return "#4de2ff";
  return "#e8c872";
}

function draw(now) {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  ctx.clearRect(0, 0, w, h);
  const cx = w / 2;
  const cy = h / 2;
  const t = (now - t0) / 1000;

  // charts background ribbons
  ctx.save();
  ctx.globalAlpha = 0.18;
  ctx.strokeStyle = "#4de2ff";
  ctx.beginPath();
  for (let x = 0; x < w; x += 4) {
    const y = cy + Math.sin(x * 0.02 + t * 1.6) * 28 + Math.sin(x * 0.01 - t) * 12;
    if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.stroke();
  ctx.restore();

  // sphere
  const pulse = 1 + Math.sin(t * 3) * 0.03;
  const r = Math.min(w, h) * 0.13 * pulse;
  const grd = ctx.createRadialGradient(cx - r * 0.3, cy - r * 0.35, r * 0.1, cx, cy, r);
  grd.addColorStop(0, "#fff4c8");
  grd.addColorStop(0.35, "#e8c872");
  grd.addColorStop(0.75, "#3a2c10");
  grd.addColorStop(1, "rgba(10,14,24,0)");
  ctx.beginPath();
  ctx.fillStyle = grd;
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath();
  ctx.strokeStyle = "rgba(232,200,114,.55)";
  ctx.lineWidth = 2;
  ctx.arc(cx, cy, r + 10 + Math.sin(t * 4) * 3, 0, Math.PI * 2);
  ctx.stroke();

  ctx.fillStyle = "#1a1408";
  ctx.font = "700 13px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("SFK", cx, cy + 4);

  AGENTS.forEach((agent, i) => {
    const info = state && state.agents ? state.agents[agent.key] : null;
    const base = (Math.PI * 2 * i) / AGENTS.length - Math.PI / 2;
    const orbit = Math.min(w, h) * 0.34;
    const work = Math.sin(t * 7 + i * 0.9);
    const radial = orbit + work * 26;
    const ang = base + Math.sin(t * 1.4 + i) * 0.08;
    const x = cx + Math.cos(ang) * radial;
    const y = cy + Math.sin(ang) * radial + Math.sin(t * 8 + i) * 10;
    const color = agentColor(info);

    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.globalAlpha = 0.35;
    ctx.moveTo(cx, cy);
    ctx.lineTo(x, y);
    ctx.stroke();
    ctx.globalAlpha = 1;

    const recently = info && info.pulse && Date.now() - info.pulse < 1200;
    const size = recently ? 16 : 12;
    ctx.beginPath();
    ctx.fillStyle = color;
    ctx.shadowColor = color;
    ctx.shadowBlur = recently ? 24 : 10;
    ctx.arc(x, y, size, 0, Math.PI * 2);
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.fillStyle = "#e8eefc";
    ctx.font = "600 12px sans-serif";
    ctx.fillText(agent.label, x, y + 28);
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
  document.getElementById("kpiFlux").textContent = s.demo_ok ? (s.streams_connected ? "connecté" : "reconnexion") : (s.scan && s.scan.length ? "aperçu public" : "reconnexion");
  document.getElementById("modePill").textContent = s.buys_halted ? "STOP" : "DEMO AUTO";
  document.getElementById("resumeBtn").hidden = !s.buys_halted;

  const scanBody = document.querySelector("#scanTable tbody");
  scanBody.innerHTML = (s.scan || []).map(r => `<tr><td>${r.symbol}</td><td>${fmt(r.price, 8)}</td><td>${fmt(r.ratio, 2)}x</td><td>${r.spread == null ? "—" : fmt(r.spread, 3) + " %"}</td><td>${r.signal ? "SIGNAL" : "veille"}</td></tr>`).join("") || "<tr><td colspan='5'>En attente du scan réel…</td></tr>";

  const posBody = document.querySelector("#posTable tbody");
  posBody.innerHTML = (s.positions || []).map(p => `<tr><td>${p.symbol}${p.proof ? " · preuve" : ""}</td><td>${fmt(p.entry, 8)}</td><td>${fmt(p.last, 8)}</td><td>${fmt(p.pnl_pct, 2)} %</td><td>${fmt(p.tp, 8)} / ${fmt(p.sl, 8)}</td></tr>`).join("") || "<tr><td colspan='5'>Aucune position</td></tr>";

  const tradeBody = document.querySelector("#tradeTable tbody");
  tradeBody.innerHTML = (s.trades || []).map(t => `<tr><td>${t.symbol}${t.proof ? " · preuve" : ""}</td><td>${t.status}</td><td>${t.pnl_net == null ? "—" : fmt(t.pnl_net, 4)}</td><td>${t.reason || "—"}</td></tr>`).join("") || "<tr><td colspan='4'>Aucun trade</td></tr>";

  const rejBody = document.querySelector("#rejTable tbody");
  rejBody.innerHTML = (s.rejections || []).map(r => `<tr><td>${r.agent}</td><td>${r.symbol}</td><td>${r.reason}</td></tr>`).join("") || "<tr><td colspan='3'>Aucun refus</td></tr>";

  const cards = document.getElementById("agentCards");
  cards.innerHTML = AGENTS.map(a => {
    const info = (s.agents || {})[a.key] || {};
    return `<div class="agent-card"><b>${a.label}</b><small>${info.state || "veille"}</small><div>${info.detail || ""}</div></div>`;
  }).join("");

  const charts = document.getElementById("charts");
  const entries = Object.entries(s.charts || {});
  charts.innerHTML = entries.map(([sym]) => `<div class="chart"><span>${sym}</span><canvas data-sym="${sym}" width="280" height="90"></canvas></div>`).join("");
  entries.forEach(([sym, series]) => {
    const c = charts.querySelector(`canvas[data-sym="${sym}"]`);
    if (!c || !series || series.length < 2) return;
    const g = c.getContext("2d");
    g.clearRect(0, 0, c.width, c.height);
    const min = Math.min(...series);
    const max = Math.max(...series);
    g.strokeStyle = series[series.length - 1] >= series[0] ? "#3dffb0" : "#ff5d73";
    g.beginPath();
    series.forEach((v, i) => {
      const x = (i / (series.length - 1)) * c.width;
      const y = c.height - ((v - min) / (max - min || 1)) * (c.height - 8) - 4;
      if (i === 0) g.moveTo(x, y); else g.lineTo(x, y);
    });
    g.stroke();
  });

  document.getElementById("eventList").innerHTML = (s.events || []).map(e => `<li>${new Date(e.ts_ms).toLocaleTimeString("fr-FR")} · ${e.kind} · ${JSON.stringify(e.payload)}</li>`).join("");

  const banner = document.getElementById("banner");
  const bits = [];
  if (!s.demo_ok) bits.push("API démo injoignable depuis cet hôte : affichage des données publiques Binance, aucun ordre hors démo.");
  if (!s.keys_present) bits.push("Clés API démo absentes : le scan peut tourner, les ordres attendent les clés.");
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
