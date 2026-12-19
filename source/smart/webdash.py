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

LOGIN_PAGE = '''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RaidNode — Sign in</title><style>
*{box-sizing:border-box}
body{font:15px/1.5 system-ui,sans-serif;background:#0d1024;color:#e8eaf6;margin:0;min-height:100vh;
display:flex;align-items:center;justify-content:center;padding:20px}
.card{background:#151a36;border:1px solid #262c55;border-radius:14px;padding:24px;width:100%;max-width:380px}
h1{font-size:20px;margin:0 0 6px}p{margin:0 0 16px;color:#9ea8da;font-size:13px}
input{width:100%;padding:10px 12px;border-radius:10px;border:1px solid #2c3364;background:#0d1024;
color:#fff;font:inherit;margin-bottom:12px}
button{width:100%;padding:10px 16px;border-radius:10px;border:0;background:#ff3b5c;color:#fff;
font:inherit;font-weight:600;cursor:pointer}
.err{color:#ff7b8f;font-size:13px;min-height:20px;margin-top:10px}
</style></head><body><form class="card" id="f"><h1>RaidNode</h1>
<p>Enter the dashboard password to continue.</p>
<input id="pw" type="password" autocomplete="current-password" placeholder="Password" required autofocus>
<button type="submit">Sign in</button><div class="err" id="err"></div></form>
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

PAGE = '''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RaidNode</title><style>
*{box-sizing:border-box}
body{font:15px/1.5 system-ui,sans-serif;background:#0d1024;color:#e8eaf6;margin:0 auto;padding:18px;max-width:1000px}
header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}
h1{font-size:22px;margin:0}h2{font-size:16px;margin:16px 0 8px}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.tabs{display:flex;gap:8px;border-bottom:1px solid #262c55;padding-bottom:10px;margin-bottom:16px}
.tab{padding:8px 14px;border-radius:10px;border:1px solid #2c3364;background:#151a36;color:#c5cae9;
cursor:pointer;font:inherit}
.tab.active{background:#ff3b5c;border-color:#ff3b5c;color:#fff;font-weight:600}
.panel{display:none}.panel.active{display:block}
button{font:inherit;padding:9px 15px;border-radius:10px;border:1px solid #2c3364;background:#1b2142;color:#fff;cursor:pointer}
button.p{background:#ff3b5c;border-color:#ff3b5c;font-weight:600}
button.s{background:#151a36;font-size:13px;padding:7px 12px}
button:disabled{opacity:.5;cursor:not-allowed}
.card{background:#151a36;border:1px solid #262c55;border-radius:12px;padding:14px;margin-bottom:12px}
#status{white-space:pre-line}
img{width:100%;border-radius:12px;border:1px solid #262c55;display:block;background:#090b1a;min-height:120px}
pre{background:#151a36;border:1px solid #262c55;padding:14px;border-radius:12px;white-space:pre-wrap;
font-size:12px;max-height:520px;overflow:auto;margin:0}
.sec-title{font-size:14px;font-weight:700;color:#9fa8da;margin:0 0 10px;text-transform:uppercase;letter-spacing:.04em}
.setting{display:grid;grid-template-columns:1fr auto;gap:8px 16px;align-items:center;padding:8px 0;
border-top:1px solid #22284e}
.setting:first-of-type{border-top:0;padding-top:0}
.setting label{font-weight:600;display:block}.help{font-size:12px;color:#9ea8da;margin-top:2px}
input[type=text],input[type=number],input[type=password],select{padding:7px 10px;border-radius:8px;
border:1px solid #2c3364;background:#0d1024;color:#fff;font:inherit;min-width:170px}
input[type=checkbox]{width:18px;height:18px;accent-color:#ff3b5c}
.banner{background:#342138;border:1px solid #7d3659;color:#ffd5df;padding:10px 12px;border-radius:10px;
margin-bottom:12px;display:none}
.msg{font-size:13px;color:#80e27e;margin-left:8px}.msg.err{color:#ff7b8f}
@media(max-width:640px){.setting{grid-template-columns:1fr}input[type=text],input[type=number],input[type=password],select{width:100%}}
</style></head><body>
<header><h1>RaidNode</h1>
<div class="row"><button class="s" id="logoutBtn" onclick="logout()">Sign out</button></div></header>
<nav class="tabs">
  <button class="tab active" data-tab="control" onclick="showTab('control')">Control</button>
  <button class="tab" data-tab="settings" onclick="showTab('settings')">Settings</button>
  <button class="tab" data-tab="logs" onclick="showTab('logs')">Logs</button>
</nav>
<section id="tab-control" class="panel active">
  <div class="row" style="margin-bottom:12px">
    <button class="p" onclick="act('start')">Start</button>
    <button onclick="act('pause')">Pause</button>
    <button onclick="act('resume')">Resume</button>
    <button onclick="act('stop')">Stop</button>
    <button onclick="backoff()">Back off 20 min</button>
  </div>
  <div id="status" class="card">Loading...</div>
  <img id="shot" alt="Emulator screen">
</section>
<section id="tab-settings" class="panel">
  <div id="lockBanner" class="banner">Bot is running — stop the bot before editing settings.</div>
  <div class="row" style="margin-bottom:12px">
    <input type="text" id="filter" placeholder="Filter settings..." oninput="renderSettings()">
    <button class="p" id="saveBtn" onclick="saveSettings()">Save changes</button>
    <span id="saveMsg" class="msg"></span>
  </div>
  <div id="settingsWrap">Loading settings...</div>
</section>
<section id="tab-logs" class="panel">
  <div class="row" style="margin-bottom:10px">
    <button class="s" onclick="refreshLog()">Refresh</button>
  </div>
  <pre id="log"></pre>
</section>
<script>
let catalog=null,settings={},dirty={},running=false;
function showTab(name){
  document.querySelectorAll('.tab').forEach(b=>b.classList.toggle('active',b.dataset.tab===name));
  document.querySelectorAll('.panel').forEach(p=>p.classList.toggle('active',p.id==='tab-'+name));
  if(name==='settings'&&!catalog)loadSettings();
  if(name==='logs')refreshLog();
}
async function api(p,opts){
  const r=await fetch(p,Object.assign({credentials:'same-origin'},opts||{}));
  if(r.status===403){location.reload();throw new Error('Auth required');}
  return r;
}
async function refresh(){
  try{
    const s=await (await api('/api/status')).json();
    running=Boolean(s.running);
    document.getElementById('status').textContent=s.text;
    document.getElementById('lockBanner').style.display=running?'block':'none';
    const saveBtn=document.getElementById('saveBtn');if(saveBtn)saveBtn.disabled=running;
    document.getElementById('shot').src='/api/screenshot.png?_='+Date.now();
  }catch(_){}
}
async function refreshLog(){
  try{document.getElementById('log').textContent=await (await api('/api/log')).text();}catch(_){}
}
async function act(a){await api('/api/'+a,{method:'POST'});setTimeout(refresh,1000);}
async function backoff(){await api('/api/backoff?minutes=20',{method:'POST'});setTimeout(refresh,500);}
async function logout(){await fetch('/api/logout',{method:'POST',credentials:'same-origin'});location.reload();}
async function loadSettings(){
  const [catR,setR]=await Promise.all([api('/api/catalog'),api('/api/settings')]);
  catalog=await catR.json();settings=await setR.json();dirty={};renderSettings();
}
function renderSettings(){
  const wrap=document.getElementById('settingsWrap');
  if(!catalog){wrap.textContent='Loading...';return;}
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
      const left=document.createElement('div');
      const lbl=document.createElement('label');lbl.textContent=it.title||it.label||it.key;left.appendChild(lbl);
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
        ctl.placeholder=isSet?'(configured — leave blank to keep)':'(not set)';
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
  if(!Object.keys(dirty).length){msg.textContent='No changes to save.';return;}
  try{
    const r=await api('/api/settings',{method:'PATCH',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(dirty)});
    const d=await r.json();
    if(!r.ok){msg.className='msg err';msg.textContent=d.error||'Save failed';return;}
    settings=d;dirty={};renderSettings();msg.textContent='Saved.';
  }catch(_){msg.className='msg err';msg.textContent='Request failed';}
}
refresh();refreshLog();setInterval(refresh,5000);setInterval(refreshLog,5000);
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
