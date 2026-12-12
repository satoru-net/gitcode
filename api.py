#!/usr/bin/env python3
"""GitCodes の API (https://git.satoru.net/api/) — ssh もサーバーのアドレスも使わずに、プロジェクトを公開するための受け口。

nginx が /api/ を 127.0.0.1 のこのプログラムへ渡す (systemd: gitcodes-api.service)。
承認の流れ: だれでも「申請」(POST /api/requests) はできるが、持ち主がサーバーで `gitcodes approve <id>` するまで
トークンは使えない。承認されたトークンは、申請したプロジェクトにだけ使える。使い方の文面は HELP (GET /api/)。
"""
import hashlib, hmac, json, os, re, secrets, shutil, subprocess, sys, tarfile, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

HOME = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HOME)
import gitcodes as G

PORT = 8791
STATE = os.path.join(HOME, 'state')
TOKENS = os.path.join(STATE, 'tokens.json')        # {id: {hash, project, status, note, created, …}}
UPLOADS = os.path.join(G.STORE, '.uploads')        # 分けて送られたファイルの置き場
MAX_PART = 95 * 1024 * 1024                        # 1 回のリクエストで受ける大きさ (Cloudflare の上限 100MB より小さく)
MAX_TOTAL = 4 * 1024 * 1024 * 1024
MAX_PENDING = 30                                   # 承認待ちの申請の上限 (いたずら対策)
MAX_PENDING_IP = 3                                 # 同じ接続元からの承認待ちの上限
PROTECTED = ('source', 'releases', 'issues')       # サイト本体の入れ替えで触らないフォルダ (gitcodes が作る)
FILE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]*$')
LOCK = threading.Lock()
API = G.SITE_URL + 'api'
# 申請を受け付けるか。既定は受け付けない ("closed")。site.toml に requests = "open" と書いたサイトだけ、だれでも申請できる (公開は承認制のまま)
OPEN = G.SITE.get('requests', 'closed') == 'open'

HELP = f'''GitCodes API — {API}/
プロジェクトを git.satoru.net に公開するための API。ssh やサーバーのアドレスは使わない (書かない・聞かない)。
{'だれでも申請できる (公開は承認制)。' if OPEN else 'いまは、新しい申請を受け付けていない (管理者が出したトークンだけが使える)。'}ページ (ソース・コミット・リリース・一覧) はサーバーが同じ形で作るので、プロジェクト側は送るだけ。

■ 1. 最初の 1 回: 申請して、管理者(satorunet)の承認を待つ
  curl -fsS -X POST {API}/requests -H 'Content-Type: application/json' \\
       -d '{{"project":"my_app","note":"だれが・何のために (持ち主が見て判断する)"}}'
  → {{"id":"…","token":"…","status":"pending"}}
  ・project が URL になる ({G.SITE_URL}my_app/)。英数字と . _ - だけ。すでにあるプロジェクトの名前なら、そこへ送る権利の申請になる。
  ・token はこのとき 1 回しか出ない。手元の ~/.config/gitcodes/<project>.token (chmod 600) に保存する。
    リポジトリ・スクリプト・会話のログに書かない。
  ・申請は GitCodes の管理者 (satorunet, X: @satorunet) が見て、承認する。承認されるまで、token は使えない。急ぐときは申請の id を伝える。
  ・承認されたか: curl -fsS {API}/requests/<id> -H "Authorization: Bearer $TOKEN"

■ 2. ソースを送る (git push の代わり)
  curl -fsS {API}/client -o gitcodes-push && chmod +x gitcodes-push     # 送るための小さなスクリプト (bash・git・curl)
  GITCODES_TOKEN=$(cat ~/.config/gitcodes/my_app.token) ./gitcodes-push my_app [ブランチ]
  ・リポジトリのフォルダで実行する。前回からの差分だけを git bundle にして送り、サーバーがページを作り直す。
  ・タグも送られる。履歴を書き換えたときは FORCE=1 を付ける。

■ 3. リリースのファイル (DMG など。git には入れない)
  curl -fsS -T MyApp-1.2.3.dmg "{API}/projects/my_app/releases/v1.2.3/MyApp-1.2.3.dmg?latest=MyApp.dmg" -H "Authorization: Bearer $TOKEN"
  ・releases/download/v1.2.3/ に置かれ、リリースのページに載る。latest= を付けると releases/latest/download/<名前> にも置く。
  ・95MB より大きいファイルは gitcodes-push と同じ分割で送る: ./gitcodes-push --release my_app v1.2.3 MyApp.dmg [latest の名前]

■ 4. サイト本体 (紹介ページ・docs・img/icon.png・appcast.xml など。無くてもよい)
  tar -czf - -C <サイトのフォルダ> . | curl -fsS -T - {API}/projects/my_app/site -H "Authorization: Bearer $TOKEN"
  ・送った中身でサイト本体を入れ替える (source/ releases/ issues/ はサーバーが作るので、送っても無視され、消えもしない)。
  ・共通のフッターはサーバーが index.html と en/index.html に入れる。

■ そのほか
  GET  {API}/search?q=<言葉>&format=json   公開中の全プロジェクトのコードを検索 (トークン不要。&project=<name> で 1 つに絞る)
  GET  {API}/projects/<name>          いまの状態 (JSON)                      (要トークン)
  GET  {API}/projects/<name>/head     サーバーにある最新コミット (文字)       (要トークン)
  POST {API}/projects/<name>/build    ページを作り直す                        (要トークン)
  設定 (表示名・説明・リリースノートの場所など) は、リポジトリの一番上の .gitcodes.toml に書く:
    title = "My App" / summary = "ひとこと" / description = "説明" / license = "MIT License" / group = "見出し"
    [releases] changelog = "docs/releases.md"   (Markdown。「## v1.2.3 (2026-12-01)」の見出しごとに、その版の変更点)
    private = ["secret", "*/original"]   (git には入れたまま公開しないフォルダ。public = ["demo/original"] でその中の一部だけ公開。履歴も出さなくなる)
  公開されるものに、サーバーのアドレスやトークンを書かないこと。
'''

CLIENT = r'''#!/usr/bin/env bash
# gitcodes-push — git.satoru.net (GitCodes) にソースやリリースのファイルを送る。
#   GITCODES_TOKEN=<トークン> ./gitcodes-push <project> [branch]                         … ソース (リポジトリのフォルダで)
#   GITCODES_TOKEN=<トークン> ./gitcodes-push --release <project> <tag> <file> [latest名]  … リリースのファイル
# トークンは ~/.config/gitcodes/<project>.token に置いてもよい。使い方の全体: curl __API__/
set -euo pipefail
API="${GITCODES_API:-__API__}"
PART=$((50 * 1024 * 1024))
mode=push
if [ "${1:-}" = "--release" ]; then mode=release; shift; fi
name="${1:?project の名前を指定してください}"
tok="${GITCODES_TOKEN:-$(cat "$HOME/.config/gitcodes/$name.token" 2>/dev/null || true)}"
[ -n "$tok" ] || { echo "トークンがありません (GITCODES_TOKEN か ~/.config/gitcodes/$name.token)" >&2; exit 1; }
auth=(-H "Authorization: Bearer $tok")
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

upload() {   # ファイルを分けて送り、upload の id を出す
    local file="$1" id; id="$(date +%s)$RANDOM"
    split -b "$PART" -a 4 -d "$file" "$tmp/part."
    for p in "$tmp"/part.*; do
        curl -fsS "${auth[@]}" -T "$p" "$API/projects/$name/upload/$id/${p##*.}" >/dev/null
        rm -f "$p"
    done
    echo "$id"
}

if [ "$mode" = release ]; then
    tag="${2:?tag}"; file="${3:?file}"; latest="${4:-}"
    id=$(upload "$file")
    curl -fsS "${auth[@]}" -X POST "$API/projects/$name/releases/$tag/$(basename "$file")?upload=$id${latest:+&latest=$latest}"
    exit
fi

branch="${2:-$(git symbolic-ref --short HEAD)}"
head=$(curl -fsS "${auth[@]}" "$API/projects/$name/head")
local_sha=$(git rev-parse "refs/heads/$branch")
args=("refs/heads/$branch" --tags)
if [ -n "$head" ] && [ -z "${FORCE:-}" ] && git cat-file -e "$head^{commit}" 2>/dev/null; then
    if [ "$head" = "$local_sha" ] && [ -z "$(git tag)" ]; then
        curl -fsS "${auth[@]}" -X POST "$API/projects/$name/build"; exit
    fi
    args+=("^$head")
fi
if ! git bundle create -q "$tmp/push.bundle" "${args[@]}" 2>/dev/null; then   # 新しいものが無い
    curl -fsS "${auth[@]}" -X POST "$API/projects/$name/build"; exit
fi
id=$(upload "$tmp/push.bundle")
curl -fsS "${auth[@]}" -X POST "$API/projects/$name/push?upload=$id&branch=$branch${FORCE:+&force=1}"
'''.replace('__API__', API)


def help_html():
    """HELP を、サイトの見た目のページにしたもの (ブラウザで /api/ を開いたとき)。文面は HELP の 1 か所"""
    out, pre, items = [], [], []

    def flush():
        if pre:
            out.append('<pre><code>' + G.esc('\n'.join(pre)) + '</code></pre>')
            pre.clear()
        if items:
            out.append('<ul>' + ''.join(f'<li>{x}</li>' for x in items) + '</ul>')
            items.clear()

    def text(x):
        return re.sub(r'(https://[^\s)]+)', r'<a href="\1">\1</a>', G.esc(x))
    lines = HELP.strip('\n').split('\n')
    intro = '<br>'.join(text(l) for l in lines[1:3])
    for l in lines[3:]:
        t = l.strip()
        if t.startswith('■'):
            flush()
            out.append(f'<h2>{text(t[1:].strip())}</h2>')
        elif t.startswith('・'):
            if pre:
                flush()
            items.append(text(t[1:].strip()))
        elif l.startswith('    ') and items and not pre:   # 箇条書きの続き
            items[-1] += ' ' + text(t)
        elif t:
            if items:
                flush()
            pre.append(l[2:] if l.startswith('  ') else l)
    flush()
    return f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>API · GitCodes</title><meta name="description" content="GitCodes (git.satoru.net) にプロジェクトを公開するための API">
<link rel="stylesheet" href="{G.css_href()}"><link rel="icon" href="{G.GC_ICON}"></head><body>
<div class="gc"><a href="/"><b>GitCodes</b></a></div>
<header class="top"><div class="wrap"><div class="repo"><a href="/">GitCodes</a><span class="sep">/</span><b>API</b></div>
<p class="desc">{intro}</p><nav class="tabs"><a href="/api/" class="on">使い方</a><a href="/api/?format=text">テキスト (AI・curl 向け)</a><a href="/api/client">gitcodes-push</a></nav></div></header>
<main><div class="wrap"><div class="box"><div class="boxhead"><b class="hl">{G.esc(API)}/</b></div><div class="readme">{"".join(out)}</div></div></div></main>
{G.site_footer(G.listed())}</body></html>'''


# ---- コードの検索 (公開している clone 用リポジトリ = 伏せ字のあとの中身を git grep する) ----
SEARCH_SLOTS = threading.BoundedSemaphore(3)
MAX_HITS = 200


def search(q, project=''):
    """[(Project, path, [(行, 文字列)…])…], 打ち切ったか"""
    out, cut = [], False
    for p in G.listed():
        if project and p.name != project:
            continue
        pub = os.path.join(p.root, 'source', p.cfg['repo'] + '.git')
        if not os.path.isdir(pub):
            continue
        g = ['git', '--git-dir', pub, '-c', 'core.quotepath=off']
        files = {}
        try:
            r = subprocess.run(g + ['grep', '-z', '-n', '-I', '-i', '-F', '--max-count=5', '-e', q, 'HEAD'], capture_output=True, env=G.ENV, timeout=6)
            for line in r.stdout.decode('utf-8', 'replace').split('\n'):
                f = line.split('\0', 2)
                if len(f) == 3 and f[0].startswith('HEAD:'):
                    files.setdefault(f[0][5:], []).append((f[1], f[2][:300]))
            r = subprocess.run(g + ['ls-tree', '-r', '-z', '--name-only', 'HEAD'], capture_output=True, env=G.ENV, timeout=6)
            for path in r.stdout.decode('utf-8', 'replace').split('\0'):
                if q.lower() in path.lower():
                    files.setdefault(path, [])
        except subprocess.TimeoutExpired:
            cut = True
        for path in sorted(files, key=lambda x: (q.lower() not in x.lower(), x.lower())):
            if len(out) >= MAX_HITS:
                cut = True
                break
            out.append((p, path, files[path]))
    return out, cut


def search_html(q, project, hits, cut, msg=''):
    def mark(text):
        return re.sub(re.escape(G.esc(q)), lambda m: f'<mark>{m.group(0)}</mark>', G.esc(text), flags=re.I)
    body = ''
    for p, path, lines in hits:
        rows = ''.join(f'<tr><td class="n"><a href="{p.blob_href(path)}#L{n}">{n}</a></td><td class="c">{mark(t)}</td></tr>' for n, t in lines)
        body += (f'<div class="box"><div class="boxhead"><span class="msg">{G.ICON_FILE}<a href="{p.src}">{G.esc(p.cfg["repo"])}</a> / '
                 f'<a href="{p.blob_href(path)}">{mark(path)}</a></span></div>' + (f'<div class="scroll"><table class="code">{rows}</table></div>' if rows else '') + '</div>')
    if msg:
        head = msg
    elif not hits:
        head = f'「{G.esc(q)}」は見つかりませんでした。'
    else:
        head = f'「{G.esc(q)}」 — {len(hits)} 個のファイル' + (' (多いので途中まで)' if cut else '')
    scope = ''
    if project:
        scope = f' · <a href="/api/search?q={G.q(q)}">すべてのプロジェクトで検索</a>'
    return f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{G.esc(q)} · 検索 · GitCodes</title><meta name="robots" content="noindex"><link rel="stylesheet" href="{G.css_href()}"><link rel="icon" href="{G.GC_ICON}"></head><body>
{G.topbar(q, project)}
<main><div class="wrap"><div class="bar"><span class="crumb"><b>コードの検索</b>{" · " + G.esc(project) if project else ""}</span></div>
<p class="note">{head}{scope}</p>{body}</div></main>
<footer class="gcfoot"><div class="wrap"><a href="/">GitCodes</a> ・ <a href="/api/">API</a></div></footer></body></html>'''


# ---- トークン ----
def load_tokens():
    try:
        with open(TOKENS, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_tokens(d):
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    tmp = TOKENS + '.new'
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, TOKENS)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_request(project, note, status='pending', src=''):
    token = secrets.token_urlsafe(32)
    rid = secrets.token_hex(4)
    with LOCK:
        d = load_tokens()
        if status == 'pending' and sum(1 for r in d.values() if r['status'] == 'pending') >= MAX_PENDING:
            return None, None
        d[rid] = {'hash': digest(token), 'project': project, 'status': status, 'note': note[:500], 'from': src,
                  'created': time.strftime('%Y-%m-%d %H:%M')}
        save_tokens(d)
    return rid, token


def find_token(token):
    h = digest(token)
    for rid, r in load_tokens().items():
        if hmac.compare_digest(r['hash'], h):
            return rid, r
    return None, None


class Fail(Exception):
    def __init__(self, code, msg):
        self.code, self.msg = code, msg


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, env=G.ENV, **kw)
    out = (r.stdout + r.stderr).decode('utf-8', 'replace')
    if r.returncode:
        raise Fail(400, G.redact(out.strip()) or 'failed')
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = 'GitCodes'
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        sys.stderr.write('%s %s\n' % (self.client_ip(), fmt % a))

    def client_ip(self):
        """送ってきた相手のアドレス。nginx が確かめたもの (X-Real-IP = $remote_addr。Cloudflare 経由のときだけ、Cloudflare の伝える
        アドレスに置き換わっている) だけを使う。CF-Connecting-IP などのヘッダーは、直接つないで偽れるので見ない"""
        return self.headers.get('X-Real-IP') or '-'

    def send(self, code, body, ctype='text/plain; charset=utf-8'):
        if isinstance(body, (dict, list)):
            body, ctype = json.dumps(body, ensure_ascii=False) + '\n', 'application/json; charset=utf-8'
        data = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def body_to(self, path, limit=MAX_PART):
        """リクエストの本文をファイルへ (大きさを確かめながら)"""
        n = int(self.headers.get('Content-Length') or -1)
        if n < 0:
            raise Fail(411, 'Content-Length が必要です')
        if n > limit:
            raise Fail(413, f'大きすぎます (1 回 {limit // 1048576}MB まで。gitcodes-push は分けて送ります)')
        with open(path, 'wb') as f:
            left = n
            while left:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    raise Fail(400, '途中で切れました')
                f.write(chunk)
                left -= len(chunk)
        return n

    def body_json(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 65536:
            raise Fail(413, '大きすぎます')
        try:
            d = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            raise Fail(400, 'JSON が読めません')
        if not isinstance(d, dict):
            raise Fail(400, 'JSON のオブジェクトを送ってください')
        return d

    def auth(self, project=None):
        h = self.headers.get('Authorization') or ''
        if not h.startswith('Bearer '):
            raise Fail(401, f'トークンが必要です (Authorization: Bearer …)。使い方: {API}/')
        rid, r = find_token(h[7:].strip())
        if not r:
            raise Fail(401, 'トークンが違います')
        if project is not None:
            if r['status'] != 'approved':
                raise Fail(403, f'この申請 ({rid}) はまだ承認されていません (status: {r["status"]})。管理者(satorunet)の承認を待ってください')
            if r['project'] != project:
                raise Fail(403, 'このトークンは、このプロジェクトには使えません')
        return rid, r

    def handle_one(self, method):
        u = urlparse(self.path)
        parts = [unquote(p) for p in u.path.split('/') if p]
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        if parts[:1] != ['api']:
            raise Fail(404, 'not found')
        parts = parts[1:]
        if not parts and method == 'GET':   # ブラウザにはページ、curl や AI には文字
            if 'text/html' in (self.headers.get('Accept') or '') and qs.get('format') != 'text':
                return self.send(200, help_html(), 'text/html; charset=utf-8')
            return self.send(200, HELP)
        if parts == ['search'] and method == 'GET':
            q, project = (qs.get('q') or '').strip(), qs.get('project') or ''
            if project and not G.NAME_RE.match(project):
                project = ''
            as_json = qs.get('format') == 'json'
            hits, cut, msg = [], False, ''
            if not 2 <= len(q) <= 100 or '\0' in q or '\n' in q:
                msg = '検索する言葉を 2〜100 文字で入れてください。'
            elif not SEARCH_SLOTS.acquire(timeout=5):
                raise Fail(503, '混んでいます。少し待ってからもう一度どうぞ')
            else:
                try:
                    hits, cut = search(q, project)
                finally:
                    SEARCH_SLOTS.release()
            if as_json:
                return self.send(200, {'q': q, 'truncated': cut, 'error': msg or None, 'results': [
                    {'project': p.name, 'path': path, 'url': G.SITE_URL.rstrip('/') + p.blob_href(path), 'lines': [{'line': int(n), 'text': t} for n, t in lines]}
                    for p, path, lines in hits]})
            return self.send(200, search_html(q, project, hits, cut, msg), 'text/html; charset=utf-8')
        if parts == ['client'] and method == 'GET':
            return self.send(200, CLIENT, 'text/x-shellscript; charset=utf-8')

        # 申請
        if parts == ['requests'] and method == 'POST':
            d = self.body_json()
            project = str(d.get('project') or '')
            if not G.NAME_RE.match(project) or len(project) > 40 or project in ('api', 'gitcodes.css'):
                raise Fail(400, 'project は英数字と . _ - (40 文字まで)')
            ip = self.client_ip()
            auto = ip in G.SITE.get('auto_approve', [])   # 持ち主のアドレスからの申請は、その場で承認
            if not auto and OPEN and sum(1 for r in load_tokens().values() if r.get('status') == 'pending' and r.get('from') == ip) >= MAX_PENDING_IP:
                raise Fail(429, '同じ接続元からの承認待ちの申請が多すぎます。承認か取り下げを待ってください')
            if not auto and not OPEN:   # 既定: 申請は断る (記録も残さない)。受け付けるのは site.toml で requests = "open" にしたサイトだけ
                raise Fail(403, 'このサイトは、いま申請を受け付けていません')
            rid, token = new_request(project, str(d.get('note') or ''), status='approved' if auto else 'pending', src=ip)
            if not rid:
                raise Fail(429, '承認待ちの申請が多すぎます。しばらくしてからもう一度どうぞ')
            if auto:
                G.cmd_init(project, quiet=True)
                return self.send(201, {'id': rid, 'token': token, 'status': 'approved', 'project': project,
                                       'next': '承認済み。このトークンですぐに送れます。token は安全な場所に保存 (もう出ません)'})
            return self.send(201, {'id': rid, 'token': token, 'status': 'pending', 'project': project,
                                   'next': f'管理者(satorunet)の承認を待つ (急ぐときは申請の id {rid} を X @satorunet へ)。token は安全な場所に保存 (もう出ません)'})
        if len(parts) == 2 and parts[0] == 'requests' and method == 'GET':
            rid, r = self.auth()
            if rid != parts[1]:
                raise Fail(403, 'この申請のトークンではありません')
            return self.send(200, {'id': rid, 'project': r['project'], 'status': r['status']})

        # プロジェクト
        if len(parts) >= 2 and parts[0] == 'projects':
            name = parts[1]
            if not G.NAME_RE.match(name):
                raise Fail(404, 'not found')
            self.auth(name)
            p = G.Project(name)
            rest = parts[2:]
            if not os.path.isdir(p.git.dir):
                G.cmd_init(name, quiet=True)
            if rest == [] and method == 'GET':
                has = p.load()
                return self.send(200, {'project': name, 'url': f'{G.SITE_URL}{name}/', 'source': f'{G.SITE_URL}{name}/source/',
                                       'branch': p.branch, 'head': p.git('rev-parse', p.branch).strip() if has else None,
                                       'releases': sorted(os.listdir(os.path.join(p.root, 'releases', 'download'))) if os.path.isdir(os.path.join(p.root, 'releases', 'download')) else []})
            if rest == ['head'] and method == 'GET':
                return self.send(200, (p.git('rev-parse', p.branch).strip() + '\n') if p.load() else '\n')
            if rest == ['build'] and method == 'POST':
                return self.send(200, self.build(name))
            if len(rest) == 3 and rest[0] == 'upload' and method == 'PUT':
                if not re.fullmatch(r'[0-9]{6,24}', rest[1]) or not re.fullmatch(r'[0-9]{4}', rest[2]):
                    raise Fail(400, 'upload の id か番号が違います')
                d = os.path.join(UPLOADS, name, rest[1])
                os.makedirs(d, exist_ok=True)
                if sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d)) > MAX_TOTAL:
                    raise Fail(413, '大きすぎます')
                n = self.body_to(os.path.join(d, rest[2]))
                return self.send(200, f'ok {n}\n')
            if rest == ['push'] and method == 'POST':
                return self.send(200, self.push(p, qs))
            if len(rest) == 3 and rest[0] == 'releases' and method in ('PUT', 'POST'):
                return self.send(200, self.release(p, rest[1], rest[2], qs))
            if rest == ['site'] and method == 'PUT':
                return self.send(200, self.site(p))
        raise Fail(404, f'そのような API はありません。使い方: {API}/')

    # ---- それぞれの処理 ----
    def build(self, name):
        return run([sys.executable, os.path.join(HOME, 'gitcodes.py'), 'build', name])

    def take_upload(self, p, uid, dst):
        """分けて送られたものを 1 つのファイルに"""
        if not re.fullmatch(r'[0-9]{6,24}', uid or ''):
            raise Fail(400, 'upload の id がありません')
        d = os.path.join(UPLOADS, p.name, uid)
        if not os.path.isdir(d) or not os.listdir(d):
            raise Fail(400, 'その upload はありません')
        with open(dst, 'wb') as out:
            for f in sorted(os.listdir(d)):
                with open(os.path.join(d, f), 'rb') as src:
                    shutil.copyfileobj(src, out)
        shutil.rmtree(d)

    def push(self, p, qs):
        branch = qs.get('branch') or 'main'
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,80}', branch) or '..' in branch:
            raise Fail(400, 'branch の名前が使えません')
        os.makedirs(UPLOADS, exist_ok=True)
        fd, bundle = tempfile.mkstemp(suffix='.bundle', dir=UPLOADS)
        os.close(fd)
        try:
            if qs.get('upload'):
                self.take_upload(p, qs['upload'], bundle)
            else:
                self.body_to(bundle)
            g = ['git', '--git-dir', p.git.dir]
            run(g + ['bundle', 'verify', '-q', bundle])
            ref = f'refs/heads/{branch}:refs/heads/{branch}'
            run(g + ['fetch', '-q', bundle, ('+' if qs.get('force') else '') + ref, 'refs/tags/*:refs/tags/*'])
        finally:
            os.remove(bundle)
        return self.build(p.name)

    def release(self, p, tag, fname, qs):
        if not FILE_RE.match(tag) or not FILE_RE.match(fname) or (qs.get('latest') and not FILE_RE.match(qs['latest'])):
            raise Fail(400, 'タグかファイルの名前に使えない文字があります')
        if fname.lower().endswith(('.html', '.htm', '.php', '.js', '.svg', '.xml')):
            raise Fail(400, 'この種類のファイルはリリースに置けません')
        d = os.path.join(p.root, 'releases', 'download', tag)
        os.makedirs(d, exist_ok=True)
        tmp = os.path.join(d, '.' + fname + '.part')
        if qs.get('upload'):
            self.take_upload(p, qs['upload'], tmp)
        else:
            self.body_to(tmp)
        os.replace(tmp, os.path.join(d, fname))
        if qs.get('latest'):
            ld = os.path.join(p.root, 'releases', 'latest', 'download')
            os.makedirs(ld, exist_ok=True)
            shutil.copyfile(os.path.join(d, fname), os.path.join(ld, '.' + qs['latest'] + '.part'))
            os.replace(os.path.join(ld, '.' + qs['latest'] + '.part'), os.path.join(ld, qs['latest']))
        G.relabel(os.path.join(p.root, 'releases'))
        out = f'{G.SITE_URL}{p.name}/releases/download/{tag}/{fname}\n'
        return out + (self.build(p.name) if p.load() else '')

    def site(self, p):
        """サイト本体を、送られた tar.gz の中身で入れ替える (gitcodes が作るフォルダは触らない)"""
        os.makedirs(p.root, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix='.site.', dir=p.root)
        try:
            arc = os.path.join(tmp, 'site.tar.gz')
            self.body_to(arc)
            new = os.path.join(tmp, 'new')
            os.makedirs(new)
            try:
                with tarfile.open(arc, 'r:*') as t:
                    members = [m for m in t.getmembers() if (m.isfile() or m.isdir())
                               and m.name.lstrip('./').split('/')[0] not in PROTECTED + ('',) and not os.path.basename(m.name).startswith('.')]
                    t.extractall(new, members=members, filter='data')
            except (tarfile.TarError, OSError) as e:
                raise Fail(400, f'tar が読めません: {e}')
            names = os.listdir(new)
            if not names:
                raise Fail(400, '中身がありません')
            for n in os.listdir(p.root):   # 前のサイト本体を消す (gitcodes のフォルダと . で始まるものは残す)
                if n in PROTECTED or n.startswith('.'):
                    continue
                x = os.path.join(p.root, n)
                shutil.rmtree(x) if os.path.isdir(x) and not os.path.islink(x) else os.remove(x)
            for n in names:
                os.rename(os.path.join(new, n), os.path.join(p.root, n))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        subprocess.run(['chmod', '-R', 'u=rwX,go=rX', p.root], capture_output=True)
        G.relabel(p.root)
        out = f'{G.SITE_URL}{p.name}/ ({len(names)} 個)\n'
        if p.load():
            return out + self.build(p.name)
        run([sys.executable, os.path.join(HOME, 'gitcodes.py'), 'portal'])
        return out

    def dispatch(self, method):
        try:
            self.handle_one(method)
        except Fail as e:
            self.close_connection = True   # 本文を読み切っていないことがある
            self.send(e.code, f'error: {e.msg}\n')
        except Exception as e:
            self.close_connection = True
            sys.stderr.write(f'error: {e!r}\n')
            self.send(500, 'error: サーバーで失敗しました\n')

    def do_GET(self): self.dispatch('GET')
    def do_POST(self): self.dispatch('POST')
    def do_PUT(self): self.dispatch('PUT')


def main():
    os.umask(0o022)
    # 既定では動かさない。site.toml に api = true と書いたサイトだけ (入れただけで外からの受け口が開かないように)
    if G.SITE.get('api') is not True:
        print('gitcodes-api: site.toml に api = true が無いので、API は起動しません (既定はオフ)。使うときだけ書いてください', file=sys.stderr)
        sys.exit(0)
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()


if __name__ == '__main__':
    main()
