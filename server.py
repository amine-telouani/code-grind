"""CodeGrind local server.

    python server.py            # http://127.0.0.1:5173
    python server.py --port 8080 --no-browser

Serves the app, fetches problem statements from LeetCode's public API (cached in
./cache), and runs your code locally against test cases (Python and JavaScript).
Binds to 127.0.0.1 only. The run endpoint rejects cross-site requests, because
it executes code.
"""
import argparse, hashlib, hmac, html, json, math, os, re, shutil, subprocess, sys, tempfile, threading, time
import urllib.parse
import urllib.error, urllib.request, webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'runner'))
import compiled  # noqa: E402  (runner/compiled.py)

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, 'cache', 'problems')
RUNNER = os.path.join(ROOT, 'runner')
RUN_TIMEOUT = 10  # seconds for a whole run
MAX_CODE = 200_000
SLUG_RE = re.compile(r'^[a-z0-9-]{1,120}$')

QUESTION_QUERY = '''query q($titleSlug: String!) { question(titleSlug: $titleSlug) {
  questionId questionFrontendId title titleSlug isPaidOnly difficulty content
  exampleTestcaseList metaData codeSnippets { langSlug code } hints } }'''

_fetch_lock = threading.Lock()


# ---------------------------------------------------------------- problems
def fetch_question(slug):
    path = os.path.join(CACHE, slug + '.json')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return shape_question(json.load(f))
    body = json.dumps({'query': QUESTION_QUERY, 'variables': {'titleSlug': slug}}).encode()
    req = urllib.request.Request('https://leetcode.com/graphql', data=body, headers={
        'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0',
        'Referer': f'https://leetcode.com/problems/{slug}/'})
    with _fetch_lock, urllib.request.urlopen(req, timeout=20) as r:
        q = (json.load(r).get('data') or {}).get('question')
    if not q:
        raise LookupError('Problem not found on LeetCode')
    if q.get('content'):  # don't cache locked premium stubs
        os.makedirs(CACHE, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(q, f, ensure_ascii=False)
    return shape_question(q)


def shape_question(q):
    content = q.get('content') or ''
    meta = None
    try:
        meta = json.loads(q['metaData']) if q.get('metaData') else None
    except ValueError:
        pass
    if meta:  # drop language-specific extras like {"name": "numsSize", "lang": "c"}; they are not inputs
        strip = lambda ps: [x for x in (ps or []) if not x.get('lang')]
        if 'params' in meta:
            meta['params'] = strip(meta['params'])
        if isinstance(meta.get('constructor'), dict):
            meta['constructor']['params'] = strip(meta['constructor'].get('params'))
        for mm in meta.get('methods') or []:
            mm['params'] = strip(mm.get('params'))
    inputs = q.get('exampleTestcaseList') or []
    outputs = extract_outputs(content)
    examples = [{'input': inp, 'expected': outputs[i] if len(outputs) == len(inputs) else None}
                for i, inp in enumerate(inputs)]
    return {
        'id': q.get('questionFrontendId'), 'questionId': q.get('questionId'), 'title': q.get('title'),
        'slug': q.get('titleSlug'), 'paid': bool(q.get('isPaidOnly')), 'content': content,
        'hints': q.get('hints') or [], 'meta': meta, 'examples': examples,
        'snippets': {s['langSlug']: s['code'] for s in (q.get('codeSnippets') or [])},
        'anyOrder': bool(re.search(r'any order', content, re.I)),
        'runnable': bool(meta) and not meta.get('manual') and not meta.get('database') and ('name' in meta or 'classname' in meta),
    }


def extract_outputs(content):
    """Pull each example's expected output out of the statement HTML."""
    text = re.sub(r'<br\s*/?>', '\n', content)
    text = re.sub(r'</(p|pre|div|li)>', '\n', text)
    text = html.unescape(re.sub(r'<[^>]+>', '', text)).replace('\xa0', ' ')
    stop = (r'(?=\n\s*(?:Explanation|Example\s*\d|Input|Constraints|Note|Follow[- ]?up)\b'
            r'|Explanation\s*:|\n\s*\n|$)')
    outs = re.findall(r'(?:^|\n)[ \t]*Output[ \t]*:?[ \t]*\n?(.*?)\s*' + stop, text, re.S)
    return [' '.join(o.split()) for o in outs]


# ---------------------------------------------------------------- judging
def parse_value(s):
    if s is None:
        return None, False
    try:
        return json.loads(s), True
    except ValueError:
        return s, False


def close(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, int) and isinstance(b, int):
            return a == b
        return math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-5)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(close(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    return a == b


def canon(v, deep):
    if isinstance(v, list):
        items = [canon(x, deep) for x in v] if deep else v
        return sorted(items, key=lambda x: json.dumps(x, sort_keys=True))
    return v


def judge(got, expected_text, any_order):
    """Returns (verdict, note). verdict: 'pass' | 'fail' | None (no expected answer)."""
    if expected_text is None:
        return None, ''
    exp, ok = parse_value(expected_text)
    if not ok:  # expected isn't JSON (e.g. a sentence); compare as text
        g = got if isinstance(got, str) else json.dumps(got, separators=(',', ':'))
        return ('pass' if g.strip() == exp.strip() else 'fail'), ''
    if close(got, exp):
        return 'pass', ''
    if any_order and isinstance(got, list) and isinstance(exp, list):
        if close(canon(got, False), canon(exp, False)) or close(canon(got, True), canon(exp, True)):
            return 'pass', 'accepted in a different order'
    return 'fail', ''


def find_node():
    return shutil.which('node')


def run_code(job):
    lang, code, slug = job.get('lang'), job.get('code') or '', job.get('slug') or ''
    if not SLUG_RE.match(slug):
        return {'status': 'error', 'error': 'Bad problem slug'}
    if len(code) > MAX_CODE:
        return {'status': 'error', 'error': 'Code is too large'}
    q = fetch_question(slug)
    meta = q.get('meta')
    if not meta or meta.get('database') or ('name' not in meta and 'classname' not in meta):
        return {'status': 'error', 'error': 'SQL, shell and concurrency problems cannot be run locally.'}
    if meta.get('manual'):
        return {'status': 'error', 'error': 'This problem uses a custom judge (graph nodes, random pointers, '
                                            'interactive APIs and similar), so it cannot be checked locally.'}
    tests = [t for t in (job.get('tests') or []) if isinstance(t, dict)][:20]
    if not tests:
        return {'status': 'error', 'error': 'Add at least one test case.'}

    inputs = [str(t.get('input', '')) for t in tests]
    t0 = time.perf_counter()
    if lang in compiled.LANGS:
        snippet = (q.get('snippets') or {}).get(compiled.SNIPPET_KEY[lang], '')
        with tempfile.TemporaryDirectory(prefix='codegrind-') as tmp:
            res = compiled.run(lang, code, meta, snippet, inputs, tmp)
        if res.get('tle'):
            return {'status': 'tle', 'error': f'Time Limit Exceeded: the program ran longer than {compiled.RUN_TIMEOUT}s. Look for an infinite loop or a slow algorithm.'}
    elif lang in ('python', 'javascript'):
        if lang == 'python':
            cmd = [sys.executable, '-I', os.path.join(RUNNER, 'harness.py')]
        else:
            node = find_node()
            if not node:
                return {'status': 'error', 'error': 'Node.js is not installed, so JavaScript cannot run. Install it from nodejs.org.'}
            cmd = [node, os.path.join(RUNNER, 'harness.js')]
        with tempfile.TemporaryDirectory(prefix='codegrind-') as tmp:
            job_path = os.path.join(tmp, 'job.json')
            with open(job_path, 'w', encoding='utf-8') as f:
                json.dump({'code': code, 'meta': meta, 'inputs': inputs}, f)
            try:
                p = compiled.run_proc(cmd + [job_path], RUN_TIMEOUT, tmp, limits=True)
            except subprocess.TimeoutExpired:
                return {'status': 'tle', 'error': f'Time Limit Exceeded: the run took longer than {RUN_TIMEOUT}s. Look for an infinite loop or a slow algorithm.'}
        marker = '@@CODEGRIND_RESULT@@'
        if marker not in p.stdout:
            err = (p.stderr or p.stdout or 'The process exited without a result.').strip()
            return {'status': 'error', 'error': err[-4000:]}
        res = json.loads(p.stdout.split(marker, 1)[1])
    else:
        return {'status': 'error', 'error': f'Running {lang} locally is not supported.'}
    wall = round((time.perf_counter() - t0) * 1000)
    if res.get('compileError'):
        return {'status': 'compile', 'error': res['compileError']}

    out, all_pass, any_judged = [], True, False
    for t, r in zip(tests, res['results']):
        verdict, note = (None, '')
        if 'error' not in r:
            verdict, note = judge(r.get('output'), t.get('expected'), q.get('anyOrder'))
        else:
            verdict = 'error'
        if verdict is not None:
            any_judged = True
        if verdict != 'pass' and verdict is not None:
            all_pass = False
        out.append({**r, 'expected': t.get('expected'), 'verdict': verdict, 'note': note})
    status = 'accepted' if all_pass and any_judged else ('wrong' if any_judged else 'ran')
    if any(r.get('error') for r in out):
        status = 'runtime'
    return {'status': status, 'results': out, 'wallMs': wall}


# ---------------------------------------------------------------- http
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        if args and '/api/' in str(args[0]):
            sys.stderr.write('%s\n' % (fmt % args))

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    # ---------------------------------------------------------- access control
    # Local mode (no password): only 127.0.0.1/localhost Host headers, as before.
    # Remote mode (CODEGRIND_PASSWORD set): any Host, but every request needs a
    # session cookie from /login, and POSTs must come from the same origin.
    def _same_origin(self):
        origin = self.headers.get('Origin')
        if not origin:
            return True
        return urllib.parse.urlsplit(origin).netloc == self.headers.get('Host')

    def _allowed(self):
        if PASSWORD:
            return self._authed() and self._same_origin()
        port = self.server.server_address[1]
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        origins = {f'http://{h}' for h in hosts}
        cs = codespace_host(port)
        if cs:  # GitHub Codespaces forwards a private port as https://<codespace>-<port>.<domain>
            hosts.add(cs)
            origins.add(f'https://{cs}')
        if self.headers.get('Host') not in hosts:  # blocks DNS rebinding
            return False
        origin = self.headers.get('Origin')
        if origin and origin not in origins:  # blocks cross-site calls
            return False
        return True

    def _cookie(self, name):
        for part in (self.headers.get('Cookie') or '').split(';'):
            k, _, v = part.strip().partition('=')
            if k == name:
                return v
        return None

    def _authed(self):
        return not PASSWORD or check_session(self._cookie(SESSION_COOKIE))

    def _secure(self):
        return self.headers.get('X-Forwarded-Proto', '').lower() == 'https'

    def _redirect(self, where, cookie=None):
        self.send_response(303)
        self.send_header('Location', where)
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def _html(self, code, body):
        data = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _login_page(self, error=''):
        msg = f'<p class="err">{html.escape(error)}</p>' if error else ''
        return self._html(401 if error else 200, LOGIN_HTML.replace('{{ERROR}}', msg))

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if PASSWORD and path == '/login':
            return self._login_page()
        if PASSWORD and path == '/logout':
            return self._redirect('/login', f'{SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax')
        if PASSWORD and not self._authed():
            if path.startswith('/api/'):
                return self._json(401, {'error': 'Please sign in again.', 'login': True})
            return self._redirect('/login')
        if path.startswith('/api/'):
            if not self._allowed():
                return self._json(403, {'error': 'forbidden'})
            m = re.match(r'^/api/problem/([a-z0-9-]+)$', path)
            if m and SLUG_RE.match(m.group(1)):
                try:
                    return self._json(200, fetch_question(m.group(1)))
                except LookupError as e:
                    return self._json(404, {'error': str(e)})
                except (urllib.error.URLError, TimeoutError) as e:
                    return self._json(502, {'error': f'Could not reach LeetCode: {e}'})
            if path == '/api/health':
                return self._json(200, {'ok': True, 'auth': bool(PASSWORD),
                                        'langs': {'python': True, 'javascript': bool(find_node()), **compiled.tool_status()}})
            return self._json(404, {'error': 'not found'})
        if path.startswith(('/cache/', '/runner/', '/tools/', '/.')) or path.endswith(('.py', '.toml', '.yaml', 'Dockerfile')):
            return self.send_error(404)
        return super().do_GET()

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        if PASSWORD and path == '/login':
            return self._do_login()
        if not self._allowed() or self.headers.get('X-CodeGrind') != '1' \
                or not (self.headers.get('Content-Type') or '').startswith('application/json'):
            if PASSWORD and not self._authed():
                return self._json(401, {'status': 'error', 'error': 'Please sign in again.', 'login': True})
            return self._json(403, {'error': 'forbidden'})
        if path != '/api/run':
            return self._json(404, {'error': 'not found'})
        try:
            n = int(self.headers.get('Content-Length') or 0)
            job = json.loads(self.rfile.read(min(n, MAX_CODE * 2)))
            return self._json(200, run_code(job))
        except (urllib.error.URLError, TimeoutError) as e:
            return self._json(502, {'status': 'error', 'error': f'Could not reach LeetCode: {e}'})
        except Exception as e:  # surface anything unexpected to the UI
            return self._json(500, {'status': 'error', 'error': f'{type(e).__name__}: {e}'})

    def _do_login(self):
        if not self._same_origin():
            return self._html(403, 'forbidden')
        n = min(int(self.headers.get('Content-Length') or 0), 4096)
        form = urllib.parse.parse_qs(self.rfile.read(n).decode('utf-8', 'replace'))
        given = (form.get('password') or [''])[0]
        if not login_throttle.allow():
            return self._login_page('Too many attempts. Wait a minute and try again.')
        if not hmac.compare_digest(given.encode(), PASSWORD.encode()):
            login_throttle.fail()
            time.sleep(1)
            return self._login_page('Wrong password.')
        secure = '; Secure' if self._secure() else ''
        cookie = f'{SESSION_COOKIE}={make_session()}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Lax{secure}'
        return self._redirect('/', cookie)


_CS_KEYS = ('CODESPACE_NAME', 'GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN')
_cs_cache = None


def _codespace_vars():
    """Codespace name and forwarding domain. They are not always in the process environment
    (e.g. when started over SSH), so fall back to the file Codespaces writes them to,
    reading only these two keys."""
    global _cs_cache
    if _cs_cache is None:
        vals = {k: os.environ.get(k, '') for k in _CS_KEYS}
        if not all(vals.values()):
            try:
                with open('/workspaces/.codespaces/shared/.env', encoding='utf-8') as f:
                    for line in f:
                        k, _, v = line.strip().partition('=')
                        if k in _CS_KEYS and not vals[k]:
                            vals[k] = v.strip().strip('"\'')
            except OSError:
                pass
        _cs_cache = vals
    return _cs_cache


def codespace_host(port):
    """The address GitHub Codespaces gives this port, when running inside a codespace."""
    v = _codespace_vars()
    name, domain = v['CODESPACE_NAME'], v['GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN']
    return f'{name}-{port}.{domain}' if name and domain else None


# ---------------------------------------------------------------- sessions
SESSION_COOKIE = 'cg_session'
SESSION_DAYS = 30
PASSWORD = os.environ.get('CODEGRIND_PASSWORD', '')


def _session_key():
    # Derived from the password: sessions survive restarts and die when the password changes.
    return hashlib.sha256(b'codegrind-session-v1:' + PASSWORD.encode()).digest()


def make_session():
    issued = str(int(time.time()))
    sig = hmac.new(_session_key(), issued.encode(), hashlib.sha256).hexdigest()
    return f'{issued}.{sig}'


def check_session(token):
    if not token or '.' not in token:
        return False
    issued, sig = token.split('.', 1)
    if not issued.isdigit() or time.time() - int(issued) > SESSION_DAYS * 86400:
        return False
    good = hmac.new(_session_key(), issued.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, good)


class LoginThrottle:
    """At most 10 wrong passwords per 10 minutes, across all clients."""
    def __init__(self, limit=10, window=600):
        self.limit, self.window, self.fails, self.lock = limit, window, [], threading.Lock()

    def allow(self):
        with self.lock:
            now = time.time()
            self.fails = [t for t in self.fails if now - t < self.window]
            return len(self.fails) < self.limit

    def fail(self):
        with self.lock:
            self.fails.append(time.time())


login_throttle = LoginThrottle()

LOGIN_HTML = '''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in - CodeGrind</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #1a1a1a; color: #eff1f6;
         font: 14px/1.5 -apple-system, "Segoe UI", Roboto, sans-serif; }
  form { background: #262626; padding: 32px; border-radius: 10px; width: 300px; display: grid; gap: 14px; }
  h1 { margin: 0 0 4px; font-size: 20px; } h1 span { color: #ffa116; font-family: ui-monospace, Consolas, monospace; }
  input { background: #303030; color: #eff1f6; border: 1px solid transparent; border-radius: 8px; padding: 10px 12px; font: inherit; }
  input:focus { outline: none; border-color: #555; }
  button { background: #ffa116; color: #1a1a1a; border: 0; border-radius: 8px; padding: 10px; font: inherit; font-weight: 600; cursor: pointer; }
  .err { color: #ff8a9e; margin: 0; }
</style></head>
<body><form method="post" action="/login">
  <h1><span>{ }</span> CodeGrind</h1>
  {{ERROR}}
  <input type="password" name="password" placeholder="Password" autofocus required autocomplete="current-password">
  <button type="submit">Sign in</button>
</form></body></html>'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default=os.environ.get('HOST', '127.0.0.1'),
                    help='interface to listen on; use 0.0.0.0 inside a container (requires CODEGRIND_PASSWORD)')
    ap.add_argument('--port', type=int, default=int(os.environ.get('PORT', 5173)))
    ap.add_argument('--no-browser', action='store_true')
    args = ap.parse_args()
    if args.host not in ('127.0.0.1', 'localhost', '::1') and not PASSWORD:
        sys.exit('Refusing to listen on a public interface without a password: this server runs code.\n'
                 'Set the CODEGRIND_PASSWORD environment variable (use a long random value).')
    if PASSWORD and len(PASSWORD) < 12:
        sys.exit('CODEGRIND_PASSWORD is too short; use at least 12 characters.')
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f'http://{"127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host}:{args.port}/'
    print(f'CodeGrind running at {url}  ({"password protected" if PASSWORD else "local only"}; Ctrl+C to stop)', flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
