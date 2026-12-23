
"use strict";
/* ===== Pure logic (report algorithms only) — also tested in Node ===== */
const LAYOUT=[["A01","motorcycle",0,1],["A02","motorcycle",0,3],["A03","car",0,5],["A04","car",0,7],["A05","accessible",0,9],
["B01","car",2,1],["B02","car",2,3],["B03","car",2,5],["B04","suv",2,7],["B05","suv",2,9],
["C01","car",4,1],["C02","car",4,3],["C03","suv",4,5],["C04","suv",4,7],["C05","emergency",4,9],
["D01","motorcycle",6,1],["D02","car",6,3],["D03","car",6,5],["D04","suv",6,7],["D05","emergency",6,9]];
const SAMPLE_FREE=new Set(["A01","A03","A05","B03","B05","C02","C05","D04"]);
function makeState(sample=true){
  const slots=LAYOUT.map(([id,type,r,c])=>({id,type,r,c,
    status:(sample&&!SAMPLE_FREE.has(id))?"occupied":"available",
    vehicle:(sample&&!SAMPLE_FREE.has(id))?"SAMPLE-"+id:null}));
  return {rows:8,cols:10,entry:[7,0],slots,attempts:0,successes:0};
}
function obstaclesFor(state,targetId){
  const blocked=new Set();
  for(let r=0;r<state.rows;r+=2)for(const c of[2,4,6,8])blocked.add(r+","+c);
  for(const s of state.slots)if(s.id!==targetId)blocked.add(s.r+","+s.c);
  return blocked;
}
function neighbours(state,[r,c],blocked){
  return [[r-1,c],[r+1,c],[r,c-1],[r,c+1]].filter(([nr,nc])=>nr>=0&&nc>=0&&nr<state.rows&&nc<state.cols&&!blocked.has(nr+","+nc));
}
function reconstruct(parent,goal){
  const path=[goal];let k=goal.join(",");
  while(parent[k]){path.push(parent[k]);k=parent[k].join(",");}
  return path.reverse();
}
function bfs(state,start,goal,blocked){
  const q=[start],seen=new Set([start.join(",")]),parent={},visited=[];
  while(q.length){const cur=q.shift();visited.push(cur);
    if(cur.join()===goal.join())return{found:true,path:reconstruct(parent,goal),nodes:visited.length,visited,algorithm:"bfs"};
    for(const n of neighbours(state,cur,blocked)){const k=n.join(",");
      if(!seen.has(k)){seen.add(k);parent[k]=cur;q.push(n);}}}
  return{found:false,path:[],nodes:visited.length,visited,algorithm:"bfs"};
}
function astar(state,start,goal,blocked){
  const h=p=>Math.abs(p[0]-goal[0])+Math.abs(p[1]-goal[1]);
  const open=[{p:start,f:h(start),g:0}],gScore={[start.join(",")]:0},parent={},closed=new Set(),visited=[];
  while(open.length){open.sort((a,b)=>a.f-b.f||h(a.p)-h(b.p));const cur=open.shift(),k=cur.p.join(",");
    if(closed.has(k))continue;closed.add(k);visited.push(cur.p);
    if(k===goal.join())return{found:true,path:reconstruct(parent,goal),nodes:visited.length,visited,algorithm:"astar"};
    for(const n of neighbours(state,cur.p,blocked)){const g=cur.g+1,nk=n.join(",");
      if(g<(gScore[nk]??Infinity)){gScore[nk]=g;parent[nk]=cur.p;open.push({p:n,g,f:g+h(n)});}}}
  return{found:false,path:[],nodes:visited.length,visited,algorithm:"astar"};
}
function findPath(state,slot,algo){const fn=algo==="bfs"?bfs:astar;return fn(state,state.entry,[slot.r,slot.c],obstaclesFor(state,slot.id));}
function penalty(vehicle,slot){
  if(slot.type==="accessible"){if(!vehicle.accessible)return null;
    if(vehicle.type==="car"||vehicle.type==="suv")return 0;
    if(vehicle.type==="emergency")return 10;return null;}
  if(vehicle.type===slot.type)return 0;
  if(vehicle.type==="emergency"&&(slot.type==="car"||slot.type==="suv"))return 10;
  return null;
}
function candidates(state,vehicle,algo="astar"){
  const out=[];
  for(const slot of state.slots){
    if(slot.status!=="available")continue;
    const pen=penalty(vehicle,slot);if(pen===null)continue;
    const route=findPath(state,slot,algo);if(!route.found)continue;
    const distance=route.path.length-1;
    out.push({slot,utility:100-2*distance-pen,distance,path:route.path,nodes:route.nodes});
  }
  out.sort((a,b)=>{
    const tier=x=>(vehicle.type==="emergency"&&x.slot.type==="emergency")?0:1;
    return tier(a)-tier(b)||b.utility-a.utility||a.distance-b.distance||a.slot.id.localeCompare(b.slot.id);});
  return out;
}
function allocate(state,vehicle,algo="astar"){
  state.attempts++;
  if(state.slots.some(s=>s.vehicle===vehicle.id&&(s.status==="occupied"||s.status==="assigned")))
    return{success:false,explanation:vehicle.id+" already holds a slot."};
  const best=candidates(state,vehicle,algo)[0];
  if(!best)return{success:false,explanation:"No qualifying slot for "+vehicle.id+"."};
  best.slot.status="assigned";best.slot.vehicle=vehicle.id;state.successes++;
  return{success:true,...best,explanation:`${vehicle.id} → ${best.slot.id} (greedy utility U=${best.utility}, ${best.distance} moves via ${algo==="bfs"?"BFS":"A*"}).`};
}
if(typeof module!=="undefined")module.exports={makeState,bfs,astar,findPath,candidates,allocate,obstaclesFor};
/* ===== Browser UI (shared by every page; state persists across pages) ===== */
if (typeof document !== "undefined") {
const STORE_KEY = "parkmind-state-v2";
let state = loadState();
let selected = state.selected || null;
let moving = [], autoTimer = null, counter = state.counter || 101;
let paths = {}, top3 = [], explored = {algo: "astar", upto: 0, timer: null};
const COLORS = ["#e11d48","#2563eb","#f59e0b","#10b981","#8b5cf6","#ec4899","#f97316","#06b6d4","#eab308","#64748b"];
const colorFor = id => COLORS[[...String(id)].reduce((a,c)=>a+c.charCodeAt(0),0) % COLORS.length];
const $ = id => document.getElementById(id);
const MX = 24, MY = 44, CW = 84;

function loadState() {
  try {
    const raw = localStorage.getItem(STORE_KEY);
    if (raw) {
      const s = JSON.parse(raw);
      // A car that was mid-drive when the page changed has arrived.
      for (const slot of s.slots) if (slot.status === "assigned") slot.status = "occupied";
      s.activity = s.activity || []; s.scans = s.scans || [];
      return s;
    }
  } catch (e) { /* fresh start below */ }
  const s = makeState(true);
  s.activity = []; s.scans = []; s.lastScan = null; s.selected = null; s.counter = 101;
  return s;
}
function saveState() {
  state.selected = selected; state.counter = counter;
  try { localStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch (e) {}
}
function log(msg) {
  state.activity.push(`[${new Date().toLocaleTimeString()}] ${msg}`);
  state.activity = state.activity.slice(-80); saveState(); renderLog();
}
function renderLog() {
  const el = $("log");
  if (el) { el.textContent = state.activity.join("\n");
            el.scrollTop = el.scrollHeight; }
  const sl = $("scanLog");
  if (sl) sl.textContent = [...state.scans].reverse().join("\n");
}
function scan(plate, action, slot) {
  const conf = 94 + Math.floor(Math.random() * 6);
  state.lastScan = {plate, action, slot, conf};
  state.scans.push(`[${new Date().toLocaleTimeString()}] 📷 ${action} ${plate} (${conf}%) slot ${slot}`);
  state.scans = state.scans.slice(-40); saveState(); renderScan(); renderLog();
}
function renderScan() {
  const el = $("scan"); if (!el) return;
  const s = state.lastScan;
  el.textContent = s ? s.plate : "— — —";
  const d = $("scanDetail");
  if (d) d.textContent = s
    ? `📷 ANPR ${s.action}: ${s.plate} read (${s.conf}% confidence) → slot ${s.slot} · barrier OPEN`
    : "Scanner ready at the gate.";
}

/* ---------- lot drawing (dashboard + paths pages) ---------- */
function lotCanvas() { return $("lot"); }
function cellH(canvas) { return Math.min(60, (canvas.height - MY - 16) / state.rows); }
function center(canvas, r, c) { return [MX + c * CW + CW / 2, MY + r * cellH(canvas) + cellH(canvas) / 2]; }
function roundedRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  if (ctx.roundRect) { ctx.roundRect(x, y, w, h, r); return; }
  ctx.rect(x, y, w, h);
}
function drawCar(ctx, x, y, angle, color, label) {
  ctx.save(); ctx.translate(x, y); ctx.rotate(angle);
  ctx.fillStyle = "#111827";
  [[-14,-15],[10,-15],[-14,11],[10,11]].forEach(([wx,wy]) => ctx.fillRect(wx, wy, 11, 5));
  ctx.fillStyle = color; ctx.strokeStyle = "#0f172a";
  roundedRect(ctx, -23, -14, 46, 28, 8); ctx.fill(); ctx.stroke();
  ctx.fillStyle = "#bae6fd"; roundedRect(ctx, -10, -11, 20, 22, 5); ctx.fill();
  ctx.fillStyle = "#1e3a5f"; ctx.fillRect(-10, -11, 9, 22);
  ctx.fillStyle = "#fef08a";
  ctx.beginPath(); ctx.arc(21,-8,3,0,7); ctx.arc(21,8,3,0,7); ctx.fill();
  ctx.restore();
  if (label) { ctx.fillStyle = "#fff"; ctx.font = "bold 8px Segoe UI";
    ctx.textAlign = "center"; ctx.fillText(label, x, y + 24); }
}
function drawPath(canvas, cells, color, offset, dash) {
  if (!cells || cells.length < 2) return;
  const ctx = canvas.getContext("2d");
  ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 3; ctx.setLineDash(dash || []);
  ctx.beginPath();
  cells.forEach(([r,c], i) => { const [x,y] = center(canvas, r, c);
    i ? ctx.lineTo(x + offset, y + offset * .6) : ctx.moveTo(x + offset, y + offset * .6); });
  ctx.stroke(); ctx.restore();
}
function draw() {
  const canvas = lotCanvas(); if (!canvas) return;
  const ctx = canvas.getContext("2d"), ch = cellH(canvas);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#f1f5f9"; ctx.font = "bold 15px Segoe UI"; ctx.textAlign = "left";
  ctx.fillText(`PARKMIND PARKING — ${state.slots.length} SLOTS`, MX, 24);
  ctx.fillStyle = "#94a3b8"; ctx.font = "11px Segoe UI"; ctx.textAlign = "right";
  ctx.fillText("ENTRY / EXIT ▼ bottom-left gate", canvas.width - MX, 24);
  for (let r = 0; r < state.rows; r++) if (r % 2 === 1) {
    ctx.fillStyle = "#2b3a52"; ctx.fillRect(MX, MY + r * ch, state.cols * CW, ch);
    ctx.strokeStyle = "#facc15"; ctx.setLineDash([16,16]); ctx.beginPath();
    ctx.moveTo(MX + 8, MY + r * ch + ch / 2);
    ctx.lineTo(MX + state.cols * CW - 8, MY + r * ch + ch / 2); ctx.stroke(); ctx.setLineDash([]);
  }
  ctx.fillStyle = "#2b3a52"; ctx.fillRect(MX, MY, CW, state.rows * ch);
  for (let r = 0; r < state.rows; r += 2) for (const c of [2,4,6,8]) {
    ctx.fillStyle = "#14532d"; ctx.fillRect(MX + c * CW + 30, MY + r * ch + 7, CW - 60, ch - 14);
    ctx.fillStyle = "#22c55e"; ctx.beginPath();
    ctx.ellipse(MX + c * CW + CW / 2, MY + r * ch + ch / 2, 10, ch / 3, 0, 0, 7); ctx.fill();
  }
  const fill = {available:"#14532d",occupied:"#3f2d2d",assigned:"#1e3a5f",reserved:"#713f12",disabled:"#374151"};
  const edge = {available:"#22c55e",occupied:"#ef4444",assigned:"#38bdf8",reserved:"#f59e0b",disabled:"#6b7280"};
  for (const s of state.slots) {
    const x = MX + s.c * CW + 5, y = MY + s.r * ch + 4, w = CW - 10, h = ch - 8;
    const [cx, cy] = center(canvas, s.r, s.c);
    ctx.fillStyle = fill[s.status];
    ctx.strokeStyle = s.id === selected ? "#fff" : edge[s.status];
    ctx.lineWidth = s.id === selected ? 3 : 2;
    ctx.fillRect(x, y, w, h); ctx.strokeRect(x, y, w, h);
    ctx.strokeStyle = "#e2e8f0"; ctx.lineWidth = 2; ctx.beginPath();
    ctx.moveTo(x+3,y+h-3); ctx.lineTo(x+3,y+3); ctx.lineTo(x+w-3,y+3); ctx.lineTo(x+w-3,y+h-3); ctx.stroke();
    if (s.status === "occupied") drawCar(ctx, cx, cy + 5, -Math.PI/2, colorFor(s.vehicle), null);
    else if (s.status === "available") { ctx.fillStyle = "#22c55e";
      ctx.font = "bold 20px Segoe UI"; ctx.textAlign = "center"; ctx.fillText("P", cx, cy + 12); }
    else { ctx.fillStyle = edge[s.status]; ctx.font = "bold 9px Segoe UI";
      ctx.textAlign = "center"; ctx.fillText(s.status.toUpperCase(), cx, cy + 10); }
    ctx.fillStyle = "#0f172a"; ctx.fillRect(x + 2, y + 1, w - 4, 14);
    ctx.fillStyle = "#f1f5f9"; ctx.font = "bold 8px Segoe UI"; ctx.textAlign = "center";
    ctx.fillText(`${s.id} · ${s.type.toUpperCase()}`, cx, y + 11);
    if (s.vehicle) { ctx.fillStyle = "#fff"; ctx.font = "bold 7px Segoe UI";
      ctx.fillText(s.vehicle, cx, y + h - 4); }
  }
  const [gx, gy] = center(canvas, state.entry[0], state.entry[1]);
  ctx.fillStyle = "#052e16"; ctx.strokeStyle = "#22c55e";
  ctx.fillRect(gx-36, gy-26, 72, 52); ctx.strokeRect(gx-36, gy-26, 72, 52);
  ctx.fillStyle = "#22c55e"; ctx.font = "bold 9px Segoe UI"; ctx.textAlign = "center";
  ctx.fillText("ENTRY", gx + 8, gy - 14);
  ctx.fillStyle = "#f59e0b"; ctx.fillText("EXIT", gx + 8, gy + 20);
  ctx.strokeStyle = "#f8fafc"; ctx.lineWidth = 5; ctx.beginPath();
  ctx.moveTo(gx - 30, gy + 2);
  ctx.lineTo(gx - 30 + 52 * Math.cos(moving.length ? -0.9 : 0),
             gy + 2 + 52 * Math.sin(moving.length ? -0.9 : 0)); ctx.stroke();
  // explored cells (paths page search animation)
  const exp = paths[explored.algo];
  if (exp && explored.upto > 0) {
    ctx.fillStyle = explored.algo === "bfs" ? "rgba(56,189,248,.45)" : "rgba(34,197,94,.45)";
    for (const [r,c] of exp.visited.slice(0, explored.upto))
      ctx.fillRect(MX + c * CW + 10, MY + r * ch + 8, CW - 20, ch - 16);
  }
  top3.forEach((cand, i) => {
    drawPath(canvas, cand.path, ["#facc15","#fb923c","#e879f9"][i], (i - 1) * 7, [8,5]);
    const [lx, ly] = center(canvas, cand.slot.r, cand.slot.c);
    ctx.fillStyle = "#0f172a"; ctx.fillRect(lx - 36, ly - 32, 72, 15);
    ctx.fillStyle = ["#facc15","#fb923c","#e879f9"][i];
    ctx.font = "bold 8px Segoe UI"; ctx.textAlign = "center";
    ctx.fillText(`#${i+1} ${cand.slot.id} U=${cand.utility}`, lx, ly - 21);
  });
  if (paths.bfs) drawPath(canvas, paths.bfs.path, "#38bdf8", -7);
  if (paths.astar) drawPath(canvas, paths.astar.path, "#22c55e", 7);
  if (moving.length) { const car = moving[0];
    drawCar(ctx, car.x, car.y, car.angle, car.color, car.id); }
}

/* ---------- shared rendering ---------- */
function refresh() {
  saveState();
  const count = st => state.slots.filter(s => s.status === st).length;
  const set = (id, v) => { const el = $(id); if (el) el.textContent = v; };
  set("kFree", count("available")); set("kOcc", count("occupied"));
  set("kAsg", count("assigned")); set("kTotal", state.slots.length);
  set("kUtil", Math.round(100 * (count("occupied") + count("assigned")) / state.slots.length) + "%");
  set("kOk", state.successes + "/" + state.attempts);
  renderRegistry(); renderSensors(); renderScan(); renderLog(); drawCameras();
  for (const id of ["target", "adminSlot"]) {
    const sel = $(id); if (!sel) continue;
    const keep = sel.value;
    sel.innerHTML = state.slots.map(s => `<option>${s.id}</option>`).join("");
    if (state.slots.some(s => s.id === keep)) sel.value = keep;
    else if (selected) sel.value = selected;
  }
  const info = $("adminInfo");
  if (info) {
    const s = state.slots.find(x => x.id === selected);
    info.textContent = s
      ? `Selected: slot ${s.id} (${s.type}, ${s.status}) — ${s.vehicle || "no vehicle"}`
      : "Select a slot above or click one on the Dashboard lot.";
  }
  draw();
}
function renderRegistry() {
  const body = $("registry"); if (!body) return;
  const q = ($("search") ? $("search").value : "").trim().toLowerCase();
  body.innerHTML = state.slots
    .filter(s => !q || s.id.toLowerCase().includes(q) ||
                 (s.vehicle || "").toLowerCase().includes(q))
    .map(s => `<tr data-slot="${s.id}" class="${s.id === selected ? "sel" : ""}">
      <td>${s.id}</td><td>${s.vehicle || "—"}</td><td>${s.type}</td>
      <td class="${s.status === "occupied" ? "occ" : s.status === "available" ? "free" :
                    s.status === "assigned" ? "asg" : "oth"}">${s.status.toUpperCase()}</td></tr>`)
    .join("");
  body.querySelectorAll("tr").forEach(tr => tr.onclick = () => {
    selected = tr.dataset.slot; refresh();
  });
  const sum = $("registrySummary");
  if (sum) sum.textContent =
    `${state.slots.filter(s => s.status === "occupied").length} vehicle(s) parked · ` +
    `${state.slots.length} slots total · ` +
    `${state.slots.filter(s => s.status === "available").length} free`;
}
function renderSensors() {
  const el = $("sensors"); if (!el) return;
  el.innerHTML = state.slots.map(s =>
    `<div style="background:${s.status === "occupied" ? "#7f1d1d" :
      s.status === "available" ? "#14532d" :
      s.status === "assigned" ? "#1e3a5f" : "#713f12"}">${s.id}</div>`).join("");
}
function drawCameras() {
  const gate = $("camGate"); if (!gate) return;
  const stamp = new Date().toLocaleTimeString();
  const feeds = [["camGate","gate"],["camOverview","all"],["camNorth","north"],["camSouth","south"]];
  for (const [id, kind] of feeds) {
    const canvas = $(id); if (!canvas) continue;
    const ctx = canvas.getContext("2d"), W = canvas.width, H = canvas.height;
    ctx.fillStyle = "#0b1220"; ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = "#ef4444"; ctx.beginPath(); ctx.arc(12, 12, 5, 0, 7); ctx.fill();
    ctx.font = "bold 9px Segoe UI"; ctx.textAlign = "left"; ctx.fillText("REC", 21, 15);
    ctx.fillStyle = "#94a3b8"; ctx.textAlign = "right"; ctx.fillText(stamp, W - 8, 15);
    if (kind === "gate") {
      ctx.fillStyle = "#1e293b"; ctx.fillRect(20, 44, W - 40, H - 64);
      ctx.fillStyle = "#94a3b8"; ctx.textAlign = "center"; ctx.font = "bold 11px Segoe UI";
      ctx.fillText("ANPR GATE", W / 2, 66);
      ctx.fillStyle = "#facc15"; ctx.font = "bold 26px Consolas,monospace";
      ctx.fillText(state.lastScan ? state.lastScan.plate : "— — —", W / 2, 100);
      ctx.fillStyle = moving.length ? "#22c55e" : "#f59e0b"; ctx.font = "bold 11px Segoe UI";
      ctx.fillText(moving.length ? "BARRIER OPEN" : "BARRIER CLOSED", W / 2, 124);
      continue;
    }
    const rows = kind === "all" ? [...Array(state.rows).keys()]
      : kind === "north" ? [0,1,2,3].filter(r => r < state.rows)
      : [...Array(state.rows).keys()].slice(4);
    if (!rows.length) continue;
    const cw = (W - 16) / state.cols, ch = (H - 36) / rows.length;
    rows.forEach((r, ri) => {
      for (let c = 0; c < state.cols; c++) {
        const slot = state.slots.find(s => s.r === r && s.c === c);
        ctx.fillStyle = !slot ? "#16233a"
          : slot.status === "occupied" ? colorFor(slot.vehicle)
          : slot.status === "assigned" ? "#38bdf8"
          : slot.status === "available" ? "#14532d" : "#f59e0b";
        ctx.fillRect(8 + c * cw + 1, 24 + ri * ch + 1, cw - 2, ch - 2);
      }
    });
  }
}

/* ---------- paths ---------- */
function setPaths(slotId) {
  const slot = state.slots.find(s => s.id === slotId); if (!slot) return;
  paths = {bfs: findPath(state, slot, "bfs"), astar: findPath(state, slot, "astar")};
  const target = $("target"); if (target) target.value = slotId;
  const body = $("paths"); if (!body) return;
  const shortest = Math.min(paths.bfs.path.length, paths.astar.path.length) - 1;
  body.innerHTML = [["BFS","#38bdf8",paths.bfs],["A*","#22c55e",paths.astar]]
    .map(([name, color, r]) => `<tr style="color:${color}"><td>${name}</td>
      <td>${r.path.length - 1} moves</td><td>${r.nodes}</td>
      <td>${r.path.length - 1 === shortest ? "✓ yes" : "—"}</td></tr>`).join("");
  const sum = $("pathsSummary");
  if (sum) sum.textContent =
    `Gate → ${slotId}: shortest route ${shortest} moves. A* expanded ` +
    `${paths.astar.nodes} nodes vs BFS ${paths.bfs.nodes} — why the agent prefers A*.`;
}
function showPaths() {
  selected = $("target").value; explored.upto = 0;
  setPaths(selected);
  log(`🧭 Showing BFS (blue) + A* (green) paths to ${selected}.`);
  refresh();
}
function formVehicle() {
  return {id: ($("vid") ? $("vid").value.trim() : "") || "V101",
          type: $("vtype") ? $("vtype").value : "car",
          accessible: $("acc") ? $("acc").checked : false};
}
function showTop3() {
  const vehicle = formVehicle();
  const algo = $("algo") ? $("algo").value : "astar";
  top3 = candidates(state, vehicle, algo).slice(0, 3);
  const el = $("top3");
  if (el) el.innerHTML = top3.map((c, i) =>
    `${i+1}. ${c.slot.id} utility ${c.utility} · ${c.distance} moves`).join("<br>")
    || "No qualifying slot.";
  if (top3.length) setPaths(top3[0].slot.id);
  log(`🏆 Top ${top3.length} slots by greedy utility drawn on the lot.`);
  refresh();
}
function animateExploration() {
  const slotId = $("target").value;
  if (!paths.bfs || $("target").value !== slotId) setPaths(slotId);
  explored.algo = $("exploreAlgo").value; explored.upto = 0;
  clearInterval(explored.timer);
  explored.timer = setInterval(() => {
    explored.upto += 2; draw();
    const result = paths[explored.algo];
    if (result && explored.upto >= result.visited.length) {
      clearInterval(explored.timer);
      log(`🔍 ${explored.algo === "bfs" ? "BFS" : "A*"} explored ${result.nodes} cells to reach ${slotId}.`);
      refresh();
    }
  }, 55);
  refresh();
}

/* ---------- driving ---------- */
function queueCar(id, type, slot, cells, direction) {
  const canvas = lotCanvas(); if (!canvas) return;
  const pts = cells.map(([r,c]) => center(canvas, r, c));
  if (direction === "in") pts.unshift([pts[0][0], pts[0][1] + 52]);
  else pts.push([pts[pts.length-1][0], pts[pts.length-1][1] + 52]);
  moving.push({id, type, slot: slot.id, pts, i: 1,
    x: pts[0][0], y: pts[0][1], angle: -Math.PI/2,
    color: colorFor(id), direction});
  if (moving.length === 1) requestAnimationFrame(animate);
}
function animate() {
  const car = moving[0]; if (!car) { refresh(); return; }
  const [tx, ty] = car.pts[car.i];
  const dx = tx - car.x, dy = ty - car.y, dist = Math.hypot(dx, dy), step = 3.4;
  if (dist > 1 && !(car.direction === "out" && car.i === 1)) car.angle = Math.atan2(dy, dx);
  if (dist <= step) { car.x = tx; car.y = ty; car.i++; }
  else { car.x += dx / dist * step; car.y += dy / dist * step; }
  if (car.i >= car.pts.length) {
    moving.shift();
    const slot = state.slots.find(s => s.id === car.slot);
    if (car.direction === "in" && slot && slot.vehicle === car.id) {
      slot.status = "occupied"; log(`✅ ${car.id} parked in ${car.slot}.`);
    } else log(`👋 ${car.id} left — slot ${car.slot} is free.`);
    refresh();
  } else draw();
  if (moving.length) requestAnimationFrame(animate);
}
function arrive(vehicle) {
  const algo = $("algo") ? $("algo").value : "astar";
  top3 = candidates(state, vehicle, algo).slice(0, 3);
  const result = allocate(state, vehicle, algo);
  if (!result.success) { log("⚠ " + result.explanation); refresh(); return false; }
  selected = result.slot.id; setPaths(result.slot.id);
  scan(vehicle.id, "ENTRY", result.slot.id);
  log("🚗 " + result.explanation + " Driving in…");
  queueCar(vehicle.id, vehicle.type, result.slot, result.path, "in");
  refresh(); return true;
}
function arriveFromForm() {
  const vehicle = formVehicle();
  if (!$("vid").value.trim()) { alert("Enter a vehicle ID / plate."); return; }
  if (arrive(vehicle)) $("vid").value = "V" + (++counter);
}
function randomArrive() {
  const free = state.slots.filter(s => s.status === "available");
  if (!free.length) { log("⚠ Lot is full."); refresh(); return; }
  const slot = free[Math.floor(Math.random() * free.length)];
  arrive({id: ["LEA","ICT","RWP","KHI"][Math.floor(Math.random()*4)] + "-" +
              (100 + Math.floor(Math.random()*900)),
          type: slot.type === "accessible" ? "car" : slot.type,
          accessible: slot.type === "accessible"});
}
function departSelected() {
  const slot = state.slots.find(s => s.id === selected);
  if (!slot) { alert("Click a parked car / slot first."); return; }
  if (slot.status !== "occupied") {
    log(`⚠ Slot ${slot.id} is ${slot.status} — no parked car to send out.`);
    refresh(); return;
  }
  const vehicle = slot.vehicle;
  const route = findPath(state, slot, $("algo") ? $("algo").value : "astar");
  slot.status = "available"; slot.vehicle = null; top3 = [];
  setPaths(slot.id); scan(vehicle, "EXIT", slot.id);
  log(`🚙 ${vehicle} is leaving slot ${slot.id}…`);
  queueCar(vehicle, slot.type, slot, [...route.path].reverse(), "out");
  refresh();
}
function toggleAuto() {
  const btn = $("autoBtn");
  if (autoTimer) { clearInterval(autoTimer); autoTimer = null;
    if (btn) btn.textContent = "▶ START AUTO TRAFFIC";
    log("Auto traffic stopped."); refresh(); return; }
  if (btn) btn.textContent = "⏸ STOP AUTO TRAFFIC";
  log("Auto traffic ON — cars arrive and leave by themselves.");
  autoTimer = setInterval(() => {
    const occ = state.slots.filter(s => s.status === "occupied");
    const free = state.slots.filter(s => s.status === "available");
    if (!free.length || (occ.length >= 15 && Math.random() < .75)) {
      selected = occ[Math.floor(Math.random()*occ.length)].id; departSelected();
    } else if (!occ.length || Math.random() < .62) randomArrive();
    else { selected = occ[Math.floor(Math.random()*occ.length)].id; departSelected(); }
  }, 2600);
  refresh();
}

/* ---------- admin ---------- */
function adminSlot() {
  const id = $("adminSlot") ? $("adminSlot").value : selected;
  return state.slots.find(s => s.id === id);
}
function adminAdd() {
  if (moving.length) { alert("Wait for the driving car to finish."); return; }
  const id = $("newSlot").value.trim();
  if (!id || state.slots.some(s => s.id === id)) {
    alert("Choose a new, unique slot ID."); return; }
  const used = new Set(state.slots.map(s => s.r + "," + s.c));
  let pos = null;
  for (let r = 0; r < state.rows && !pos; r += 2)
    for (const c of [1,3,5,7,9]) if (!used.has(r + "," + c)) { pos = [r,c]; break; }
  if (!pos) { pos = [state.rows, 1]; state.rows += 2; state.entry = [state.rows - 1, 0]; }
  state.slots.push({id, type: $("newType").value, r: pos[0], c: pos[1],
                    status: "available", vehicle: null});
  state.slots.sort((a,b) => a.id.localeCompare(b.id));
  selected = id;
  log(`➕ Admin added slot ${id}. Lot now has ${state.slots.length} slots.`);
  refresh();
}
function adminRemove() {
  const slot = adminSlot();
  if (!slot) { alert("Select a slot first."); return; }
  if (slot.vehicle && !confirm(`Force-remove ${slot.id} and evict ${slot.vehicle}?`)) return;
  state.slots = state.slots.filter(s => s.id !== slot.id);
  selected = null; paths = {}; top3 = [];
  log(`🗑 Admin removed slot ${slot.id}. Lot now has ${state.slots.length} slots.`);
  refresh();
}
function adminStatus(status) {
  const slot = adminSlot();
  if (!slot) { alert("Select a slot first."); return; }
  if (slot.status === "occupied" || slot.status === "assigned") {
    alert("Send the car out first."); return; }
  slot.status = status; slot.vehicle = null; selected = slot.id;
  log(`Slot ${slot.id} set to ${status}.`); refresh();
}
function clearAll() {
  let n = 0;
  for (const s of state.slots) if (s.vehicle) { s.vehicle = null; s.status = "available"; n++; }
  log(`🧹 Admin cleared ${n} car(s).`); refresh();
}
function resetLot(sample) {
  const activity = state.activity, scans = state.scans;
  state = makeState(sample);
  state.activity = activity; state.scans = scans;
  state.lastScan = null; state.selected = null; state.counter = counter;
  moving = []; paths = {}; top3 = []; selected = null;
  log(sample ? "Lot reset: 12 cars parked, 8 free."
             : "Lot reset: empty, all 20 slots free.");
  refresh();
}
function exportCsv() {
  const rows = [["slot_id","vehicle_number","slot_type","status"],
    ...state.slots.map(s => [s.id, s.vehicle || "", s.type, s.status])];
  const blob = new Blob([rows.map(r => r.join(",")).join("\n")],
                        {type: "text/csv"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "parkmind_registry.csv"; a.click();
  URL.revokeObjectURL(a.href);
  log("⬇ Vehicle registry exported to CSV."); refresh();
}

/* ---------- page init ---------- */
function initPage(page) {
  const canvas = lotCanvas();
  if (canvas) canvas.addEventListener("click", e => {
    const rect = canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) * canvas.width / rect.width;
    const y = (e.clientY - rect.top) * canvas.height / rect.height;
    const col = Math.floor((x - MX) / CW);
    const row = Math.floor((y - MY) / cellH(canvas));
    const slot = state.slots.find(s => s.r === row && s.c === col);
    if (slot) { selected = slot.id;
      if (slot.vehicle && $("vid")) $("vid").value = slot.vehicle;
      refresh(); }
  });
  const search = $("search");
  if (search) search.addEventListener("input", renderRegistry);
  const adminSel = $("adminSlot");
  if (adminSel) adminSel.addEventListener("change", () => {
    selected = adminSel.value; refresh(); });
  refresh();
  if (page === "dashboard" || page === "paths") {
    setPaths(selected || "C02"); refresh();
  }
  if (!state.activity.length)
    log("ParkMind running on localhost. Use the page links above — Dashboard, Vehicles, Paths, Admin, Cameras.");
}
/* Inline onclick handlers need these on window. */
Object.assign(window, {arriveFromForm, randomArrive, departSelected,
  toggleAuto, showPaths, showTop3, animateExploration, adminAdd,
  adminRemove, adminStatus, clearAll, resetLot, exportCsv, initPage});
}
