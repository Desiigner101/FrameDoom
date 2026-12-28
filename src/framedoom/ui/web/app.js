/* FrameDoom web UI - frontend logic.
   Talks to the Python backend via window.pywebview.api (see ui/bridge.py).
   All heavy work is Python-side; JS just polls get_state() and paints. */

"use strict";

let monitoring = false;
let pollTimer = null;
let detailsOpen = false;

function api(){ return window.pywebview && window.pywebview.api; }

/* ---- splash / boot ---- */
const SPLASH_STEPS = [
  "Starting engine...", "Detecting hardware...", "Loading models...", "Ready."
];
function bootSplash(){
  let i = 0;
  const st = document.getElementById("splashStatus");
  const iv = setInterval(()=>{
    i++; if(i < SPLASH_STEPS.length) st.textContent = SPLASH_STEPS[i];
  }, 420);
  // minimum splash time so it doesn't flash; then reveal app
  const minTime = new Promise(r=>setTimeout(r, 1700));
  const ready = whenApiReady();
  Promise.all([minTime, ready]).then(()=>{
    clearInterval(iv);
    st.textContent = "Ready.";
    setTimeout(revealApp, 250);
  });
}
function whenApiReady(){
  return new Promise(resolve=>{
    const check = ()=>{ if(api()){ resolve(); } else { setTimeout(check, 80); } };
    check();
  });
}
function revealApp(){
  document.getElementById("splash").classList.add("hide");
  document.getElementById("app").classList.add("show");
  initDrag();
  initApp();
}

/* ---- init ---- */
async function initApp(){
  try{
    const v = await api().version();
    document.getElementById("verTag").textContent = "v"+v;
    document.getElementById("sbVer").textContent = "v"+v;
  }catch(e){}
  // populate planner dropdowns
  try{
    const games = await api().game_list();
    const gpus = await api().gpu_list();
    const gsel = document.getElementById("plGame");
    const psel = document.getElementById("plGpu");
    games.forEach(g=>{ const o=document.createElement("option");o.textContent=g;gsel.appendChild(o);});
    gpus.forEach(g=>{ const o=document.createElement("option");o.textContent=g;
      if(g.includes("5060")&&!g.includes("TI"))o.selected=true; psel.appendChild(o);});
  }catch(e){}
  refreshML();
}

/* ---- tabs ---- */
function switchTab(el){
  document.querySelectorAll(".tab").forEach(t=>t.classList.remove("active"));
  document.querySelectorAll(".view").forEach(v=>v.classList.remove("active"));
  el.classList.add("active");
  document.getElementById("view-"+el.dataset.view).classList.add("active");
  if(el.dataset.view==="ml") refreshML();
  if(el.dataset.view==="tweaks") loadTweaks();
}

/* ---- PC tweaks ---- */
let lastVerdict = "";
let tweakMode = "all";
async function loadTweaks(){
  const grid = document.getElementById("tweakGrid");
  let tweaks;
  try{
    tweaks = (tweakMode==="rec")
      ? await api().recommended_tweaks(lastVerdict)
      : await api().list_tweaks();
  }catch(e){ return; }
  if(!tweaks || !tweaks.length){ grid.innerHTML='<div class="ml-msg">No tweaks available.</div>'; return; }
  grid.innerHTML = tweaks.map(t=>{
    const cmd = t.command
      ? '<div class="tcmd"><code>'+esc(t.command)+'</code>'+
        '<button class="tcopy" onclick="copyCmd(event,this)" data-cmd="'+escAttr(t.command)+'">Copy</button></div>'
      : '';
    const when = t.applies_when
      ? '<div class="twhen">&#9432; '+esc(t.applies_when)+(t.reversible===false?' &middot; <span style="color:var(--bad)">hard to reverse</span>':'')+'</div>'
      : '';
    return '<div class="tweak" onclick="toggleTweak(this)">'+
      '<div class="thead">'+
        '<span class="tdot"></span>'+
        '<span class="ttitle">'+esc(t.title)+'</span>'+
        '<span class="tcat">'+esc(t.category)+'</span>'+
        '<span class="tdiff">'+esc(t.difficulty||"")+'</span>'+
        '<span class="tchev">&#9662;</span>'+
      '</div>'+
      '<div class="tbody">'+
        '<div class="tdesc">'+esc(t.description)+'</div>'+
        '<div class="tbc">'+
          '<div class="tcell benefit"><div class="tk">&#10003; Benefit</div><div class="tv">'+esc(t.benefit)+'</div></div>'+
          '<div class="tcell cost"><div class="tk">&#9888; Cost</div><div class="tv">'+esc(t.cost)+'</div></div>'+
        '</div>'+
        when + cmd +
      '</div>'+
    '</div>';
  }).join("");
}
function toggleTweak(el){ el.classList.toggle("open"); }
function filterTweaks(el){
  document.querySelectorAll("#tweakFilters .chip").forEach(c=>c.classList.remove("active"));
  el.classList.add("active");
  tweakMode = el.dataset.cat==="rec" ? "rec" : "all";
  loadTweaks();
}
function copyCmd(ev, el){
  ev.stopPropagation();
  const cmd = el.dataset.cmd || "";
  try{ navigator.clipboard.writeText(cmd); }catch(e){}
  const old = el.textContent; el.textContent="Copied!"; el.style.color="var(--good)";
  setTimeout(()=>{ el.textContent=old; el.style.color=""; }, 1000);
}
function escAttr(s){ return String(s==null?"":s).replace(/"/g,"&quot;"); }

/* ---- window controls ---- */
function pywin(action){
  try{ api()["win_"+action] ? api()["win_"+action]() : api().window_control(action); }catch(e){}
}

/* ---- titlebar drag (JS fallback; EdgeChromium ignores -webkit-app-region) ---- */
let dragging=false, dragOffX=0, dragOffY=0, dragRAF=null, dragTargetX=0, dragTargetY=0;
function initDrag(){
  const bar = document.querySelector(".titlebar");
  if(!bar) return;
  bar.addEventListener("mousedown",(e)=>{
    // ignore clicks on interactive controls (buttons)
    if(e.target.closest(".win-btns")) return;
    dragging=true;
    // offset of the pointer inside the window (window screen origin = screenX - clientX)
    dragOffX = e.screenX - window.screenX;
    dragOffY = e.screenY - window.screenY;
    e.preventDefault();
  });
  window.addEventListener("mousemove",(e)=>{
    if(!dragging) return;
    dragTargetX = e.screenX - dragOffX;
    dragTargetY = e.screenY - dragOffY;
    if(dragRAF) return;
    dragRAF = requestAnimationFrame(()=>{
      dragRAF=null;
      try{ api().move_window(dragTargetX, dragTargetY); }catch(_){}
    });
  });
  window.addEventListener("mouseup",()=>{ dragging=false; });
  // double-click titlebar = maximize/restore
  bar.addEventListener("dblclick",(e)=>{ if(!e.target.closest(".win-btns")) pywin("maximize"); });
}

/* ---- monitoring ---- */
async function toggleMonitor(){
  const a = api();
  if(!a){
    document.getElementById("sbStatus").textContent = "Engine not ready, reopening...";
    return;
  }
  if(!monitoring){
    try{
      const game = document.getElementById("gameInput").value;
      const r = await a.start_monitoring(game);
      if(!r || r.ok===false){
        document.getElementById("sbStatus").textContent = "Could not start monitoring";
        return;
      }
      monitoring = true;
      setMonBtn(true);
      document.getElementById("sbDot").style.display="inline-block";
      document.getElementById("sbStatus").textContent="Monitoring live";
      if(pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(poll, 1000);
      poll();
    }catch(err){
      document.getElementById("sbStatus").textContent = "Start failed: "+(err && err.message ? err.message : err);
    }
  } else {
    try{
      const res = await a.stop_monitoring();
      monitoring = false;
      setMonBtn(false);
      clearInterval(pollTimer); pollTimer=null;
      document.getElementById("sbDot").style.display="none";
      const logged = (res && res.logged) || 0;
      document.getElementById("sbStatus").textContent = logged ? ("Logged "+logged+" data points") : "Idle";
      showSessionSummary(res && res.summary);
      refreshML();
    }catch(err){
      monitoring = false; setMonBtn(false);
      document.getElementById("sbStatus").textContent = "Stopped";
    }
  }
}
function setMonBtn(on){
  const b=document.getElementById("monBtn");
  b.className = on ? "btn stop" : "btn primary";
  document.getElementById("monBtnIcon").innerHTML = on ? '<span class="pulse-dot"></span>' : "&#9654;";
  document.getElementById("monBtnTxt").textContent = on ? "Stop monitoring" : "Start monitoring";
}

async function poll(){
  let s;
  try{ s = await api().get_state(); }catch(e){ return; }
  if(!s || !s.monitoring) return;
  // game name sync
  api().set_game(document.getElementById("gameInput").value);

  document.getElementById("gpuName").textContent = s.gpu_name || "GPU";
  setMetric("cpu", s.cpu, "%", s.cpu);
  setMetric("gpu", s.gpu, "%", s.gpu);
  setMetric("vram", s.vram_pct, "%", s.vram_pct);
  // live subtitles: concrete info, not vague words
  setSub("cpuSub", s.cpu, s.cpu>=88?"maxed out":"live");
  setSub("gpuSub", s.gpu, s.gpu>=92?"pinned":"live");
  setSub("vramSub", s.vram_pct, (s.vram_used!=null && s.vram_total!=null)
         ? (s.vram_used+" / "+s.vram_total+" GB") : "live");
  // FPS card (no fixed max -> scale against 120)
  const fpsVal = s.fps==null ? "--" : s.fps;
  document.getElementById("fpsV").textContent = fpsVal;
  document.getElementById("fpsSub").textContent = s.fps==null ? "measuring..." : "live";
  setBar("fpsBar", s.fps==null?0:Math.min(100,(s.fps/120)*100), fpsColor(s.fps));

  // VRAM hero
  if(s.vram_used!=null && s.vram_total!=null){
    const pct = s.vram_pct||0;
    const f = document.getElementById("vhFill");
    f.style.width = Math.min(100,pct)+"%";
    f.style.background = barColor(pct);
    document.getElementById("vhNum").textContent = s.vram_used+" / "+s.vram_total;
  }

  // details
  document.getElementById("ramV").textContent = s.ram_used!=null ? (s.ram_used+" / "+s.ram_total+" GB") : "--";
  document.getElementById("powerV").textContent = s.power!=null ? (s.power+" W") : "--";
  document.getElementById("clockV").textContent = s.clock!=null ? (s.clock+" MHz") : "--";
  document.getElementById("tempV").textContent = s.temp!=null ? (s.temp+" \u00b0C") : "--";
  document.getElementById("fpsMinV").textContent = s.fps_min!=null ? s.fps_min : "--";
  document.getElementById("fpsAvgV").textContent = s.fps_avg!=null ? s.fps_avg : "--";
  document.getElementById("fpsMaxV").textContent = s.fps_max!=null ? s.fps_max : "--";
  document.getElementById("loggedV").textContent = s.logged||0;

  renderDiagnosis(s);
}

function setMetric(id, val, unit, pct){
  const v = document.getElementById(id+"V");
  v.textContent = (val==null?"--":val);
  v.parentElement.classList.toggle("idle", val==null);
  setBar(id+"Bar", pct==null?0:Math.min(100,pct), barColor(pct));
}
function setSub(id, val, text){
  const el = document.getElementById(id);
  if(el) el.textContent = (val==null ? "waiting" : text);
}
function setBar(id, pct, color){
  const el=document.getElementById(id);
  el.style.width = pct+"%"; el.style.background = color;
}
function barColor(p){
  if(p==null) return "var(--faint)";
  if(p>=88) return "var(--bad)";
  if(p>=72) return "var(--warn)";
  return "var(--grad)";
}
function fpsColor(f){
  if(f==null) return "var(--faint)";
  if(f<30) return "var(--bad)";
  if(f<50) return "var(--warn)";
  return "var(--good)";
}

const VERDICT_ICON = {good:"\u2714", warn:"\u26a0", bad:"\u26a1", muted:"\u25cf"};
function renderDiagnosis(s){
  const c = document.getElementById("diagCard");
  lastVerdict = s.verdict || "";
  if(!s.verdict){
    c.innerHTML = '<div class="placeholder"><div class="pico">\u23f3</div><b>Analyzing...</b><span>Collecting samples from your system.</span></div>';
    return;
  }
  const ico = VERDICT_ICON[s.kind] || "\u25cf";
  let html = '<div class="dhead"><div class="verdict-ico '+s.kind+'">'+ico+'</div>'+
    '<div class="verdict '+s.kind+'">'+esc(s.verdict)+'</div>'+
    '<div class="conf-chip">'+Math.round((s.confidence||0)*100)+'% confidence</div></div>'+
    '<div class="summary">'+esc(s.summary)+'</div>';
  if(s.fixes && s.fixes.length){
    html += '<div class="fixes">';
    s.fixes.forEach((f,i)=>{
      const sev = f.severity==="high"?"sev-high":(f.severity==="medium"?"sev-med":"");
      html += '<div class="fix '+sev+'"><div class="ft"><span class="fbadge">Fix '+(i+1)+'</span>'+esc(f.title)+'</div>'+
        '<div class="fr">'+esc(f.reason)+'</div>'+
        (f.impact?'<div class="fi">&#8599; '+esc(f.impact)+'</div>':'')+'</div>';
    });
    html += '</div>';
  }
  c.innerHTML = html;
}

function showSessionSummary(sum){
  const c = document.getElementById("diagCard");
  if(!sum || !sum.samples){
    c.innerHTML = '<div class="placeholder"><div class="pico">&#9632;</div><b>Session ended</b><span>Start again whenever you like.</span></div>';
    return;
  }
  c.innerHTML = '<div class="dhead"><div class="verdict-ico good">&#10003;</div><div class="verdict good">Session summary</div></div>'+
    '<div class="summary">That session: FPS averaged <strong>'+sum.fps_avg+'</strong> '+
    '(min '+sum.fps_min+', max '+sum.fps_max+') across '+sum.samples+' samples. '+
    'All of it was saved to train your personal model.</div>';
}

/* ---- details toggle ---- */
function toggleDetails(){
  detailsOpen = !detailsOpen;
  document.getElementById("detailsGrid").classList.toggle("show", detailsOpen);
  document.getElementById("detailsLink").innerHTML = (detailsOpen?"Hide details &#9652;":"Show details &#9662;");
}

/* ---- ML tab ---- */
async function refreshML(){
  const btn = document.getElementById("mlRefreshBtn");
  if(btn){ btn.classList.add("busy"); }
  let st;
  try{
    st = await api().ml_status();
  }catch(e){
    document.getElementById("mlMsg").textContent = "Could not read your data: "+e;
    if(btn){ btn.classList.remove("busy"); }
    return;
  }
  if(btn){ btn.classList.remove("busy"); }
  if(!st){ return; }
  if(st.error){
    document.getElementById("mlMsg").textContent = "Error: "+st.error;
    return;
  }
  document.getElementById("mlRows").textContent = st.rows_with_fps||0;
  document.getElementById("mlSessions").textContent = st.sessions||0;
  document.getElementById("mlNeeded").textContent = st.needed||150;
  const pct = Math.min(100, ((st.rows_with_fps||0)/(st.needed||150))*100);
  document.getElementById("mlProgress").style.width = pct+"%";
  const badge = document.getElementById("mlBadge");
  const stamp = new Date().toLocaleTimeString([], {hour:"2-digit", minute:"2-digit", second:"2-digit"});
  if(st.trained){
    badge.className="badge"; badge.innerHTML="&#10003; Personal model trained";
    document.getElementById("mlMsg").textContent="Your model is active and refining predictions.";
  } else if(st.ready){
    badge.className="badge"; badge.innerHTML="&#9889; Ready to train";
    document.getElementById("mlMsg").textContent="You have enough data. Click \u201cTrain on my data\u201d.";
  } else {
    badge.className="badge locked"; badge.innerHTML="&#128274; Collecting data";
    const remain = Math.max(0, (st.needed||150) - (st.rows_with_fps||0));
    const tail = monitoring
      ? " Keep playing with monitoring on. "+remain+" to go."
      : " Start monitoring and play to collect more. "+remain+" to go.";
    document.getElementById("mlMsg").textContent=
      "Collected "+(st.rows_with_fps||0)+" of "+(st.needed||150)+" FPS samples."+tail;
  }
  // Visible proof the refresh ran, even when the count did not change.
  const upd = document.getElementById("mlUpdated");
  if(upd){ upd.textContent = "Checked at "+stamp; }
}
async function trainModels(){
  document.getElementById("mlMsg").textContent="Training on your data...";
  let res;
  try{ res = await api().train_models(); }catch(e){ document.getElementById("mlMsg").textContent="Training failed."; return; }
  document.getElementById("mlMsg").textContent = res.message || "Done.";
  refreshML();
}

/* ---- planner ---- */
async function runPlan(){
  const res = await api().run_plan(
    document.getElementById("plGame").value,
    document.getElementById("plGpu").value,
    document.getElementById("plRes").value,
    document.getElementById("plGoal").value);
  const box = document.getElementById("planResult");
  if(!res || !res.ok){ box.innerHTML='<div class="ml-msg">Could not plan: '+esc((res&&res.error)||"unknown")+'</div>'; return; }
  let html = '<div class="fix"><div class="ft">'+esc(res.preset||"Recommendation")+'</div>'+
    '<div class="fr">'+esc(res.summary||"")+'</div></div>';
  if(res.settings && Object.keys(res.settings).length){
    html += '<div class="details show" style="margin-top:12px">';
    for(const [k,v] of Object.entries(res.settings)){
      html += '<div class="mini"><div class="l">'+esc(k)+'</div><div class="v" style="font-size:15px">'+esc(String(v))+'</div></div>';
    }
    html += '</div>';
  }
  box.innerHTML = html;
}

/* ---- update modal ---- */
function openUpdate(){ document.getElementById("updateModal").classList.add("show"); doCheckUpdate(); }
function closeModal(){ document.getElementById("updateModal").classList.remove("show"); }
async function doCheckUpdate(){
  document.getElementById("updStatus").textContent="Checking GitHub...";
  document.getElementById("updNotes").innerHTML="Contacting GitHub...";
  let r;
  try{ r = await api().check_update(); }catch(e){ document.getElementById("updStatus").textContent="Check failed."; return; }
  if(!r || !r.ok){ document.getElementById("updStatus").textContent=(r&&r.message)||"Check failed."; document.getElementById("updNotes").innerHTML=""; return; }
  if(r.available){
    document.getElementById("updStatus").innerHTML='<strong style="color:var(--good)">Update available: v'+esc(r.latest)+'</strong>';
  } else {
    document.getElementById("updStatus").innerHTML='<span style="color:var(--good)">You\u2019re up to date.</span>';
  }
  document.getElementById("updNotes").innerHTML = renderNotes(r.notes||"");
}
/* render GitHub markdown release notes -> clean HTML (no raw ### or **). */
function renderNotes(md){
  if(!md) return "No release notes.";
  const lines = md.replace(/\r\n/g,"\n").split("\n");
  let out=[], inList=false;
  const closeList=()=>{ if(inList){ out.push("</ul>"); inList=false; } };
  for(let raw of lines){
    const line = raw.trim();
    if(!line){ closeList(); continue; }
    let m;
    if((m=line.match(/^#{1,6}\s+(.*)$/))){ closeList(); out.push("<h4>"+inline(m[1])+"</h4>"); continue; }
    if(/^\*\*full changelog/i.test(line)){ closeList(); out.push('<div style="margin-top:8px;color:var(--accent)">'+inline(line)+'</div>'); continue; }
    if((m=line.match(/^[-*]\s+(.*)$/))){ if(!inList){out.push("<ul>");inList=true;} out.push("<li>"+inline(m[1])+"</li>"); continue; }
    closeList(); out.push("<div>"+inline(line)+"</div>");
  }
  closeList();
  return out.join("");
}
function inline(t){ return esc(t).replace(/\*\*(.+?)\*\*/g,"<strong>$1</strong>"); }
function esc(s){ return String(s==null?"":s).replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c])); }

/* ---- overlay (floating HUD) ---- */
let overlayOn = false;
async function toggleOverlay(){
  const a = api();
  if(!a || !a.toggle_overlay) return;
  let res;
  try{ res = await a.toggle_overlay(); }
  catch(e){ setStatus("Overlay error: "+e); return; }
  if(res && res.error){
    setStatus(res.error);
  } else if(res){
    overlayOn = !!res.shown;
    setStatus(overlayOn ? "Overlay shown (press F5 or click Overlay to hide)."
                        : "Overlay hidden.");
  }
  const btn = document.getElementById("ovBtn");
  if(btn){ btn.classList.toggle("on", overlayOn); }
}
function setStatus(msg){
  const el = document.getElementById("sbStatus");
  if(el){ el.textContent = msg; }
}

/* ---- keyboard: swallow the browser's F5 (would reload the whole UI).
   The real overlay toggle is a GLOBAL OS hotkey registered in Python
   (webapp._install_global_f5) so it fires even while the game is focused.
   We keep the button's on/off state in sync by re-reading after a beat,
   since the global hotkey can toggle the overlay without going through JS. ---- */
document.addEventListener("keydown",(e)=>{
  if(e.key==="F5"){
    e.preventDefault();
    // The Python global hotkey already toggled it; just resync the button.
    setTimeout(()=>{ overlayOn = !overlayOn;
      const btn=document.getElementById("ovBtn"); if(btn){ btn.classList.toggle("on", overlayOn); } }, 60);
  }
});

/* boot */
window.addEventListener("DOMContentLoaded", bootSplash);
