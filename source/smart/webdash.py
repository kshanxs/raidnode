# smart/webdash.py - the bot as a web page (and headless mode).
#
# A built-in web server showing the bot's status, the emulator screen, settings, and the log, with
# Start / Pause / Resume / Stop / Back off controls and pause/resume webhooks. By default it only
# answers on this computer (127.0.0.1). Opening it to the home network requires a password, and
# authentication uses HttpOnly SameSite=Strict session cookies or Authorization: Bearer headers.
# `run_bot.py --headless` starts the bot with no window and this page as its only face.
import hmac
import ipaddress
import json
import math
import os
import secrets
import threading
import time
from collections import OrderedDict
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from smart import service

_SESSION_COOKIE = 'crb_session'
_MAX_BODY_BYTES = 1_048_576
_MAX_SESSIONS = 64
_LOGIN_MAX_FAILURES = 10
_LOGIN_WINDOW_S = 60.0
_lock = threading.Lock()
_server = {
    'obj': None,
    'thread': None,
    'password': '',
    'host': '127.0.0.1',
    'port': 0,
    'sessions': OrderedDict(),
    'login_failures': {},
}

_LOGO_SVG = (
    '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M12 2.5L20 6v5.8c0 4.6-3.2 8.2-8 9.7-4.8-1.5-8-5.1-8-9.7V6l8-3.5z" '
    'stroke="#ff3b5c" stroke-width="1.6" stroke-linejoin="round"/>'
    '<circle cx="12" cy="11.5" r="2" fill="#e5a93c"/>'
    '<path d="M12 9.5V7M10.3 12.6L8 14M13.7 12.6L16 14" stroke="#e5a93c" stroke-width="1.5" stroke-linecap="round"/>'
    '</svg>'
)

LOGIN_PAGE = '''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RaidNode — Sign in</title><style>
:root{
  --bg:#141415;--surface:#19191b;--raised:#232325;--line:rgba(237,237,237,0.08);
  --line-strong:rgba(237,237,237,0.16);--text:#ededed;--text-2:#a1a1a6;--text-3:#85858b;
  --accent:#ff3b5c;--err:#e5484d;--ease:cubic-bezier(0.22,1,0.36,1)
}
*{box-sizing:border-box}
body{font:400 14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,system-ui,sans-serif;
  background:var(--bg);color:var(--text);margin:0;min-height:100vh;display:flex;align-items:center;
  justify-content:center;padding:24px;-webkit-font-smoothing:antialiased}
.card{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:24px;
  width:100%;max-width:360px}
.brand{display:flex;align-items:center;gap:8px;margin-bottom:16px}
.brand span{font-size:16px;font-weight:500;letter-spacing:-0.01em}
h1{font-size:20px;font-weight:500;margin:0 0 4px;letter-spacing:-0.01em}
p{margin:0 0 20px;color:var(--text-2);font-size:13px}
label{display:block;font-size:12px;color:var(--text-2);margin-bottom:8px}
input{width:100%;height:36px;padding:0 12px;border-radius:8px;border:1px solid var(--line-strong);
  background:var(--bg);color:var(--text);font:inherit;margin-bottom:12px;
  transition:border-color 150ms var(--ease)}
input:focus-visible{outline:2px solid var(--text-2);outline-offset:2px;border-color:transparent}
button{width:100%;height:36px;padding:0 16px;border-radius:8px;border:0;background:var(--text);
  color:var(--bg);font:inherit;font-weight:500;cursor:pointer;
  transition:opacity 150ms var(--ease),transform 120ms var(--ease)}
button:hover{opacity:.9}button:active{transform:scale(0.98)}
button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.err{color:var(--err);font-size:12px;min-height:16px;margin-top:12px}
</style></head><body><form class="card" id="f">
<div class="brand">''' + _LOGO_SVG + '''<span>RaidNode</span></div>
<h1>Sign in</h1>
<p>Enter the dashboard password to access this node</p>
<label for="pw">Password</label>
<input id="pw" type="password" autocomplete="current-password" placeholder="Password" required autofocus>
<button type="submit">Continue</button>
<div class="err" id="err" role="alert"></div></form>
<script>
document.getElementById('f').addEventListener('submit',async e=>{
  e.preventDefault();
  const err=document.getElementById('err');err.textContent='';
  try{
    const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({password:document.getElementById('pw').value})});
    if(r.ok){location.reload();return;}
    const d=await r.json().catch(()=>({}));
    err.textContent=d.error||'Invalid password';
  }catch(_){err.textContent='Connection failed';}
});
</script></body></html>'''

PAGE = '''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RaidNode</title><style>
:root{
  --deep:#0f0f10;--bg:#141415;--surface:#19191b;--raised:#232325;
  --line:rgba(237,237,237,0.08);--line-strong:rgba(237,237,237,0.14);
  --text:#ededed;--text-2:#a1a1a6;--text-3:#85858b;
  --accent:#ff3b5c;--ok:#4cc38a;--warn:#e5a93c;--err:#e5484d;
  --mono:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;
  --ease:cubic-bezier(0.22,1,0.36,1)
}
*{box-sizing:border-box}
body{font:400 14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,system-ui,sans-serif;
  background:var(--bg);color:var(--text);margin:0;-webkit-font-smoothing:antialiased}
.shell{max-width:1280px;margin:0 auto;padding:0 24px 32px}
header{height:56px;display:flex;align-items:center;justify-content:space-between;gap:16px;
  border-bottom:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:8px;min-width:0}
.brand-name{font-size:16px;font-weight:500;letter-spacing:-0.01em}
.state-pill{display:inline-flex;align-items:center;gap:8px;font-size:12px;color:var(--text-2);
  margin-left:12px;padding:4px 8px;border-radius:6px;background:var(--surface);border:1px solid var(--line);
  font-variant-numeric:tabular-nums}
.dot{width:8px;height:8px;border-radius:99px;background:var(--text-3);flex:none}
.dot.running{background:var(--ok)}.dot.paused,.dot.hold{background:var(--warn)}
.tabs{display:flex;gap:24px;border-bottom:1px solid var(--line);margin-bottom:24px}
.tab{position:relative;height:44px;padding:0;border:0;background:transparent;color:var(--text-2);
  font:inherit;font-weight:400;cursor:pointer;transition:color 150ms var(--ease)}
.tab:hover{color:var(--text)}
.tab.active{color:var(--text);font-weight:500}
.tab.active::after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:2px;background:var(--accent)}
.tab:focus-visible{outline:2px solid var(--text-2);outline-offset:4px;border-radius:4px}
.panel{display:none}.panel.active{display:block}
.toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px}
.btn-group{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
button{height:36px;padding:0 16px;border-radius:8px;border:1px solid var(--line-strong);
  background:var(--raised);color:var(--text);font:inherit;font-weight:400;cursor:pointer;
  box-shadow:inset 0 1px 0 rgba(255,255,255,0.06);
  transition:background-color 150ms var(--ease),border-color 150ms var(--ease),transform 120ms var(--ease)}
button:hover:not(:disabled){background:#2c2c2f;border-color:rgba(237,237,237,0.22)}
button:active:not(:disabled){transform:scale(0.98)}
button:disabled{opacity:.45;cursor:not-allowed}
button:focus-visible{outline:2px solid var(--text-2);outline-offset:2px}
button.primary{background:var(--text);color:var(--bg);border-color:transparent;font-weight:500;box-shadow:none}
button.primary:hover:not(:disabled){background:#dcdce0}
button.quiet{background:transparent;border-color:var(--line);color:var(--text-2);box-shadow:none;height:32px;padding:0 12px;font-size:13px}
button.quiet:hover:not(:disabled){background:var(--surface);color:var(--text)}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:16px}
.stat{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:16px 20px;min-width:0}
.stat-label{font-size:12px;color:var(--text-2);margin-bottom:8px}
.stat-val{font-size:28px;font-weight:500;line-height:1.1;letter-spacing:-0.02em;font-variant-numeric:tabular-nums;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stat-meta{font-size:12px;color:var(--text-3);margin-top:8px;font-family:var(--mono);font-variant-numeric:tabular-nums}
.viewport{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:8px}
.viewport-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;
  padding:4px 8px 8px;font-size:12px;color:var(--text-3);font-family:var(--mono)}
.viewport img{width:100%;border-radius:8px;display:block;background:var(--deep);
  aspect-ratio:16/9;object-fit:contain;border:1px solid var(--line)}
.summary-text{font-size:13px;color:var(--text-2);margin:0;white-space:pre-line;min-width:0}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:20px 24px;margin-bottom:16px;min-width:0}
.sec-title{font-size:14px;font-weight:500;color:var(--text);margin:0 0 12px}
.setting{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px 24px;align-items:center;
  padding:12px 0;border-top:1px solid var(--line);min-width:0}
.setting:first-of-type{border-top:0;padding-top:0}
.setting:last-of-type{padding-bottom:0}
.setting-info{min-width:0}
.setting label{font-size:14px;font-weight:400;color:var(--text);display:block;overflow-wrap:anywhere}
.setting-key{font-size:12px;color:var(--text-3);font-family:var(--mono);margin-left:8px}
.help{font-size:12px;color:var(--text-2);margin-top:4px;overflow-wrap:anywhere}
input[type=text],input[type=number],input[type=password],select{
  height:36px;padding:0 12px;border-radius:8px;border:1px solid var(--line-strong);
  background:var(--deep);color:var(--text);font:inherit;font-size:13px;min-width:200px;max-width:100%;
  font-variant-numeric:tabular-nums;transition:border-color 150ms var(--ease)}
input:focus-visible,select:focus-visible{outline:2px solid var(--text-2);outline-offset:2px;border-color:transparent}
input[type=checkbox]{width:18px;height:18px;accent-color:var(--accent);cursor:pointer}
.banner{background:rgba(229,169,60,0.08);border:1px solid rgba(229,169,60,0.28);color:#f3d295;
  padding:12px 16px;border-radius:8px;font-size:13px;margin-bottom:16px;display:none}
.msg{font-size:13px;color:var(--ok)}.msg.err{color:var(--err)}
pre{background:var(--deep);border:1px solid var(--line);padding:16px;border-radius:12px;
  white-space:pre-wrap;overflow-wrap:anywhere;font:400 12px/1.6 var(--mono);color:var(--text-2);
  max-height:600px;overflow:auto;margin:0}
[hidden]{display:none!important}
.meta-line{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:12px;color:var(--text-3);font-family:var(--mono);
  font-variant-numeric:tabular-nums;margin:0 0 16px}
.meta-line b{font-weight:500;color:var(--text-2)}
.card-head{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:8px 16px;margin-bottom:12px}
.card-head .sec-title{margin:0 0 4px}
.readout{font-size:12px;color:var(--text-3);font-family:var(--mono);font-variant-numeric:tabular-nums;min-height:18px}
.seg{display:inline-flex;gap:2px;padding:2px;border:1px solid var(--line);border-radius:8px;background:var(--deep)}
.seg button{height:28px;padding:0 12px;border:0;border-radius:6px;background:transparent;box-shadow:none;
  color:var(--text-2);font-size:12px}
.seg button:hover:not(:disabled){background:var(--surface);color:var(--text)}
.seg button[aria-pressed="true"],.seg button[aria-pressed="true"]:hover:not(:disabled){background:var(--raised);
  color:var(--text);font-weight:500}
#hourlySvg{display:block;width:100%;height:160px}
#hourlySvg .bar{fill:var(--text-3)}#hourlySvg .bar.hot{fill:var(--text)}
#hourlySvg .axis{stroke:var(--line-strong);stroke-width:1}#hourlySvg .grid{stroke:var(--line);stroke-width:1}
#hourlySvg .tick{fill:var(--text-3);font:400 10px var(--mono);font-variant-numeric:tabular-nums}
#hourlySvg .empty{fill:var(--text-3);font-size:12px}
#hourlySvg .hit{fill:transparent}
.inst{display:grid;grid-template-columns:minmax(0,1fr) auto auto 88px;gap:4px 16px;align-items:center;
  padding:8px 0;font-size:13px}
.inst+.inst{border-top:1px solid var(--line)}
.inst-name{overflow-wrap:anywhere}
.mono{font-family:var(--mono);font-size:12px;color:var(--text-2);font-variant-numeric:tabular-nums}
.badge{display:inline-flex;align-items:center;gap:8px;font-size:12px;color:var(--text-2)}
.check{display:inline-flex;align-items:center;gap:8px;font-size:13px;color:var(--text-2);cursor:pointer;white-space:nowrap}
a.btn-link{display:inline-flex;align-items:center;height:32px;padding:0 12px;border-radius:8px;border:1px solid var(--line);
  color:var(--text-2);font-size:13px;text-decoration:none;
  transition:background-color 150ms var(--ease),color 150ms var(--ease)}
a.btn-link:hover{background:var(--surface);color:var(--text)}
a.btn-link:focus-visible{outline:2px solid var(--text-2);outline-offset:2px}
@media(max-width:860px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:640px){
  .shell{padding:0 16px 24px}
  .setting{grid-template-columns:1fr}
  input[type=text],input[type=number],input[type=password],select{width:100%;min-width:0}
  .state-pill{margin-left:0}
  .inst{grid-template-columns:minmax(0,1fr) auto}
}
</style></head><body><div class="shell">
<header>
  <div class="brand">''' + _LOGO_SVG + '''<span class="brand-name">RaidNode</span>
    <span class="state-pill"><span class="dot" id="stateDot"></span><span id="stateLabel">Stopped</span></span>
  </div>
  <button class="quiet" id="logoutBtn" onclick="logout()">Sign out</button>
</header>
<nav class="tabs" aria-label="Dashboard sections">
  <button class="tab active" data-tab="control" onclick="showTab('control')">Control</button>
  <button class="tab" data-tab="settings" onclick="showTab('settings')">Settings</button>
  <button class="tab" data-tab="logs" onclick="showTab('logs')">Logs</button>
</nav>
<section id="tab-control" class="panel active">
  <div class="toolbar">
    <div class="btn-group">
      <button class="primary" onclick="act('start')">Start</button>
      <button onclick="act('pause')">Pause</button>
      <button onclick="act('resume')">Resume</button>
      <button onclick="act('stop')">Stop</button>
      <button class="quiet" onclick="backoff()">Back off 20m</button>
    </div>
    <p class="summary-text" id="status">Connecting to node</p>
  </div>
  <div class="meta-line" id="schedInfo" hidden></div>
  <div class="stats">
    <div class="stat"><div class="stat-label">Attacks</div><div class="stat-val" id="stAttacks">—</div><div class="stat-meta" id="stElapsed">Session 00:00:00</div></div>
    <div class="stat"><div class="stat-label">Gold gained</div><div class="stat-val" id="stGold">—</div><div class="stat-meta">This session</div></div>
    <div class="stat"><div class="stat-label">Elixir gained</div><div class="stat-val" id="stElixir">—</div><div class="stat-meta">This session</div></div>
    <div class="stat"><div class="stat-label">Dark gained</div><div class="stat-val" id="stDark">—</div><div class="stat-meta">This session</div></div>
  </div>
  <div class="card" id="hourlyCard">
    <div class="card-head">
      <div><div class="sec-title">Hourly loot · 24h</div><div class="readout" id="hourlyReadout">Loading</div></div>
      <div class="seg" role="group" aria-label="Resource">
        <button data-res="gold" aria-pressed="true" onclick="setRes('gold')">Gold</button>
        <button data-res="elixir" aria-pressed="false" onclick="setRes('elixir')">Elixir</button>
        <button data-res="dark" aria-pressed="false" onclick="setRes('dark')">Dark</button>
      </div>
    </div>
    <svg id="hourlySvg" role="img" aria-label="Loot won per hour over the last 24 hours"></svg>
  </div>
  <div class="card" id="instancesCard" hidden>
    <div class="card-head"><div class="sec-title">Instances</div><span class="mono" id="instancesSummary"></span></div>
    <div id="instancesList"></div>
  </div>
  <div class="viewport">
    <div class="viewport-bar"><span>Live feed · 1600×900</span><span id="feedTs">Waiting for frame</span></div>
    <img id="shot" alt="Android device screen">
  </div>
</section>
<section id="tab-settings" class="panel">
  <div id="lockBanner" class="banner">Bot is running — stop it before editing settings</div>
  <div class="toolbar">
    <div class="btn-group" style="flex:1;min-width:0">
      <input type="text" id="filter" placeholder="Filter settings" oninput="renderSettings()" style="flex:1;max-width:320px">
      <button class="primary" id="saveBtn" onclick="saveSettings()">Save changes</button>
      <span id="saveMsg" class="msg" role="status"></span>
    </div>
  </div>
  <div id="settingsWrap">Loading settings</div>
</section>
<section id="tab-logs" class="panel">
  <div class="toolbar">
    <div class="btn-group" style="flex:1;min-width:0">
      <input type="text" id="logSearch" placeholder="Search logs" aria-label="Search logs" oninput="renderLog()" style="flex:1;max-width:320px">
      <select id="logLevel" aria-label="Severity" onchange="renderLog()" style="min-width:120px">
        <option value="all">All</option><option value="info">Info</option>
        <option value="warn">Warn</option><option value="error">Error</option>
      </select>
      <label class="check"><input type="checkbox" id="logFollow" onchange="setFollow(this.checked)">Follow logs</label>
    </div>
    <div class="btn-group">
      <button class="quiet" onclick="refreshLog()">Refresh</button>
      <a class="btn-link" id="supportLink" href="/api/support.json" download="raidnode-support.json">Export support bundle</a>
    </div>
  </div>
  <div class="meta-line" id="logMeta">Latest 300 lines from the active session log</div>
  <pre id="log"></pre>
</section>
</div>
<script>
let catalog=null,settings={},dirty={},running=false;
let activeTab='control',rawLogText='',hourly=[],hourlyRes='gold',follow=true;
try{follow=localStorage.getItem('rn_follow_logs')!=='0';}catch(_){}
const fmt=n=>typeof n==='number'?n.toLocaleString():'—';
function showTab(name){
  activeTab=name;
  document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('active',b.dataset.tab===name));
  document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('active',p.id==='tab-'+name));
  if(name==='settings'&&!catalog)loadSettings();
  if(name==='logs')refreshLog();
  if(name==='control')refreshHourly();
}
function fmtDur(sec){
  sec=Math.max(0,Math.round(Number(sec)||0));
  const h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60,pad=n=>String(n).padStart(2,'0');
  return h?h+'h '+pad(m)+'m':m?m+'m '+pad(s)+'s':s+'s';
}
function firstNum(o,keys){
  for(const k of keys){const v=o[k];if(typeof v==='number'&&isFinite(v))return v;}
  return null;
}
function renderSchedule(sc){
  const el=document.getElementById('schedInfo');
  if(!sc||typeof sc!=='object'){el.hidden=true;return;}
  const m=String(sc.mode||sc.state||'').toLowerCase().replace(/[\\s-]+/g,'_');
  const mode=m==='break'||m==='on_break'?'Break':(m.startsWith('off')||m==='inactive')?'Off hours':'Active';
  const left=firstNum(sc,['seconds_left','next_change_in','countdown_seconds','next_change_seconds']);
  const up=firstNum(sc,['uptime_seconds','uptime']);
  const b=document.createElement('b');b.textContent=mode;
  const parts=[b];
  if(left!==null)parts.push((mode==='Active'?'Pauses in ':mode==='Break'?'Resumes in ':'Starts in ')+fmtDur(left));
  if(up!==null)parts.push('Uptime '+fmtDur(up));
  el.replaceChildren(...parts.map(p=>{const s=document.createElement('span');s.append(p);return s;}));
  el.hidden=false;
}
function renderInstances(list){
  const card=document.getElementById('instancesCard'),wrap=document.getElementById('instancesList');
  if(!Array.isArray(list)||!list.length){card.hidden=true;return;}
  let up=0;
  wrap.replaceChildren(...list.map(it=>{
    const cell=(cls,text)=>{const e=document.createElement('span');e.className=cls;e.textContent=text;return e;};
    const dot=cell('dot'+(it.running?' running':''),'');
    const badge=cell('badge','');badge.append(dot,it.running?'Running':'Stopped');
    if(it.running)up++;
    const row=document.createElement('div');row.className='inst';
    row.append(cell('inst-name',String(it.name??'')),cell('mono','Port '+String(it.port??'—')),badge,
      cell('mono',it.pid!=null?'PID '+String(it.pid):'—'));
    return row;
  }));
  document.getElementById('instancesSummary').textContent=up+' of '+list.length+' running';
  card.hidden=false;
}
const SVGNS='http://www.w3.org/2000/svg';
function svgEl(tag,attrs,text){
  const e=document.createElementNS(SVGNS,tag);
  for(const [k,v] of Object.entries(attrs||{}))e.setAttribute(k,String(v));
  if(text!=null)e.textContent=text;
  return e;
}
const shortNum=n=>n>=1e6?(n/1e6).toFixed(n>=1e7?0:1)+'M':n>=1e3?Math.round(n/1e3)+'k':String(n);
async function refreshHourly(){
  try{const r=await api('/api/hourly?hours=24');if(r.ok){hourly=await r.json();drawHourly();}}catch(_){}
}
function setRes(res){
  hourlyRes=res;
  document.querySelectorAll('.seg button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.res===res)));
  drawHourly();
}
function drawHourly(){
  const svg=document.getElementById('hourlySvg'),readout=document.getElementById('hourlyReadout');
  const rows=Array.isArray(hourly)?hourly:[],res=hourlyRes;
  const W=Math.max(240,Math.round(svg.getBoundingClientRect().width)||720),H=160,top=16,base=H-20;
  svg.setAttribute('viewBox','0 0 '+W+' '+H);
  svg.replaceChildren(svgEl('line',{x1:0,x2:W,y1:base+0.5,y2:base+0.5,class:'axis'}));
  const vals=rows.map(r=>Math.max(0,Number(r[res])||0));
  const attacks=rows.reduce((a,r)=>a+(Number(r.attacks)||0),0),total=vals.reduce((a,v)=>a+v,0);
  const summary=attacks?fmt(total)+' '+res+' · '+fmt(attacks)+' attack'+(attacks===1?'':'s')
    :'No attacks in the last 24 hours';
  readout.textContent=summary;
  if(!attacks){
    svg.appendChild(svgEl('text',{x:W/2,y:base/2+top/2,'text-anchor':'middle',class:'empty'},'No attacks yet'));
    return;
  }
  const max=Math.max(...vals,1),n=rows.length,slot=W/n,bw=Math.max(1,slot-2);
  svg.append(svgEl('line',{x1:0,x2:W,y1:top+0.5,y2:top+0.5,class:'grid'}),
    svgEl('text',{x:0,y:top-6,class:'tick'},shortNum(max)+' '+res));
  rows.forEach((r,i)=>{
    const x=i*slot+1,v=vals[i];
    let h=Math.round(v/max*(base-top));
    if(v>0&&h<2)h=2;
    let bar=null;
    if(h>0){
      const y=base-h,rad=Math.min(4,bw/2,h);
      bar=svgEl('path',{class:'bar',d:'M'+x+','+base+'V'+(y+rad)+'Q'+x+','+y+' '+(x+rad)+','+y
        +'H'+(x+bw-rad)+'Q'+(x+bw)+','+y+' '+(x+bw)+','+(y+rad)+'V'+base+'Z'});
      svg.appendChild(bar);
    }
    const detail=r.hour+' · '+fmt(v)+' '+res+' · '+fmt(Number(r.attacks)||0)+' attack'+(r.attacks===1?'':'s');
    const hit=svgEl('rect',{class:'hit',x:i*slot,y:0,width:slot,height:base});
    hit.appendChild(svgEl('title',{},detail));
    hit.addEventListener('mouseenter',()=>{if(bar)bar.classList.add('hot');readout.textContent=detail;});
    hit.addEventListener('mouseleave',()=>{if(bar)bar.classList.remove('hot');readout.textContent=summary;});
    svg.appendChild(hit);
    if((n-1-i)%6===0){
      const anchor=i===n-1?'end':i===0?'start':'middle',tx=anchor==='end'?W:anchor==='start'?0:x+bw/2;
      svg.appendChild(svgEl('text',{x:tx,y:H-4,'text-anchor':anchor,class:'tick'},r.hour));
    }
  });
}
let resizeTimer=0;
window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(drawHourly,150);});
async function api(p,opts){
  const r=await fetch(p,Object.assign({credentials:'same-origin'},opts||{}));
  if(r.status===403){location.reload();throw new Error('Auth required');}
  return r;
}
async function refresh(){
  try{
    const s=await (await api('/api/status')).json();
    running=Boolean(s.running);
    const dot=document.getElementById('stateDot'),lbl=document.getElementById('stateLabel');
    if(!running){dot.className='dot';lbl.textContent='Stopped';}
    else if(s.backing_off_seconds>0){dot.className='dot hold';lbl.textContent='Hold '+Math.ceil(s.backing_off_seconds/60)+'m';}
    else if(s.paused){dot.className='dot paused';lbl.textContent='Paused';}
    else{dot.className='dot running';lbl.textContent='Running';}
    document.getElementById('status').textContent=s.text||'';
    document.getElementById('stAttacks').textContent='attacks' in s?fmt(s.attacks):'—';
    document.getElementById('stGold').textContent='gold' in s?fmt(s.gold):'—';
    document.getElementById('stElixir').textContent='elixir' in s?fmt(s.elixir):'—';
    document.getElementById('stDark').textContent='dark' in s?fmt(s.dark):'—';
    if(s.elapsed)document.getElementById('stElapsed').textContent='Session '+s.elapsed;
    document.getElementById('lockBanner').style.display=running?'block':'none';
    const saveBtn=document.getElementById('saveBtn');if(saveBtn)saveBtn.disabled=running;
    document.getElementById('shot').src='/api/screenshot.png?_='+Date.now();
    document.getElementById('feedTs').textContent='Updated '+new Date().toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'});
    renderSchedule(s.schedule);
    renderInstances(s.instances);
  }catch(_){}
}
const ERR_RE=/\\[(error|fatal|critical)\\]|\\btraceback\\b|\\bexception\\b|\\berror\\b|\\bfailed\\b/i;
const WARN_RE=/\\bwarn(ing)?\\b|\\bretry(ing)?\\b|\\btimed? ?out\\b/i;
const lineLevel=l=>ERR_RE.test(l)?'error':WARN_RE.test(l)?'warn':'info';
function renderLog(){
  const q=(document.getElementById('logSearch').value||'').trim().toLowerCase();
  const lvl=document.getElementById('logLevel').value;
  const lines=rawLogText?rawLogText.replace(/\\n$/,'').split('\\n'):[];
  const shown=lines.filter(l=>(!q||l.toLowerCase().includes(q))&&(lvl==='all'||lineLevel(l)===lvl));
  const pre=document.getElementById('log');
  pre.textContent=shown.join('\\n');
  document.getElementById('logMeta').textContent=(q||lvl!=='all')
    ?shown.length+' of '+lines.length+' lines match':'Latest '+lines.length+' lines from the active session log';
  if(follow)pre.scrollTop=pre.scrollHeight;
}
async function refreshLog(){
  try{rawLogText=await (await api('/api/log?lines=300')).text();renderLog();}catch(_){}
}
function setFollow(on){
  follow=on;
  try{localStorage.setItem('rn_follow_logs',on?'1':'0');}catch(_){}
  if(on)refreshLog();
}
async function act(a){await api('/api/'+a,{method:'POST'});setTimeout(refresh,800);}
async function backoff(){await api('/api/backoff?minutes=20',{method:'POST'});setTimeout(refresh,400);}
async function logout(){await fetch('/api/logout',{method:'POST',credentials:'same-origin'});location.reload();}
async function loadSettings(){
  const [catR,setR]=await Promise.all([api('/api/catalog'),api('/api/settings')]);
  catalog=await catR.json();settings=await setR.json();dirty={};renderSettings();
}
function renderSettings(){
  const wrap=document.getElementById('settingsWrap');
  if(!catalog){wrap.textContent='Loading settings';return;}
  const q=(document.getElementById('filter').value||'').trim().toLowerCase();
  wrap.innerHTML='';
  for(const [sec,items] of Object.entries(catalog)){
    const vis=items.filter(it=>!q||it.key.toLowerCase().includes(q)||(it.title||'').toLowerCase().includes(q)
      ||(it.help||'').toLowerCase().includes(q)||sec.toLowerCase().includes(q));
    if(!vis.length)continue;
    const card=document.createElement('div');card.className='card';
    const h=document.createElement('div');h.className='sec-title';h.textContent=sec;card.appendChild(h);
    for(const it of vis){
      const row=document.createElement('div');row.className='setting';
      const left=document.createElement('div');left.className='setting-info';
      const lbl=document.createElement('label');lbl.textContent=it.title||it.label||it.key;
      const keyTag=document.createElement('span');keyTag.className='setting-key';keyTag.textContent=it.key;lbl.appendChild(keyTag);
      left.appendChild(lbl);
      const help=document.createElement('div');help.className='help';help.textContent=it.help||'';left.appendChild(help);
      row.appendChild(left);
      const cur=it.key in dirty?dirty[it.key]:settings[it.key];
      let ctl;
      if(it.kind==='bool'){
        ctl=document.createElement('input');ctl.type='checkbox';ctl.checked=Boolean(cur);
        ctl.onchange=()=>{dirty[it.key]=ctl.checked;};
      }else if(it.kind==='choice'&&Array.isArray(it.choices)&&it.choices.length){
        ctl=document.createElement('select');
        for(const c of it.choices){
          const o=document.createElement('option');o.value=JSON.stringify(c[0]);o.textContent=c[1];
          if(c[0]===cur)o.selected=true;ctl.appendChild(o);
        }
        ctl.onchange=()=>{dirty[it.key]=JSON.parse(ctl.value);};
      }else if(it.kind==='int'||it.kind==='float'){
        ctl=document.createElement('input');ctl.type='number';
        if(it.min!=null)ctl.min=it.min;if(it.max!=null)ctl.max=it.max;if(it.step!=null)ctl.step=it.step;
        ctl.value=cur??'';
        ctl.onchange=()=>{dirty[it.key]=it.kind==='int'?parseInt(ctl.value,10):parseFloat(ctl.value);};
      }else if(it.secret){
        ctl=document.createElement('input');ctl.type='password';
        const isSet=cur&&typeof cur==='object'&&cur.set;
        ctl.placeholder=isSet?'Configured (leave blank to keep)':'Not set';
        ctl.onchange=()=>{if(ctl.value!=='')dirty[it.key]=ctl.value;else delete dirty[it.key];};
      }else{
        ctl=document.createElement('input');ctl.type='text';ctl.value=cur??'';
        ctl.onchange=()=>{dirty[it.key]=ctl.value;};
      }
      row.appendChild(ctl);card.appendChild(row);
    }
    wrap.appendChild(card);
  }
}
async function saveSettings(){
  const msg=document.getElementById('saveMsg');msg.className='msg';msg.textContent='';
  if(!Object.keys(dirty).length){msg.textContent='No changes to save';return;}
  try{
    const r=await api('/api/settings',{method:'PATCH',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(dirty)});
    const d=await r.json();
    if(!r.ok){msg.className='msg err';msg.textContent=d.error||'Save failed';return;}
    settings=d;dirty={};renderSettings();msg.textContent='Saved';
  }catch(_){msg.className='msg err';msg.textContent='Request failed';}
}
document.getElementById('logFollow').checked=follow;
refresh();refreshHourly();refreshLog();
setInterval(refresh,5000);
setInterval(()=>{if(follow&&activeTab==='logs')refreshLog();},5000);
setInterval(()=>{if(activeTab==='control')refreshHourly();},30000);
</script></body></html>'''


def _extract_session_cookie(cookie_header):
    if not cookie_header:
        return ''
    jar = SimpleCookie()
    try:
        jar.load(cookie_header)
    except Exception:
        return ''
    morsel = jar.get(_SESSION_COOKIE)
    return morsel.value if morsel else ''


def _extract_bearer(auth_header):
    if not auth_header:
        return ''
    parts = auth_header.strip().split(None, 1)
    if len(parts) == 2 and parts[0].lower() == 'bearer':
        return parts[1].strip()
    return ''


def _session_valid(token):
    if not token:
        return False
    with _lock:
        sessions = list(_server['sessions'])
    return any(hmac.compare_digest(token, s) for s in sessions)


def _issue_session():
    tok = secrets.token_urlsafe(32)
    with _lock:
        sessions = _server['sessions']
        sessions[tok] = True
        while len(sessions) > _MAX_SESSIONS:
            sessions.popitem(last=False)
    return tok


def _revoke_session(token):
    if not token:
        return
    with _lock:
        _server['sessions'].pop(token, None)


def _login_rate_limited(client_ip):
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_S
    with _lock:
        recent = [ts for ts in _server['login_failures'].get(client_ip, ()) if ts > cutoff]
        _server['login_failures'][client_ip] = recent
        return len(recent) >= _LOGIN_MAX_FAILURES


def _record_login_failure(client_ip):
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_S
    with _lock:
        recent = [ts for ts in _server['login_failures'].get(client_ip, ()) if ts > cutoff]
        recent.append(now)
        _server['login_failures'][client_ip] = recent


def _clear_login_failures(client_ip):
    with _lock:
        _server['login_failures'].pop(client_ip, None)


_LOOPBACK_HOSTS = frozenset({'127.0.0.1', 'localhost', '::1'})


def _parse_host_header(raw_host):
    """Return lowercase hostname without port (handles IPv6 brackets), or ''."""
    raw = (raw_host or '').strip().lower()
    if not raw:
        return ''
    if raw.startswith('['):
        end = raw.find(']')
        return raw[1:end] if end != -1 else ''
    return raw.rsplit(':', 1)[0] if raw.count(':') == 1 else raw


def _host_allowed(raw_host, bind_host):
    host = _parse_host_header(raw_host)
    if not host:
        return False
    extra = {h.strip().lower() for h in os.environ.get('CRB_WEB_ALLOWED_HOSTS', '').split(',') if h.strip()}
    if host in _LOOPBACK_HOSTS or host in extra:
        return True
    if bind_host != '0.0.0.0':
        return False
    if host.endswith('.local'):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return False


def _cross_site_request(headers):
    sfs = (headers.get('Sec-Fetch-Site') or '').strip().lower()
    if sfs in ('cross-site', 'same-site'):
        return True
    origin = (headers.get('Origin') or '').strip()
    if origin:
        if origin.lower() == 'null':
            return True
        origin_host = (urlparse(origin).hostname or '').lower()
        req_host = _parse_host_header(headers.get('Host', ''))
        if not origin_host or not req_host or origin_host != req_host:
            return True
    return False


class _UnsupportedMediaType(ValueError):
    """Raised when a JSON endpoint receives a non-JSON Content-Type."""


def _reject_json_constant(token):
    raise ValueError(f'Unsupported JSON constant: {token}')


def _is_json_content_type(raw_ct):
    media = (raw_ct or '').split(';', 1)[0].strip().lower()
    return media == 'application/json'


class Handler(BaseHTTPRequestHandler):
    server_version = 'RaidNode'

    def log_message(self, *args):                    # keep the bot log clean
        pass

    def _password(self):
        with _lock:
            return _server['password']

    def _is_authenticated(self):
        password = self._password()
        if not password:
            return True
        bearer = _extract_bearer(self.headers.get('Authorization', ''))
        if bearer and hmac.compare_digest(bearer.encode('utf-8'), password.encode('utf-8')):
            return True
        cookie_tok = _extract_session_cookie(self.headers.get('Cookie', ''))
        return _session_valid(cookie_tok)

    def _send(self, code, body, ctype='text/plain; charset=utf-8', headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        if ctype.startswith('text/html'):
            self.send_header(
                'Content-Security-Policy',
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
            )
        for k, v in (headers or ()):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code, payload, headers=None):
        self._send(code, json.dumps(payload), 'application/json; charset=utf-8', headers=headers)

    def _read_json_body(self, optional=False, require_json_ct=False):
        raw_len = self.headers.get('Content-Length')
        if not raw_len:
            if optional:
                return {}
            raise ValueError('Empty request body')
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError('Invalid Content-Length') from exc
        if length < 0 or length > _MAX_BODY_BYTES:
            raise ValueError('Request body too large')
        if length == 0:
            if optional:
                return {}
            raise ValueError('Empty request body')
        if require_json_ct and not _is_json_content_type(self.headers.get('Content-Type', '')):
            raise _UnsupportedMediaType('Content-Type must be application/json')
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode('utf-8'), parse_constant=_reject_json_constant)
        except Exception as exc:
            raise ValueError('Invalid JSON payload') from exc
        if not isinstance(data, dict):
            raise ValueError('JSON body must be an object')
        return data

    def _parse_minutes(self, query, body_optional=True):
        if 'minutes' in query:
            raw_min = query['minutes'][0]
        else:
            data = self._read_json_body(optional=body_optional)
            raw_min = data.get('minutes', 20)
        if isinstance(raw_min, bool):
            raise ValueError('Invalid minutes')
        minutes = float(raw_min)
        if not math.isfinite(minutes) or minutes < 0:
            raise ValueError('Minutes must be a non-negative finite number')
        return minutes

    def _route(self, method):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        path = url.path
        password = self._password()
        with _lock:
            bind_host = _server['host']

        if not _host_allowed(self.headers.get('Host', ''), bind_host):
            return self._send_json(403, {'error': 'Host header not allowed'})

        if method in ('POST', 'PATCH', 'PUT', 'DELETE') and _cross_site_request(self.headers):
            return self._send_json(403, {'error': 'Cross-site request blocked'})

        # Never accept ?t=<password> query-string auth.
        if password and 't' in query:
            return self._send_json(403, {'error': 'Query-string authentication is disabled.'})

        if method == 'POST' and path == '/api/login':
            client_ip = self.client_address[0] if self.client_address else 'unknown'
            if _login_rate_limited(client_ip):
                return self._send_json(429, {'error': 'Too many login attempts; try again later'})
            try:
                data = self._read_json_body(optional=False, require_json_ct=True)
            except _UnsupportedMediaType as e:
                return self._send_json(415, {'error': str(e)})
            except ValueError as e:
                return self._send_json(400, {'error': str(e)})
            given = data.get('password', '')
            if not isinstance(given, str):
                return self._send_json(400, {'error': 'Password must be a string'})
            if password and not hmac.compare_digest(given.encode('utf-8'), password.encode('utf-8')):
                _record_login_failure(client_ip)
                return self._send_json(403, {'error': 'Invalid password'})
            _clear_login_failures(client_ip)
            tok = _issue_session()
            cookie = f'{_SESSION_COOKIE}={tok}; HttpOnly; SameSite=Strict; Path=/'
            return self._send_json(200, {'ok': True}, headers=[('Set-Cookie', cookie)])

        if method == 'POST' and path == '/api/logout':
            _revoke_session(_extract_session_cookie(self.headers.get('Cookie', '')))
            expired = f'{_SESSION_COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'
            return self._send_json(200, {'ok': True}, headers=[('Set-Cookie', expired)])

        if method == 'GET' and path == '/':
            if not self._is_authenticated():
                return self._send(200, LOGIN_PAGE, 'text/html; charset=utf-8')
            return self._send(200, PAGE, 'text/html; charset=utf-8')

        if not self._is_authenticated():
            return self._send_json(403, {'error': 'Authentication required'})

        if method == 'GET' and path == '/api/status':
            return self._send_json(200, {**service.status(), 'text': service.status_text()})

        if method == 'GET' and path == '/api/log':
            try:
                lines = max(1, min(500, int((query.get('lines') or ['80'])[0])))
            except ValueError:
                lines = 80
            return self._send(200, service.log_tail(lines))

        if method == 'GET' and path == '/api/hourly':
            try:
                hours = int((query.get('hours') or ['24'])[0])
            except ValueError:
                hours = 24
            return self._send_json(200, service.hourly_loot(max(1, min(168, hours))))

        if method == 'GET' and path == '/api/support.json':
            body = json.dumps(service.support_bundle(), indent=2, default=str)
            return self._send(200, body, 'application/json; charset=utf-8',
                              headers=[('Content-Disposition', 'attachment; filename="raidnode-support.json"')])

        if method == 'GET' and path == '/api/screenshot.png':
            png = service.screenshot_png()
            return self._send(200, png, 'image/png') if png else self._send(503, 'No screenshot')

        if method == 'GET' and path == '/api/catalog':
            return self._send_json(200, service.list_catalog())

        if method == 'GET' and path == '/api/settings':
            return self._send_json(200, service.get_settings(mask_secrets=True))

        if method == 'PATCH' and path == '/api/settings':
            try:
                data = self._read_json_body(optional=False, require_json_ct=True)
            except _UnsupportedMediaType as e:
                return self._send_json(415, {'error': str(e)})
            except ValueError as e:
                return self._send_json(400, {'error': str(e)})
            if set(data.keys()) == {'key', 'value'} and isinstance(data.get('key'), str):
                updates = {data['key']: data['value']}
            elif data:
                updates = data
            else:
                return self._send_json(400, {'error': 'No settings provided'})
            if service.status()['running']:
                return self._send_json(409, {'error': 'Cannot change settings while the bot is running.'})
            try:
                for k, v in updates.items():
                    service.validate_setting(k, v)
                for k, v in updates.items():
                    service.set_setting(k, v)
            except service.BotRunningError as e:
                return self._send_json(409, {'error': str(e)})
            except (KeyError, ValueError) as e:
                return self._send_json(400, {'error': str(e)})
            except RuntimeError as e:
                return self._send_json(503, {'error': str(e)})
            return self._send_json(200, service.get_settings(mask_secrets=True))

        if method == 'POST' and path in ('/api/start', '/api/stop', '/api/pause', '/api/resume'):
            return self._send(200 if service.do(path.rsplit('/', 1)[1]) else 409, 'ok')

        if method == 'POST' and path == '/api/backoff':
            try:
                minutes = self._parse_minutes(query, body_optional=True)
            except ValueError as e:
                return self._send_json(400, {'error': str(e)})
            return self._send(200, f'{service.back_off(minutes):g}')

        if method == 'POST' and path == '/api/webhook/pause':
            try:
                minutes = self._parse_minutes(query, body_optional=True)
            except ValueError as e:
                return self._send_json(400, {'error': str(e)})
            applied = service.pause_for_user(minutes)
            return self._send_json(200, {**service.status(), 'minutes': applied})

        if method == 'POST' and path == '/api/webhook/resume':
            service.resume_from_user()
            return self._send_json(200, service.status())

        return self._send(404, 'Not found')

    def do_GET(self):
        self._route('GET')

    def do_POST(self):
        self._route('POST')

    def do_PATCH(self):
        self._route('PATCH')


def stop():
    with _lock:
        srv = _server['obj']
        th = _server['thread']
        _server['obj'] = None
        _server['thread'] = None
        _server['password'] = ''
        _server['port'] = 0
        _server['sessions'].clear()
        _server['login_failures'].clear()
    if srv is not None:
        if th is not None and threading.current_thread() is th:
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
        else:
            srv.shutdown()
            srv.server_close()


def restart(cfg, force=False):
    """(Re)start the page to match the settings. Returns its address or None."""
    stop()
    if not (force or cfg.get('SMART_WEB_ENABLED')):
        return None
    env_port = os.environ.get('CRB_WEB_PORT')
    if env_port is not None and env_port != '':
        port = int(env_port)
    elif 'SMART_WEB_PORT' in cfg and cfg['SMART_WEB_PORT'] is not None:
        port = int(cfg['SMART_WEB_PORT'])
    else:
        port = 8765
    password = str(cfg.get('SMART_WEB_PASSWORD', '') or '').strip()
    lan = bool(cfg.get('SMART_WEB_LAN'))
    if lan and not password:
        print('[WEB] Not opened to the network: set a password first. Serving this computer only.')
        lan = False
    host = '0.0.0.0' if lan else '127.0.0.1'
    try:
        srv = ThreadingHTTPServer((host, port), Handler)
    except OSError as e:
        print(f'[WEB] Could not start the web page on port {port}: {e}')
        return None
    srv.daemon_threads = True
    actual_port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, name='crb-web', daemon=True)
    with _lock:
        _server['password'] = password
        _server['host'] = host
        _server['port'] = actual_port
        _server['sessions'].clear()
        _server['login_failures'].clear()
        _server['obj'] = srv
        _server['thread'] = th
    th.start()
    address = f'http://127.0.0.1:{actual_port}/'
    print(f'[WEB] Dashboard at {address}' + (' (also on your network)' if lan else ''))
    return address
