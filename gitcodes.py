#!/usr/bin/env python3
"""GitCodes (git.satoru.net) — git push されたリポジトリから、GitHub 風のページを同じ形で作る。

  gitcodes init <name>      プロジェクトを作る (push 先のリポジトリ <store>/<name>.git と、サイトのフォルダ)
  gitcodes build <name>     ページを作り直す (push すると post-receive フックがこれを呼ぶ)
  gitcodes build-all        全プロジェクトを作り直す (見た目を変えたあとなど)
  gitcodes portal           一番上のページ (プロジェクトの一覧) だけ作り直す
  gitcodes popular [--all]  アクセスログからプロジェクトごとの PV (ページの表示回数) を数え直して、一番上のページを作り直す (site.toml の access_log)
  gitcodes list             プロジェクトの一覧
  gitcodes requests [--all] API の申請の一覧 (承認待ち)
  gitcodes approve <id>     申請を承認する (そのトークンで、そのプロジェクトに送れるようになる) / deny <id> / revoke <id>
  gitcodes token <name>     申請なしで、プロジェクトのトークンを出す
  gitcodes guide            AI 向けの説明 (AGENTS.md。無ければ README-AI.md) を出す

作るもの (サイトのフォルダ <webroot>/<name>/ の中):
  source/                   リポジトリのトップ (ファイル一覧・README・About・Clone)
  source/tree/ blob/ raw/   フォルダ・ファイル (行番号つき)・ファイルそのもの
  source/commits.html       最近のコミット (名前と件名だけ。メールアドレスは出さない)
  source/<repo>-<branch>.zip  ソース一式
  source/<repo>.git         git clone 用 (公開するブランチとタグだけ。clone = "snapshot" なら履歴なしの 1 コミット)
  releases/                 リリースの一覧 (DMG などは releases/download/<tag>/ に置いたものを載せる)
  issues/                   issues = "page" のときだけ
そのほか (サイト本体・docs・img・releases/download・appcast.xml) には触らない。

設定は、リポジトリの一番上の .gitcodes.toml と、サーバーの projects/<name>.toml (こちらが優先)。README.md を参照。
"""
import fcntl, hashlib, html, json, os, re, shutil, subprocess, sys, time, tomllib
from urllib.parse import quote

HOME = os.path.dirname(os.path.realpath(__file__))
with open(os.path.join(HOME, 'site.toml'), 'rb') as _f:
    SITE = tomllib.load(_f)
WEBROOT = os.environ.get('GITCODES_WEBROOT') or SITE['webroot']   # (環境変数は試すとき用)
STORE = os.environ.get('GITCODES_STORE') or SITE['store']
SITE_URL = SITE['url'].rstrip('/') + '/'
CSS_FILE = os.path.join(HOME, 'gitcodes.css')
AUTO = '<!-- gitcodes:auto -->'
IMG = ('.png', '.jpg', '.jpeg', '.gif', '.ico', '.bmp', '.svg', '.webp')
MAX_TEXT = 1_500_000
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')

# GIT_DIR などがフックから引き継がれると、ほかのリポジトリを触れない
ENV = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
# 公開するものから伏せる文字列 (サーバーのアドレスなど)。site.toml の [redact] に「伏せる文字列 = 置き換え」
REDACT = {str(k): str(v) for k, v in SITE.get('redact', {}).items()}


def redact(s):
    for k, v in REDACT.items():
        s = s.replace(k, v)
    return s

# フォルダ・ファイルなどの絵 (GitHub と同じ形の SVG。文字の記号や絵文字は環境によって欠けて見えるため)
SVG = '<svg class="ic{c}" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="{d}"/></svg>'
ICON_DIR = SVG.format(c=' d', d='M1.75 1A1.75 1.75 0 0 0 0 2.75v10.5C0 14.22.78 15 1.75 15h12.5A1.75 1.75 0 0 0 16 13.25v-8.5A1.75 1.75 0 0 0 14.25 3H7.5a.25.25 0 0 1-.2-.1l-.9-1.2C6.07 1.26 5.55 1 5 1H1.75Z')
ICON_FILE = SVG.format(c='', d='M2 1.75C2 .784 2.784 0 3.75 0h6.586c.464 0 .909.184 1.237.513l2.914 2.914c.329.328.513.773.513 1.237v9.586A1.75 1.75 0 0 1 13.25 16h-9.5A1.75 1.75 0 0 1 2 14.25Zm1.75-.25a.25.25 0 0 0-.25.25v12.5c0 .138.112.25.25.25h9.5a.25.25 0 0 0 .25-.25V6h-2.75A1.75 1.75 0 0 1 9 4.25V1.5Zm6.75.062V4.25c0 .138.112.25.25.25h2.688l-.011-.013-2.914-2.914-.013-.011Z')
ICON_SUB = SVG.format(c=' d', d='M0 2.75C0 1.784.784 1 1.75 1H5c.55 0 1.07.26 1.4.7l.9 1.2a.25.25 0 0 0 .2.1h6.75c.966 0 1.75.784 1.75 1.75v8.5A1.75 1.75 0 0 1 14.25 15H1.75A1.75 1.75 0 0 1 0 13.25Zm9.42 9.36 2.883-2.677a.25.25 0 0 0 0-.366L9.42 6.39a.249.249 0 0 0-.42.183V8.5H4.75a.75.75 0 0 0 0 1.5H9v1.927c0 .218.26.331.42.183Z')
ICON_BRANCH = SVG.format(c='', d='M9.5 3.25a2.25 2.25 0 1 1 3 2.122V6A2.5 2.5 0 0 1 10 8.5H6a1 1 0 0 0-1 1v1.128a2.251 2.251 0 1 1-1.5 0V5.372a2.25 2.25 0 1 1 1.5 0v1.836A2.493 2.493 0 0 1 6 7h4a1 1 0 0 0 1-1v-.628A2.25 2.25 0 0 1 9.5 3.25Zm-6 0a.75.75 0 1 0 1.5 0 .75.75 0 0 0-1.5 0Zm8.25-.75a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5ZM4.25 12a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Z')
ICON_CARET = SVG.format(c='', d='m4.427 7.427 3.396 3.396a.25.25 0 0 0 .354 0l3.396-3.396A.25.25 0 0 0 11.396 7H4.604a.25.25 0 0 0-.177.427Z')
# 開いたメニューは、外を押すか Esc で閉じる
SPLIT_JS = ("<script>(function(){var d=document.querySelector('.split details');if(!d)return;"
            "document.addEventListener('click',function(e){if(!d.contains(e.target))d.open=false});"
            "document.addEventListener('keydown',function(e){if(e.key==='Escape')d.open=false})})()</script>")
ICON_DL = SVG.format(c='', d='M2.75 14A1.75 1.75 0 0 1 1 12.25v-2.5a.75.75 0 0 1 1.5 0v2.5c0 .138.112.25.25.25h10.5a.25.25 0 0 0 .25-.25v-2.5a.75.75 0 0 1 1.5 0v2.5A1.75 1.75 0 0 1 13.25 14ZM7.25 7.689V2a.75.75 0 0 1 1.5 0v5.689l1.97-1.969a.749.749 0 1 1 1.06 1.06l-3.25 3.25a.749.749 0 0 1-1.06 0L4.22 6.78a.749.749 0 1 1 1.06-1.06l1.97 1.969Z')


def esc(s):
    return html.escape(s, quote=True)


def q(path):
    return quote(path, safe='/')


def day(ts):
    return time.strftime('%Y-%m-%d', time.localtime(int(ts)))


def minute(ts):
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(int(ts)))


def shown_owner(c):
    """リポジトリの名前の前に「持ち主 / 」を出すか。サイトの持ち主 (site.toml の owner) と同じなら、どれも同じ名前が並ぶだけなので出さない"""
    return bool(c['owner']) and c['owner'] != SITE.get('owner')


def when(t, short=False):
    """'2026-12-01 23:00' → <time>。ブラウザ側 (REL_JS) が「5 分前」「3 時間前」に書き換える。JS が無ければ日付のまま"""
    try:
        z = time.strftime('%z', time.localtime(time.mktime(time.strptime(t, '%Y-%m-%d %H:%M'))))
    except ValueError:
        return esc(t)
    return f'<time datetime="{t[:10]}T{t[11:]}:00{z[:3]}:{z[3:]}" title="{esc(t)}">{esc(t[:10] if short else t)}</time>'


# 静的ページなので、「〜分前」は見ている人のブラウザで計算する (30 日より前は日付のまま)
REL_JS = """<script>(function(){function f(){var n=Date.now();document.querySelectorAll('time[datetime]').forEach(function(e){
var m=Math.floor((n-Date.parse(e.getAttribute('datetime')))/60000);if(isNaN(m)||m<0||m>=43200)return;
e.textContent=m<1?'たった今':m<60?m+' 分前':m<1440?Math.floor(m/60)+' 時間前':Math.floor(m/1440)+' 日前'})}
f();setInterval(f,60000)})()</script>"""


def size_mb(n):
    return f'{n / 1048576:.1f} MB'


def write(path, s):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fp:
        fp.write(s)


def decode(b):
    """文字のファイルなら文字列、そうでなければ None"""
    if b'\0' in b[:8000]:
        return None
    for enc in ('utf-8', 'cp932'):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode('utf-8', 'replace')


def css_href():
    with open(CSS_FILE, 'rb') as f:
        return '/gitcodes.css?v=' + hashlib.sha1(f.read()).hexdigest()[:8]


def vkey(tag):
    return tuple(int(x) for x in re.findall(r'\d+', tag))


class Git:
    def __init__(self, gitdir):
        self.dir = gitdir
        self._batch = None

    def __call__(self, *a, text=True, check=True, env=None):
        r = subprocess.run(['git', '--git-dir', self.dir, '-c', 'core.quotepath=off', '-c', 'safe.directory=*', *a], capture_output=True, check=False, env=env or ENV)
        if check and r.returncode:
            raise RuntimeError(f'git {" ".join(a)}: {r.stderr.decode("utf-8", "replace").strip()}')
        return r.stdout.decode('utf-8', 'replace') if text else r.stdout

    def ok(self, *a):
        return subprocess.run(['git', '--git-dir', self.dir, *a], capture_output=True, env=ENV).returncode == 0

    def blob(self, sha):
        """ファイルの中身 (1 つのプロセスを使い回す)"""
        if self._batch is None:
            self._batch = subprocess.Popen(['git', '--git-dir', self.dir, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=ENV)
        b = self._batch
        b.stdin.write(sha.encode() + b'\n')
        b.stdin.flush()
        head = b.stdout.readline().split()
        if len(head) < 3:
            raise RuntimeError(f'cat-file {sha}: {head}')
        data = b.stdout.read(int(head[2]))
        b.stdout.read(1)
        return data

    def close(self):
        if self._batch:
            self._batch.stdin.close()
            self._batch.wait()
            self._batch = None


class History:
    """コミットの情報 (ページに出す分だけ)"""
    def __init__(self, git, ref):
        h, s, t = git('log', '-1', '--format=%h%x00%s%x00%ct', ref).rstrip('\n').split('\x00')
        self.head = (h, s, minute(t))
        self.count = int(git('rev-list', '--count', ref).strip())
        # 各ファイル・フォルダの最後のコミット (1 回の git log で集める)
        self.last = {}
        cur = None
        for line in git('log', '--format=%x01%h%x00%s%x00%ct', '--name-only', ref).split('\n'):
            if line.startswith('\x01'):
                h, s, t = line[1:].split('\x00')
                cur = (h, s, minute(t))
            elif line and cur:
                parts = line.split('/')
                for i in range(1, len(parts) + 1):
                    self.last.setdefault('/'.join(parts[:i]), cur)
        self.commits = []   # (短いハッシュ, 件名, 名前, 日時)
        for line in git('log', '-300', '--format=%h%x00%s%x00%an%x00%ct', ref).split('\n'):
            if line:
                h, s, a, t = line.split('\x00')
                self.commits.append((h, s, a, time.strftime('%Y-%m-%d %H:%M', time.localtime(int(t)))))


class Project:
    def __init__(self, name):
        if not NAME_RE.match(name):
            raise SystemExit(f'プロジェクトの名前に使えない文字があります: {name}')
        self.name = name
        self.git = Git(os.path.join(STORE, name + '.git'))
        self.root = os.path.join(WEBROOT, name)
        self.url = f'/{name}/'
        self.src = f'/{name}/source/'
        self.cfg = {}
        self.branch = None
        self.files, self.dirs, self.hist = {}, {'': set()}, None
        self.releases = []

    # ---- 設定 ----
    def load(self):
        g = self.git
        if not os.path.isdir(g.dir):
            raise SystemExit(f'リポジトリがありません: {g.dir} (gitcodes init {self.name})')
        server = {}
        p = os.path.join(HOME, 'projects', self.name + '.toml')
        if os.path.exists(p):
            with open(p, 'rb') as f:
                server = tomllib.load(f)
        cfg = {'repo': self.name, 'owner': SITE.get('owner', ''), 'title': self.name, 'description': '', 'summary': '', 'license': '',
               'clone': 'mirror', 'issues': SITE.get('issues', ''), 'icon': 'img/icon.png', 'group': '', 'order': 100,
               'snapshot_author': 'GitCodes <noreply@git.satoru.net>', 'releases': {}}
        self.cfg = {**cfg, **server}
        heads = [h for h in g('for-each-ref', '--format=%(refname:short)', 'refs/heads').split('\n') if h]
        if not heads:
            return False
        head = g('symbolic-ref', '--short', 'HEAD', check=False).strip()
        want = server.get('branch')
        if want not in heads:
            want = head if head in heads else next((h for h in ('main', 'master') if h in heads), heads[0])
        self.branch = want
        if head != want:
            g('symbolic-ref', 'HEAD', 'refs/heads/' + want)
        repo_cfg = {}
        if g.ok('cat-file', '-e', f'{want}:.gitcodes.toml'):
            try:
                repo_cfg = tomllib.loads(g('show', f'{want}:.gitcodes.toml'))
            except tomllib.TOMLDecodeError as e:
                print(f'gitcodes: .gitcodes.toml が読めません ({e})。無視します')
        for src in (repo_cfg, server):
            for k, v in src.items():
                if k == 'releases':
                    cfg['releases'] = {**cfg['releases'], **v}
                else:
                    cfg[k] = v
        cfg['branch'] = want
        self.cfg = cfg
        return True

    @property
    def icon(self):
        p = self.cfg.get('icon') or ''
        f = os.path.join(self.root, p)
        if p and os.path.isfile(f):
            return f'{self.url}{q(p)}?v={int(os.path.getmtime(f))}'
        return ''

    @property
    def has_site(self):
        f = os.path.join(self.root, 'index.html')
        if not os.path.isfile(f):
            return False
        with open(f, encoding='utf-8', errors='replace') as fp:
            return AUTO not in fp.read(400)

    @property
    def issues_url(self):
        v = self.cfg.get('issues') or ''
        return self.url + 'issues/' if v == 'page' else v

    @property
    def zip_name(self):
        return f'{self.cfg["repo"]}-{self.branch}.zip'

    @property
    def clone_url(self):
        return f'{SITE_URL}{self.name}/source/{self.cfg["repo"]}.git'

    # ---- 共通の枠 ----
    def page(self, title, body, tab='code'):
        c = self.cfg
        on = lambda k: ' class="on"' if tab == k else ''
        icon = self.icon
        tabs = f'<a href="{self.src}"{on("code")}>&lt;&gt; Code</a>'
        if self.issues_url:
            tabs += f'<a href="{esc(self.issues_url)}"{on("issues")}>Issues</a>'
        tabs += f'<a href="{self.src}commits.html"{on("commits")}>Commits ({self.hist.count})</a>'
        if self.releases:
            tabs += f'<a href="{self.url}releases/"{on("releases")}>Releases</a>'
        if self.has_site:
            tabs += f'<a href="{self.url}">Website</a>'
        owner = f'<a href="/">{esc(c["owner"])}</a><span class="sep">/</span>' if shown_owner(c) else ''
        return redact(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · GitCodes</title><link rel="stylesheet" href="{css_href()}">{f'<link rel="icon" href="{icon}">' if icon else ''}</head><body>
{topbar(project=self.name)}
<header class="top"><div class="wrap">
<div class="repo">{f'<img src="{icon}" alt="">' if icon else ''}{owner}<a href="{self.src}"><b>{esc(c["repo"])}</b></a><span class="badge">Public</span></div>
{f'<p class="desc">{esc(c["description"])}</p>' if c['description'] else ''}
<nav class="tabs">{tabs}</nav>
</div></header><main><div class="wrap">{body}</div></main>
<footer class="gcfoot"><div class="wrap">{PAGE_FOOT}</div></footer>{REL_JS if '<time ' in body else ''}</body></html>''')

    def branch_btn(self):
        return f'<span class="btn">{ICON_BRANCH}{esc(self.branch)}</span>'

    def tree_href(self, d):
        return self.src if d == '' else f'{self.src}tree/{q(d)}/'

    def blob_href(self, p):
        return f'{self.src}blob/{q(p)}.html'

    def raw_href(self, p):
        return f'{self.src}raw/{q(p)}'

    def crumbs(self, path):
        out = [f'<a href="{self.src}"><b>{esc(self.cfg["repo"])}</b></a>']
        parts = path.split('/') if path else []
        for i, name in enumerate(parts):
            if i == len(parts) - 1:
                out.append(f'<b>{esc(name)}</b>')
            else:
                out.append(f'<a href="{self.tree_href("/".join(parts[:i + 1]))}">{esc(name)}</a>')
        return '<span class="crumb">' + ' / '.join(out) + '</span>'

    def commit_head(self, path):
        h, s, d = self.hist.last.get(path, self.hist.head) if path else self.hist.head
        return f'<div class="boxhead"><span class="msg">{esc(s)}</span><code>{esc(h)}</code><span>{when(d, short=True)}</span></div>'

    def listing(self, d):
        rows = []
        if d:
            rows.append(f'<tr><td colspan="3"><a href="{self.tree_href("/".join(d.split("/")[:-1]))}">{ICON_DIR}..</a></td></tr>')
        for p, isdir in sorted(self.dirs[d], key=lambda x: (not x[1], x[0].lower())):
            name = p.split('/')[-1]
            h, s, t = self.hist.last.get(p, ('', '', ''))
            if isdir:
                link = f'<a href="{self.tree_href(p)}">{ICON_DIR}{esc(name)}</a>'
            elif self.files[p][0] == 'submodule':
                link = f'<span>{ICON_SUB}{esc(name)} @ {self.files[p][1][:7]} (サブモジュール)</span>'
            else:
                link = f'<a href="{self.blob_href(p)}">{ICON_FILE}{esc(name)}</a>'
            rows.append(f'<tr><td>{link}</td><td class="m">{esc(s)}</td><td class="t">{when(t, short=True)}</td></tr>')
        return '<div class="box">' + self.commit_head(d) + '<table class="files">' + ''.join(rows) + '</table></div>'

    # ---- Markdown (README・リリースノート用の小さな変換) ----
    def fix_link(self, u, here):
        gh = self.cfg.get('github')
        if gh:
            m = re.match(r'https://raw\.githubusercontent\.com/' + re.escape(gh) + r'/[^/]+/(.+)', u)
            if m:
                return self.raw_href(m.group(1))
            m = re.match(r'https://github\.com/' + re.escape(gh) + r'(/.*)?$', u)
            if m:
                rest = m.group(1) or ''
                m2 = re.match(r'/(blob|tree)/[^/]+/(.+?)/?$', rest)
                if m2:
                    return self.blob_href(m2.group(2)) if m2.group(1) == 'blob' else self.tree_href(m2.group(2))
                m2 = re.match(r'/releases/(latest/)?download/(.+)', rest)
                if m2:
                    return f'{self.url}releases/{m2.group(1) or ""}download/{m2.group(2)}'
                m2 = re.match(r'/releases/tag/([^/]+)', rest)
                if m2:
                    return f'{self.url}releases/tag/{m2.group(1)}/'
                if rest.startswith('/releases'):
                    return self.url + 'releases/'
                if rest.startswith(('/issues', '/pulls', '/discussions')):
                    return self.issues_url or self.src
                return self.src
        if re.match(r'^[a-z][a-z0-9+.-]*:|^#|^/', u, re.I):
            return u
        path, _, frag = u.partition('#')
        frag = '#' + frag if frag else ''
        p = os.path.normpath(os.path.join(here, path)).replace(os.sep, '/')
        if p in ('.', ''):
            return self.src + frag
        if p in self.dirs:
            return self.tree_href(p) + frag
        if p in self.files:
            return self.raw_href(p) if p.lower().endswith(IMG) else self.blob_href(p) + frag
        return u

    def inline(self, s, here):
        codes = []

        def keep(m):
            codes.append(m.group(1))
            return f'\x02{len(codes) - 1}\x03'
        s = re.sub(r'`([^`]+)`', keep, s)
        parts = re.split(r'(<[^>]+>)', s)   # すでに HTML のタグ (img など) は残す
        for i, p in enumerate(parts):
            if p.startswith('<'):
                parts[i] = re.sub(r'(src|href)="([^"]+)"', lambda m: f'{m.group(1)}="{esc(self.fix_link(html.unescape(m.group(2)), here))}"', p)
                continue
            p = esc(p)
            p = re.sub(r'!\[([^\]]*)\]\(([^)\s]+)\)', lambda m: f'<img src="{esc(self.fix_link(html.unescape(m.group(2)), here))}" alt="{m.group(1)}">', p)
            p = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', lambda m: f'<a href="{esc(self.fix_link(html.unescape(m.group(2)), here))}">{m.group(1)}</a>', p)
            p = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', p)
            p = re.sub(r'(?<!["=>])(https?://[^\s<*]+[^\s<*.,、。)])', lambda m: f'<a href="{esc(self.fix_link(html.unescape(m.group(1)), here))}">{m.group(1)}</a>', p)
            parts[i] = p
        s = ''.join(parts)
        return re.sub(r'\x02(\d+)\x03', lambda m: '<code>' + esc(codes[int(m.group(1))]) + '</code>', s)

    def markdown(self, text, here):
        out, lines, i = [], text.replace('\r\n', '\n').split('\n'), 0
        item = r'^\s*([-*]|\d+\.)\s+'
        while i < len(lines):
            l = lines[i]
            if l.startswith('```'):
                j = i + 1
                while j < len(lines) and not lines[j].startswith('```'):
                    j += 1
                out.append('<pre><code>' + esc('\n'.join(lines[i + 1:j])) + '</code></pre>')
                i = j + 1
                continue
            # 字下げ (4 つの空白かタブ) のコードブロック。空行のあとから始まる。箇条書きの続きの中の箇条書きは除く
            if re.match(r'^( {4}|\t)', l) and l.strip() and (i == 0 or not lines[i - 1].strip()) \
                    and not (out and out[-1].startswith(('<ul>', '<ol>')) and re.match(item, l)):
                j = i
                while j < len(lines) and (not lines[j].strip() or re.match(r'^( {4}|\t)', lines[j])):
                    j += 1
                buf = [re.sub(r'^( {1,4}|\t)', '', x) for x in lines[i:j]]
                while buf and not buf[-1].strip():
                    buf.pop()
                out.append('<pre><code>' + esc('\n'.join(buf)) + '</code></pre>')
                i = j
                continue
            m = re.match(r'^(#{1,6})\s+(.*)', l)
            if m:
                n = len(m.group(1))
                out.append(f'<h{n}>{self.inline(m.group(2), here)}</h{n}>')
                i += 1
                continue
            if l.startswith('|'):
                rows = []
                while i < len(lines) and lines[i].startswith('|'):
                    cells = [c.strip() for c in lines[i].strip().strip('|').split('|')]
                    if not all(re.fullmatch(r':?-+:?', c) for c in cells):
                        tag = 'td' if rows else 'th'
                        rows.append('<tr>' + ''.join(f'<{tag}>{self.inline(c, here)}</{tag}>' for c in cells) + '</tr>')
                    i += 1
                out.append('<table>' + ''.join(rows) + '</table>')
                continue
            if l.startswith('>'):
                buf = []
                while i < len(lines) and lines[i].startswith('>'):
                    buf.append(lines[i][1:].lstrip())
                    i += 1
                out.append('<blockquote>' + self.markdown('\n'.join(buf), here) + '</blockquote>')
                continue
            if re.match(item, l):
                tag = 'ol' if re.match(r'^\s*\d+\.', l) else 'ul'
                items = []
                while i < len(lines) and (re.match(item, lines[i]) or (items and lines[i].startswith('  ') and lines[i].strip())):
                    if re.match(item, lines[i]):
                        items.append(re.sub(item, '', lines[i]))
                    else:
                        items[-1] += ' ' + lines[i].strip()
                    i += 1
                out.append(f'<{tag}>' + ''.join(f'<li>{self.inline(x, here)}</li>' for x in items) + f'</{tag}>')
                continue
            if not l.strip():
                i += 1
                continue
            if re.match(r'^\s*<', l):
                out.append(self.inline(l, here))
                i += 1
                continue
            buf = []
            while i < len(lines) and lines[i].strip() and not re.match(r'^(#|```|\||>|\s*<|\s*([-*]|\d+\.)\s)', lines[i]):
                buf.append(lines[i])
                i += 1
            if not buf:   # どれにも当てはまらない行 (止まらないように 1 行進める)
                buf.append(lines[i])
                i += 1
            out.append('<p>' + '<br>\n'.join(self.inline(x, here) for x in buf) + '</p>')
        return '\n'.join(out)

    def readme_box(self, d):
        for p, isdir in sorted(self.dirs[d]):
            name = p.split('/')[-1]
            if isdir or name.lower() not in ('readme.md', 'readme.txt', 'readme') or self.files[p][0] == 'submodule':
                continue
            text = decode(self.git.blob(self.files[p][1]))
            if text is None:
                continue
            body = self.markdown(text, d) if name.lower().endswith('.md') else f'<pre>{esc(text)}</pre>'
            return f'<div class="box"><div class="boxhead"><b class="hl">{esc(name)}</b></div><div class="readme">{body}</div></div>'
        return ''

    # ---- ソースのページ ----
    def scan(self):
        g = self.git
        self.hist = History(g, self.branch)
        self.files, self.dirs = {}, {'': set()}
        for line in g('ls-tree', '-r', '-z', '--full-tree', self.branch).split('\0'):
            if not line:
                continue
            meta, path = line.split('\t', 1)
            mode, typ, sha = meta.split()
            if typ == 'blob':
                self.files[path] = (mode, sha)
            elif typ == 'commit':
                self.files[path] = ('submodule', sha)
        for p in self.files:
            parts = p.split('/')
            for i in range(1, len(parts)):
                d = '/'.join(parts[:i])
                self.dirs.setdefault(d, set())
                self.dirs['/'.join(parts[:i - 1])].add((d, True))
            self.dirs['/'.join(parts[:-1])].add((p, False))

    def apply_redact(self):
        g = self.git
        self.tree = g('rev-parse', f'{self.branch}^{{tree}}').strip()
        self.clone_mode = self.cfg['clone']
        if not REDACT:
            return
        hits = set()
        for w in REDACT:
            for x in g('grep', '-l', '-z', '-I', '-F', '-e', w, self.branch, check=False).split('\0'):
                if x:
                    hits.add(x.split(':', 1)[1])
        if hits:
            index = os.path.join(STORE, self.name + '.index')
            env = dict(ENV, GIT_INDEX_FILE=index)
            g('read-tree', self.branch, env=env)
            for path in sorted(hits):
                mode, sha = self.files[path]
                data = g.blob(sha)
                for k, v in REDACT.items():
                    data = data.replace(k.encode(), v.encode())
                new = subprocess.run(['git', '--git-dir', g.dir, 'hash-object', '-w', '--stdin'], input=data, capture_output=True, check=True, env=ENV).stdout.decode().strip()
                self.files[path] = (mode, new)
                g('update-index', '--cacheinfo', f'{mode},{new},{path}', env=env)
            self.tree = g('write-tree', env=env).strip()
            os.remove(index)
            print(f'gitcodes: 伏せる文字列を {len(hits)} 個のファイルで置き換えました')
        # 履歴のどこかに入っているなら、履歴ごとは配れない (clone 用は履歴なしの 1 コミットにする)
        if self.clone_mode != 'snapshot' and (hits or any(g('log', '--oneline', '-1', '-S' + w, self.branch).strip() for w in REDACT)):
            self.clone_mode = 'snapshot'
            print('gitcodes: 伏せる文字列が履歴に入っているので、clone 用のリポジトリは履歴なしの 1 コミットにします')

    def build_source(self, out):
        c, g = self.cfg, self.git
        repo = c['repo']
        subprocess.run(['git', '--git-dir', g.dir, 'archive', '--format=zip', f'--prefix={repo}-{self.branch}/', '-o', os.path.join(out, self.zip_name), self.tree], check=True, env=ENV)
        zsize = os.path.getsize(os.path.join(out, self.zip_name))

        for d in self.dirs:
            if d == '':
                continue
            body = f'<div class="bar">{self.branch_btn()}{self.crumbs(d)}</div>' + self.listing(d) + self.readme_box(d)
            write(os.path.join(out, 'tree', d, 'index.html'), self.page(f'{repo}/{d}', body))

        for p, (mode, sha) in self.files.items():
            if mode == 'submodule':
                continue
            data = g.blob(sha)
            raw = os.path.join(out, 'raw', p)
            os.makedirs(os.path.dirname(raw), exist_ok=True)
            with open(raw, 'wb') as fp:
                fp.write(data)
            rawhref = self.raw_href(p)
            info = f'{len(data):,} バイト'
            is_img = p.lower().endswith(IMG)
            text = None if is_img or len(data) > MAX_TEXT else decode(data)
            if is_img:
                content = f'<div class="preview"><img src="{rawhref}" alt="{esc(p)}"></div>'
            elif text is None:
                content = f'<div class="preview note">表示できないファイルです。<a href="{rawhref}">Raw</a> からダウンロードできます。</div>'
            else:
                lines = text.split('\n')
                if lines and lines[-1] == '':
                    lines.pop()
                info = f'{len(lines):,} 行 · ' + info
                if p.lower().endswith('.md'):
                    content = f'<div class="readme">{self.markdown(text, os.path.dirname(p))}</div>'
                else:
                    rows = ''.join(f'<tr id="L{n}"><td class="n"><a href="#L{n}">{n}</a></td><td class="c">{esc(l.rstrip(chr(13)))}</td></tr>' for n, l in enumerate(lines, 1))
                    content = f'<div class="scroll"><table class="code">{rows}</table></div>'
            body = (f'<div class="bar">{self.branch_btn()}{self.crumbs(p)}</div><div class="box">{self.commit_head(p)}'
                    f'<div class="boxhead"><span class="msg mut">{info}</span><a class="btn" href="{rawhref}">Raw</a></div>{content}</div>')
            write(os.path.join(out, 'blob', p + '.html'), self.page(f'{repo}/{p}', body))

        # 日ごとの [コミットの回数, 更新したファイルの数] (一番上のページのグラフ用。過去 400 日)
        days = {}
        who = self.cfg.get('activity_authors')   # フォークは、元のプロジェクトのコミットを数えないようにここで絞る
        cur = None
        for line in self.git('log', '--since=400 days ago', '--format=%x01%an%x00%ct', '--name-only', self.branch).split('\n'):
            if line.startswith('\x01'):
                a, t = line[1:].split('\x00')
                cur = days.setdefault(day(t), [0, 0]) if not who or a in who else None
                if cur:
                    cur[0] += 1
            elif line and cur:
                cur[1] += 1
        write(os.path.join(out, 'activity.json'), json.dumps(days, sort_keys=True))

        # コミットの一覧
        rows = ''.join(f'<li><span class="s">{esc(s)}<br><span class="note">{esc(a)} · {when(t)}</span></span><code>{esc(h)}</code></li>' for h, s, a, t in self.hist.commits)
        more = f'<p class="note">最近の {len(self.hist.commits)} 件を出しています (全部で {self.hist.count} 件)。</p>' if self.hist.count > len(self.hist.commits) else ''
        write(os.path.join(out, 'commits.html'), self.page(f'Commits · {repo}', f'<div class="bar">{self.branch_btn()}<span class="crumb"><b>Commits</b></span></div>{more}<div class="box"><ul class="commits">{rows}</ul></div>', tab='commits'))

        write(os.path.join(out, 'commits.json'), redact(json.dumps([list(x) for x in self.hist.commits[:15]], ensure_ascii=False)))

        # リポジトリのトップ
        about = f'<p>{esc(c["summary"] or c["description"])}</p>' if c['summary'] or c['description'] else ''
        if self.has_site:
            about += f'<p><a href="{self.url}">{esc(SITE_URL.split("//")[1])}{esc(self.name)}/</a></p>'
        if c.get('docs'):
            about += f'<p><a href="{self.url}{esc(c["docs"])}">ドキュメント</a></p>'
        if c.get('download'):
            about += f'<p><a href="{self.url}{esc(c["download"])}">最新版をダウンロード</a></p>'
        if c['license']:
            about += f'<p>{esc(c["license"])}</p>'
        if self.issues_url:
            about += f'<p><a href="{esc(self.issues_url)}">不具合の報告・要望</a></p>'
        side = f'<div class="box"><div class="boxhead"><b class="hl">About</b></div><div class="readme side">{about}</div></div>'
        if self.releases:
            r = self.releases[0]
            side += (f'<div class="box"><div class="boxhead"><b class="hl">Releases</b> <span class="badge">{len(self.releases)}</span></div>'
                     f'<div class="readme side"><p><a href="{self.url}releases/tag/{q(r["tag"])}/"><b>{esc(c["title"])} {esc(r["ver"])}</b></a> '
                     f'<span class="badge latest">Latest</span><br><span class="note">{esc(r["date"])}</span></p>'
                     f'<p><a href="{self.url}releases/">すべてのリリース</a></p></div></div>')
        side += (f'<div class="box"><div class="boxhead"><b class="hl">Clone</b></div><div class="side">'
                 f'<input class="clone" readonly value="git -c http.version=HTTP/1.1 clone {esc(self.clone_url)}" onclick="this.select()">'
                 f'<p class="note"><a href="{self.src}{q(self.zip_name)}">Download ZIP</a> ({size_mb(zsize)})</p></div></div>')
        note = f'<p class="note">{c["notice"]}</p>' if c.get('notice') else ''
        home = (f'{note}<div class="cols"><div><div class="bar">{self.branch_btn()}<a class="btn" href="{self.src}commits.html">{self.hist.count} Commits</a>'
                f'<span style="flex:1"></span>{self.download_btn(zsize)}</div>'
                + self.listing('') + self.readme_box('') + f'</div><div>{side}</div></div>')
        write(os.path.join(out, 'index.html'), self.page(f'{c["owner"]}/{repo}: {c["title"]}' if shown_owner(c) else f'{repo}: {c["title"]}', home))

    # ---- git clone 用のリポジトリ (source/<repo>.git) ----
    def build_clone(self, pub):
        g, c = self.git, self.cfg
        b = self.branch
        if self.clone_mode == 'snapshot':   # 履歴を出さない: いまのソースを 1 つのコミットにしたもの
            if os.path.isdir(pub):
                shutil.rmtree(pub)
            m = re.match(r'(.*?)\s*<(.*)>', c['snapshot_author'])
            env = dict(ENV, GIT_AUTHOR_NAME=m.group(1), GIT_AUTHOR_EMAIL=m.group(2), GIT_COMMITTER_NAME=m.group(1), GIT_COMMITTER_EMAIL=m.group(2))
            sha = g('commit-tree', self.tree, '-m', f'{c["title"]} のソース ({b} {self.hist.head[0]} 時点)', env=env).strip()
            subprocess.run(['git', 'init', '-q', '--bare', pub], check=True, env=ENV)
            g('push', '-q', pub, f'{sha}:refs/heads/{b}')
        else:   # ブランチとタグをそのまま (ほかのブランチは出さない)
            if not os.path.isdir(pub):
                subprocess.run(['git', 'init', '-q', '--bare', pub], check=True, env=ENV)
            elif os.stat(pub).st_uid != os.geteuid():   # rsync で置かれたもの: 持ち主が違うと git が送るのを断る
                subprocess.run(['chown', '-R', str(os.geteuid()), pub], check=True)
            g('push', '-q', '--force', '--prune', pub, f'refs/heads/{b}:refs/heads/{b}', 'refs/tags/*:refs/tags/*')
        p = Git(pub)
        p('symbolic-ref', 'HEAD', 'refs/heads/' + b)
        p('gc', '-q')
        p('update-server-info')
        hook = os.path.join(pub, 'hooks')
        if os.path.isdir(hook):
            shutil.rmtree(hook)

    # ---- リリース ----
    def download_btn(self, zsize):
        """ソースのページの緑のボタン。配布ファイルのあるプロジェクトは、押すと本体 (最新の版) が落ち、▼ からソースの ZIP も選べる"""
        zip_href = f'{self.src}{q(self.zip_name)}'
        r = next((r for r in self.releases if r['assets']), None)
        if not r:
            return f'<a class="btn green" href="{zip_href}">{ICON_DL}Download ZIP</a>'
        base = f'{self.url}releases/download/{q(r["tag"])}/'
        items = ''.join(f'<a href="{base}{q(f)}">{ICON_DL}<span><b>{esc(self.cfg["title"])} {esc(r["ver"])}</b><br>'
                        f'<span class="note">{esc(f)} · {size_mb(n)}</span></span></a>' for f, n in r['assets'])
        items += (f'<a href="{zip_href}">{ICON_DL}<span><b>Download Source</b><br>'
                  f'<span class="note">{esc(self.zip_name)} · {size_mb(zsize)}</span></span></a>')
        return (f'<span class="split"><a class="btn green" href="{base}{q(r["assets"][0][0])}">{ICON_DL}Download {esc(r["ver"])}</a>'
                f'<details><summary class="btn green" aria-label="ダウンロードするものを選ぶ" title="ダウンロードするものを選ぶ">{ICON_CARET}</summary>'
                f'<div class="menu">{items}</div></details></span>' + SPLIT_JS)

    def scan_releases(self):
        """リリースの一覧。releases/download/<tag>/ に置いたファイルと、設定の list / history / notes から"""
        g, rc = self.git, self.cfg['releases']
        b = self.branch
        dl = os.path.join(self.root, 'releases', 'download')
        rels = {}
        if os.path.isdir(dl):
            for tag in os.listdir(dl):
                d = os.path.join(dl, tag)
                files = sorted(f for f in os.listdir(d) if not f.startswith('.')) if os.path.isdir(d) else []
                if files:
                    rels[tag] = {'tag': tag, 'assets': [(f, os.path.getsize(os.path.join(d, f))) for f in files],
                                 'date': day(max(os.path.getmtime(os.path.join(d, f)) for f in files)), 'notes': ''}

        def show(path):
            return g('show', f'{b}:{path}') if path and g.ok('cat-file', '-e', f'{b}:{path}') else None
        text = show(rc.get('list'))   # 「タグ 日付 …」の行
        if text:
            for line in text.split('\n'):
                f = line.split()
                if len(f) >= 2 and not line.startswith('#'):
                    rels.setdefault(f[0], {'tag': f[0], 'assets': [], 'notes': ''})['date'] = f[1]
        hist = show(rc.get('history'))   # <h2 id="v1.2.3">1.2.3 (日付)</h2><ul>…</ul> の並び
        if hist:
            base = self.url + rc.get('history_base', '')
            for m in re.finditer(r'<h2 id="(v[^"]+)">[^<(]*\(([^)]+)\)</h2>\s*<ul>(.*?)</ul>', hist, re.S):
                tag, date, ul = m.groups()
                ul = re.sub(r'href="(?![a-z]+:|#|/)([^"]+)"', lambda x: f'href="{base}{x.group(1)}"', ul)
                r = rels.setdefault(tag, {'tag': tag, 'assets': []})
                r['date'], r['notes'] = date, f'<h3>変更点</h3><ul>{ul}</ul>'
        log = show(rc.get('changelog'))   # Markdown: 「## v1.2.3 (日付)」の見出しごとに 1 つの版
        if log:
            for m in re.finditer(r'^## (v?\d\S*)(?: \(([^)]+)\))?[ \t]*\n(.*?)(?=^## |\Z)', log, re.S | re.M):
                tag, date, text = m.groups()
                r = rels.setdefault(tag, {'tag': tag, 'assets': []})
                r['notes'] = self.markdown(text.strip(), os.path.dirname(rc['changelog']))
                if date:
                    r['date'] = date
        for tag, r in rels.items():
            if not r.get('notes') and rc.get('notes'):
                path = rc['notes'].replace('{tag}', tag)
                md = show(path)
                if md:
                    md = re.sub(r'^.*Generated with \[Claude Code\].*$', '', md, flags=re.M)
                    r['notes'] = self.markdown(md, os.path.dirname(path))
            if g.ok('rev-parse', '-q', '--verify', f'refs/tags/{tag}^{{commit}}'):
                r['commit'] = g('rev-parse', '--short', f'refs/tags/{tag}^{{commit}}').strip()
                r.setdefault('date', g('log', '-1', '--format=%cs', f'refs/tags/{tag}').strip())
                if not r.get('notes') and g('cat-file', '-t', f'refs/tags/{tag}').strip() == 'tag':
                    msg = g('tag', '-l', '--format=%(contents)', tag).strip()
                    r['notes'] = self.markdown(msg, '') if msg else ''
            r.setdefault('date', '')
            r['ver'] = tag[1:] if re.match(r'v\d', tag) else tag
        self.releases = sorted(rels.values(), key=lambda r: vkey(r['tag']), reverse=True)

    def release_card(self, r, latest, link=True):
        c, rc = self.cfg, self.cfg['releases']
        base = f'{self.url}releases/download/{q(r["tag"])}/'
        note = f' <span class="note">{esc(rc["asset_note"])}</span>' if rc.get('asset_note') else ''
        assets = ''.join(f'<li><a href="{base}{q(f)}">{ICON_DL}{esc(f)}</a> <span class="note">{size_mb(n)}</span>{note}</li>' for f, n in r['assets'])
        if not r['assets']:
            assets = '<li class="note">この版のファイルは置いていません (最新の版をお使いください)</li>'
        if latest:
            assets += f'<li><a href="{self.src}{q(self.zip_name)}">{ICON_DL}Source code (zip)</a></li>'
        badge = ' <span class="badge latest">Latest</span>' if latest else ''
        name = f'{esc(c["title"])} {esc(r["ver"])}'
        if link:
            name = f'<a href="{self.url}releases/tag/{q(r["tag"])}/">{name}</a>'
        tagline = f'<code>{esc(r["tag"])}</code>' + (f' · <code>{r["commit"]}</code>' if r.get('commit') else '') + (f' · {esc(r["date"])}' if r['date'] else '')
        return (f'<div class="box" id="{esc(r["tag"])}"><div class="boxhead"><span class="msg"><b class="rel">{name}</b>{badge}</span><span>{tagline}</span></div>'
                f'<div class="readme">{r["notes"]}<h3>Assets</h3><ul class="assets">{assets}</ul></div></div>')

    def build_releases(self):
        rel = os.path.join(self.root, 'releases')
        if not self.releases:
            return
        title = self.cfg['title']
        cards = ''.join(self.release_card(r, i == 0) for i, r in enumerate(self.releases))
        write(os.path.join(rel, 'index.html'), self.page(f'Releases · {self.cfg["repo"]}', f'<div class="bar"><span class="crumb"><b>Releases</b></span></div>{cards}', tab='releases'))
        keep = set()
        for i, r in enumerate(self.releases):
            keep.add(r['tag'])
            body = f'<div class="bar"><span class="crumb"><a href="{self.url}releases/">Releases</a> / <b>{esc(r["tag"])}</b></span></div>' + self.release_card(r, i == 0, link=False)
            write(os.path.join(rel, 'tag', r['tag'], 'index.html'), self.page(f'{title} {r["ver"]}', body, tab='releases'))
        tagdir = os.path.join(rel, 'tag')
        for t in os.listdir(tagdir):
            if t not in keep:
                shutil.rmtree(os.path.join(tagdir, t))
        to = f'{self.url}releases/tag/{q(self.releases[0]["tag"])}/'
        write(os.path.join(rel, 'latest', 'index.html'), f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={to}"><a href="{to}">{esc(title)} {esc(self.releases[0]["ver"])}</a>')

    def build_issues(self):
        if self.cfg.get('issues') != 'page':
            return
        text = self.cfg.get('issues_html') or '<p>不具合の報告やご要望は、X (<a href="https://x.com/satorunet">@satorunet</a>) へお送りください。</p>'
        body = f'<div class="box"><div class="boxhead"><b class="hl">Issues (不具合の報告・要望)</b></div><div class="readme">{text}</div></div>'
        write(os.path.join(self.root, 'issues', 'index.html'), self.page(f'Issues · {self.cfg["repo"]}', body, tab='issues'))

    # ---- まとめて作る ----
    def build(self):
        os.makedirs(STORE, exist_ok=True)
        with open(os.path.join(STORE, self.name + '.lock'), 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            t0 = time.time()
            if not self.load():
                print(f'gitcodes: {self.name}: まだ何も push されていません')
                return False
            os.makedirs(self.root, exist_ok=True)
            publish_css()
            self.scan()
            self.apply_redact()
            self.scan_releases()
            src, new, old = (os.path.join(self.root, x) for x in ('source', '.source.new', '.source.old'))
            for d in (new, old):
                if os.path.exists(d):
                    shutil.rmtree(d)
            os.makedirs(new)
            self.build_source(new)
            self.git.close()
            pubname = self.cfg['repo'] + '.git'
            if self.clone_mode == 'snapshot':
                self.build_clone(os.path.join(new, pubname))
            # 入れ替え (clone 用のリポジトリは使い回して、増えた分だけ送る)
            if os.path.exists(src):
                os.rename(src, old)
            os.rename(new, src)
            if self.clone_mode != 'snapshot':
                if os.path.isdir(os.path.join(old, pubname)):
                    os.rename(os.path.join(old, pubname), os.path.join(src, pubname))
                self.build_clone(os.path.join(src, pubname))
            if os.path.exists(old):
                shutil.rmtree(old)
            self.build_releases()
            self.build_issues()
            if not os.path.exists(os.path.join(self.root, 'index.html')):   # サイトが無いプロジェクトは、ソースへ送る
                write(os.path.join(self.root, 'index.html'), f'<!doctype html>{AUTO}<meta charset="utf-8"><meta http-equiv="refresh" content="0;url={self.src}"><a href="{self.src}">{esc(self.cfg["title"])}</a>')
            relabel(self.root)
            print(f'gitcodes: {SITE_URL}{self.name}/source/ を作りました ({len(self.files)} files, {self.branch} {self.hist.head[0]}, {time.time() - t0:.1f} 秒)')
            return True


def topbar(q='', project=''):
    """どのページにも付く一番上の帯 (ロゴ・コードの検索)"""
    hidden = f'<input type="hidden" name="project" value="{esc(project)}">' if project else ''
    hint = 'このプロジェクトのコードを検索' if project else 'コードを検索'
    return (f'<div class="gc"><a href="/"><b>GitCodes</b></a><form action="/api/search" role="search">'
            f'<input type="search" name="q" value="{esc(q)}" placeholder="{hint}" aria-label="{hint}">{hidden}</form><a class="nav" href="/api/">API</a></div>')


def relabel(path):
    """SELinux: nginx が読めるように"""
    if shutil.which('chcon'):
        subprocess.run(['chcon', '-R', '-t', 'httpd_sys_content_t', path], capture_output=True)


def publish_css():
    dst = os.path.join(WEBROOT, 'gitcodes.css')
    shutil.copyfile(CSS_FILE, dst + '.new')
    os.replace(dst + '.new', dst)
    relabel(dst)


def projects():
    if not os.path.isdir(STORE):
        return []
    return sorted(d[:-4] for d in os.listdir(STORE) if d.endswith('.git') and NAME_RE.match(d[:-4]))


# ---- サイト共通のフッター (一番上のページと、各プロジェクトのサイトのページに同じものを入れる) ----
FOOT_CSS = (
    '.gcf{background:linear-gradient(180deg,#fff,#f3f4f6);border-top:1px solid #e3e4e8;color:#1d1d1f;text-align:left;'
    'font:15px/1.7 -apple-system,BlinkMacSystemFont,"Hiragino Sans",sans-serif}.gcf *{box-sizing:border-box}'
    '.gcf-w{max-width:1080px;margin:0 auto;padding:0 24px}'
    '.gcf-in{display:grid;grid-template-columns:1.6fr 1fr 1fr;gap:36px;padding-top:40px;padding-bottom:30px}'
    '.gcf-logo{display:flex;align-items:center;gap:12px}'
    '.gcf-mark{width:40px;height:40px;border-radius:10px;background:#1f2328;color:#fff;display:flex;align-items:center;justify-content:center;flex:none}'
    '.gcf-logo b{font-size:1.15rem;display:block;line-height:1.3;color:inherit}.gcf-logo small{display:block;font-size:.8rem;color:#6e6e73}'
    '.gcf-brand p{color:#6e6e73;font-size:.9rem;line-height:1.7;margin:14px 0 0;max-width:460px}.gcf-brand p a{color:#0066cc}'
    '.gcf-col h3{font-size:.75rem;font-weight:700;letter-spacing:.12em;color:#6e6e73;margin:4px 0 12px;padding:0;border:0}'
    '.gcf-col a{display:flex;align-items:center;gap:8px;color:#1d1d1f;text-decoration:none;font-size:.9rem;padding:4px 0}.gcf-col a:hover{color:#0066cc}'
    '.gcf-col img,.gcf-av{width:18px;height:18px;border-radius:4px;flex:none;margin:0}'
    '.gcf-col a.gcf-more{color:#6e6e73;font-size:.85rem;margin-top:4px}.gcf-col a.gcf-more:hover{color:#0066cc}'
    '.gcf-av{background:#1f2328;color:#fff;display:inline-flex;align-items:center;justify-content:center;font-size:11px;font-weight:700}'
    '.gcf-bottom{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;border-top:1px solid #e3e4e8;padding-top:16px;padding-bottom:26px;font-size:.8rem;color:#6e6e73}'
    '.gcf-bottom a{color:#6e6e73;text-decoration:none;font-weight:700}.gcf-bottom a:hover{color:#0066cc}'
    '@media(max-width:700px){.gcf-in{grid-template-columns:1fr 1fr;gap:26px}.gcf-brand{grid-column:1/-1}}')
FOOT_DARK = ('@media(prefers-color-scheme:dark){.gcf{background:linear-gradient(180deg,#111,#000);border-color:#2c2c2e;color:#f5f5f7}'
             '.gcf-col a{color:#f5f5f7}.gcf-bottom{border-color:#2c2c2e}.gcf-mark{background:#2c2c2e}}')
# フッターの文言。サイトごとの言葉 (運営者・呼びかけ・リンク) は site.toml の [footer] に書く。ここにあるのは、だれのサイトでも通じる既定の文面
FOOT = SITE.get('footer', {})
GITCODES_URL = 'https://git.satoru.net/gitcodes/'
FOOT_TEXT = {
    'ja': (FOOT.get('about_ja') or 'このサイトは、オープンソースプロジェクトのソースコードとリリースを公開しています。どのプロジェクトも、ソースを見たり、ダウンロードしたりできます。'
           f'<a href="{GITCODES_URL}">GitCodes</a> で動いています。',
           'プロジェクト', 'リンク', 'ライセンスは各プロジェクトのものに従います'),
    'en': (FOOT.get('about_en') or 'This site publishes the source code and releases of open-source projects. You can browse and download the source of every project. '
           f'Powered by <a href="{GITCODES_URL}">GitCodes</a>.',
           'PROJECTS', 'LINKS', 'Each project is released under its own license'),
}
X_ICON = '<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor" aria-hidden="true"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>'


# ソースやリリースのページの下の 1 行 (footer.line。無ければ既定の文面)
PAGE_FOOT = FOOT.get('line') or ('オープンソースプロジェクトのソースコードとリリースを公開しています。 ・ <a href="/">トップ</a>'
                                 + (' ・ <a href="/api/">API</a>' if SITE.get('api') is True else '') + f' ・ <a href="{GITCODES_URL}">GitCodes</a>')


def foot_links():
    """フッターの「リンク」の列: X (footer.x)・運営者 (footer.operator)・API (api = true のときだけ)"""
    out = ''
    if FOOT.get('x'):
        out += f'<a href="https://x.com/{esc(FOOT["x"])}" target="_blank" rel="noopener">{X_ICON}@{esc(FOOT["x"])}</a>'
    if FOOT.get('operator_url'):
        out += f'<a href="{esc(FOOT["operator_url"])}">{esc(FOOT.get("operator") or FOOT["operator_url"])}</a>'
    if SITE.get('api') is True:
        out += '<a href="/api/">API</a>'
    return out or f'<a href="{GITCODES_URL}">GitCodes</a>'


def foot_owner():
    """© のあとに出す名前 (footer.operator。無ければ owner、それも無ければサイトのホスト名)"""
    name = esc(FOOT.get('operator') or SITE.get('owner') or SITE_URL.split('//')[1].strip('/'))
    return f'<a href="{esc(FOOT["operator_url"])}">{name}</a>' if FOOT.get('operator_url') else name


FOOT_BEGIN, FOOT_END = '<!-- gitcodes:footer -->', '<!-- /gitcodes:footer -->'


def foot_projects(ps):
    """フッターに出すプロジェクト。全部は並べず、人気順 (一番上のページと同じ PV の順) に上から footer.projects 件 (既定 5)。
    順番: 設定 featured = true のもの → 過去 30 日の PV が多いもの → (PV を数えていなければ) 過去 30 日のコミットが多いもの → 最後の更新が新しいもの。残りは「すべてのプロジェクト」のリンクにまとめる"""
    import datetime
    n = FOOT.get('projects', 5)
    if not isinstance(n, int) or n <= 0:
        n = len(ps)
    pop = popularity()
    since = (datetime.date.today() - datetime.timedelta(days=29)).isoformat()

    def key(p):
        try:
            with open(os.path.join(p.root, 'source', 'activity.json'), encoding='utf-8') as f:
                days = {k: (v[0] if isinstance(v, list) else v) for k, v in json.load(f).items()}
        except (OSError, ValueError):
            days = {}
        live = [k for k, v in days.items() if v]
        return (not p.cfg.get('featured'), -pop.get(p.name, 0), -sum(days[k] for k in live if k >= since), -int(max(live, default='0').replace('-', '')), p.cfg['order'], p.name)
    return sorted(ps, key=key)[:n]


def site_footer(ps, lang='ja', dark=True):
    about, h_proj, h_link, lic = FOOT_TEXT[lang]
    links = ''
    top = foot_projects(ps)
    for p in top:
        href = p.url + ('en/' if lang == 'en' and os.path.isfile(os.path.join(p.root, 'en', 'index.html')) else '')
        av = f'<img src="{p.icon}" alt="" width="18" height="18">' if p.icon else f'<span class="gcf-av">{esc(p.cfg["title"][:1].upper())}</span>'
        links += f'<a href="{href}">{av}{esc(p.cfg["title"])}</a>'
    if len(top) < len(ps):
        links += f'<a class="gcf-more" href="/">{"All projects" if lang == "en" else "すべてのプロジェクト"} ({len(ps)}) →</a>'
    return (f'<style>{FOOT_CSS}{FOOT_DARK if dark else ""}</style><div class="gcf" role="contentinfo"><div class="gcf-w gcf-in"><div class="gcf-brand">'
            '<div class="gcf-logo"><span class="gcf-mark"><svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor" aria-hidden="true"><path d="m11.28 3.22 4.25 4.25a.75.75 0 0 1 0 1.06l-4.25 4.25a.75.75 0 0 1-1.06-1.06L13.94 8l-3.72-3.72a.75.75 0 0 1 1.06-1.06Zm-6.56 0a.75.75 0 0 1 0 1.06L1.06 8l3.72 3.72a.75.75 0 0 1-1.06 1.06L-.53 8.53a.75.75 0 0 1 0-1.06l4.25-4.25a.75.75 0 0 1 1.06 0Z" transform="translate(.5 0)"/></svg></span>'
            f'<div><b>GitCodes</b><small>{esc(SITE_URL.split("//")[1].strip("/"))}</small></div></div><p>{about}</p></div>'
            f'<nav class="gcf-col"><h3>{h_proj}</h3>{links}</nav>'
            f'<nav class="gcf-col"><h3>{h_link}</h3>{foot_links()}</nav></div>'
            f'<div class="gcf-w gcf-bottom"><span>© {time.strftime("%Y")} {foot_owner()}</span><span>{lic}</span></div></div>')


def inject_footers(ps):
    """各プロジェクトのサイトのページ (index.html と en/index.html) に、共通のフッターを入れる。
    目印 (<!-- gitcodes:footer --> … <!-- /gitcodes:footer -->) のあいだを差し替える。目印が無ければ </body> の前に足す"""
    for p in ps:
        for rel in p.cfg.get('site_pages', ['index.html', 'en/index.html']):
            f = os.path.join(p.root, rel)
            if not os.path.isfile(f):
                continue
            with open(f, encoding='utf-8', errors='surrogateescape') as fp:
                s = fp.read()
            if AUTO in s[:400] or '</body>' not in s:
                continue
            lang = 'en' if re.search(r'<html[^>]*\blang="en', s[:600]) else 'ja'
            block = FOOT_BEGIN + site_footer(ps, lang, dark=bool(p.cfg.get('site_dark'))) + FOOT_END
            if FOOT_BEGIN in s and FOOT_END in s:
                n = s[:s.index(FOOT_BEGIN)] + block + s[s.index(FOOT_END) + len(FOOT_END):]
            else:
                i = s.rindex('</body>')
                n = s[:i] + block + '\n' + s[i:]
            if n != s:
                with open(f, 'w', encoding='utf-8', errors='surrogateescape') as fp:
                    fp.write(n)
                relabel(f)


def listed():
    """一覧に出すプロジェクト (並び順どおり)"""
    ps = []
    for n in projects():
        p = Project(n)
        p.load()
        if not p.cfg.get('hidden') and os.path.isdir(os.path.join(p.root, 'source')):
            ps.append(p)
    ps.sort(key=lambda p: (p.cfg['order'], p.name))
    return ps


def activity_graph(per):
    """GitHub の草のようなグラフ (過去 53 週、日曜はじまり) と集計。per = [(Project, {日: [コミットの回数, 更新したファイルの数]})]
    回数とファイル数の 2 枚を作り、ラジオボタン (CSS だけ) で切り替える"""
    import datetime
    today = datetime.date.today()
    start = today - datetime.timedelta(days=(today.weekday() + 1) % 7 + 52 * 7)   # 52 週前の日曜
    since = (today - datetime.timedelta(days=364)).isoformat()
    m30 = (today - datetime.timedelta(days=29)).isoformat()
    w7 = (today - datetime.timedelta(days=6)).isoformat()
    S, X0, Y0 = 13, 24, 16
    W, H = X0 + 53 * S, Y0 + 7 * S

    def panel(idx, cls, unit, label, daylabel):
        val = lambda v: (v[idx] if isinstance(v, list) else (v if idx == 0 else 0))   # 古い形 (回数だけ) も読める
        total = {}
        for _, d in per:
            for k, v in d.items():
                if k >= since and val(v):
                    total[k] = total.get(k, 0) + val(v)
        vals = sorted(total.values())   # 濃さは四分位で決める (最初の取り込みのような飛び抜けた日があっても、ほかの日が薄くならない)
        cuts = [vals[len(vals) * i // 4] for i in (1, 2, 3)] if vals else []
        level = lambda n: 0 if not n else 1 + sum(n > c for c in cuts)
        out, month = [], None
        for w in range(53):
            for i in range(7):
                dt = start + datetime.timedelta(days=w * 7 + i)
                if dt > today:
                    break
                k = dt.isoformat()
                n = total.get(k, 0)
                if i == 0 and dt.month != month and w < 52:
                    if month is not None or dt.day <= 7:
                        out.append(f'<text x="{X0 + w * S}" y="10">{dt.month}月</text>')
                    month = dt.month
                out.append(f'<rect class="l{level(n)}" x="{X0 + w * S}" y="{Y0 + i * S}" width="10" height="10" rx="2"><title>{k}: {n:,} {unit}</title></rect>')
        for i, name in ((1, '月'), (3, '水'), (5, '金')):
            out.append(f'<text x="0" y="{Y0 + i * S + 9}">{name}</text>')
        best = max(total.items(), key=lambda x: (x[1], x[0]), default=None)
        stats = [('過去 1 年', f'{sum(total.values()):,} {unit}'), ('過去 30 日', f'{sum(n for k, n in total.items() if k >= m30):,} {unit}'),
                 ('過去 7 日', f'{sum(n for k, n in total.items() if k >= w7):,} {unit}'), (daylabel, f'{len(total)} 日')]
        if best:
            stats.append(('いちばん多い日', f'{best[1]:,} {unit} ({best[0]})'))
        by = sorted(((sum(val(v) for k, v in d.items() if k >= since), p) for p, d in per), key=lambda x: -x[0])
        by = ''.join(f'<span><a href="{p.src}commits.html">{esc(p.cfg["repo"])}</a> {n:,} {unit}</span>' for n, p in by if n)
        return (f'<div class="box act {cls}"><div class="act-g"><svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="過去 1 年の日ごとの{label}">{"".join(out)}</svg></div>'
                '<div class="act-l">少ない<i class="l0"></i><i class="l1"></i><i class="l2"></i><i class="l3"></i><i class="l4"></i>多い</div>'
                '<dl class="act-s">' + ''.join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in stats) + '</dl>'
                f'<div class="act-p">{by}</div></div>\n')

    return ('<div class="acts"><input type="radio" name="act" id="act-c" checked><input type="radio" name="act" id="act-f">\n'
            '<h2>更新の頻度 <span class="seg"><label for="act-c">コミットの回数</label><label for="act-f">更新ファイル数</label></span></h2>\n'
            + panel(0, 'pc', '回', 'コミットの回数', 'コミットした日') + panel(1, 'pf', 'ファイル', '更新したファイルの数', '更新した日') + '</div>\n')


ICON_EYE = ('<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" role="img" aria-label="表示回数">'
            '<path d="M1 8s2.5-4.75 7-4.75S15 8 15 8s-2.5 4.75-7 4.75S1 8 1 8Z"/><circle cx="8" cy="8" r="2"/></svg>')
POP_FILE = os.path.join(HOME, 'state', 'popularity.json')
POP_BOT = re.compile(r'bot|crawl|spider|slurp|curl|wget|python|go-http|java/|headless|scan|monitor|preview|fetch|facebookexternalhit|feed|http-client|libwww|okhttp|axios|node|scrapy|archive', re.I)
POP_DEEP = ('source/blob/', 'source/raw/', 'source/tree/')   # ブラウザを名乗るクローラーが総なめするので数えない (ファイルの多さの順になってしまう)
POP_LINE = re.compile(r'^([^\[]*)\[(\d\d)/(\w{3})/(\d{4}):[^\]]*\] "(?:GET) /([A-Za-z0-9][A-Za-z0-9._-]*)/(\S*) [^"]*" (200|304) \S+ "[^"]*" "([^"]*)"')


def popularity():
    """プロジェクトごとの PV (過去 30 日のページの表示回数。gitcodes popular が数えたもの)。数えていなければ {}"""
    import datetime
    try:
        with open(POP_FILE, encoding='utf-8') as f:
            days = json.load(f)
    except (OSError, ValueError):
        return {}
    since = (datetime.date.today() - datetime.timedelta(days=29)).isoformat()
    pop = {}
    for d, per in days.items():
        if d >= since:
            for n, v in per.items():
                pop[n] = pop.get(n, 0) + v
    return pop


def cmd_popular(everything=False):
    """アクセスログ (site.toml の access_log。nginx の combined 形式、先頭にホスト名が付いていてもよい) から、プロジェクトごと・日ごとの PV を数える。
    PV = /<name>/ より下のページ (/ か .html で終わる URL) が開かれた回数 (ボット・持ち主の回線は数えない。絵・CSS・ダウンロードと、ソースの個別のファイル・フォルダのページは PV に入れない)。
    残すのは数だけ (state/popularity.json)。アドレスは残さない。ふだんは新しいログ 3 つだけを読む (--all で残っているログを全部)"""
    import glob, gzip
    log = SITE.get('access_log')
    if not log:
        raise SystemExit('site.toml に access_log (アクセスログの場所) がありません。')
    files = sorted(glob.glob(log + '*'), key=os.path.getmtime, reverse=True)
    if not everything:
        files = files[:3]
    host = SITE_URL.split('//')[1].split('/')[0]
    mine = set(SITE.get('auto_approve') or [])
    names = set(projects())
    mon = {m: f'{i:02d}' for i, m in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(), 1)}
    seen = {}   # 日 → プロジェクト → PV
    for fn in files:
        with (gzip.open if fn.endswith('.gz') else open)(fn, 'rt', encoding='utf-8', errors='replace') as f:
            for line in f:
                if host not in line and line.count(' ', 0, line.find('[')) > 3:   # 先頭にホスト名が付く形で、よそのサイトの行
                    continue
                m = POP_LINE.match(line)
                if not m:
                    continue
                head = m.group(1).split()
                if len(head) == 4 and head[0] != host:
                    continue
                ip = head[-3] if len(head) >= 3 else ''
                name, rest, ua = m.group(5), m.group(6).split('?')[0], m.group(8)
                if name not in names or ip in mine or not ua or POP_BOT.search(ua) or not (rest == '' or rest.endswith(('/', '.html'))) or rest.startswith(POP_DEEP):
                    continue
                per = seen.setdefault(f'{m.group(4)}-{mon.get(m.group(3), "00")}-{m.group(2)}', {})
                per[name] = per.get(name, 0) + 1
    try:
        with open(POP_FILE, encoding='utf-8') as f:
            days = json.load(f)
    except (OSError, ValueError):
        days = {}
    for d, per in seen.items():
        old = days.setdefault(d, {})
        for n, v in per.items():
            old[n] = max(old.get(n, 0), v)   # 読んだログに 1 日ぶんが入りきっていないときに、数を減らさない
    for d in sorted(days)[:-120]:
        del days[d]
    os.makedirs(os.path.dirname(POP_FILE), exist_ok=True)
    write(POP_FILE, json.dumps(days, sort_keys=True))
    build_portal()
    pop = popularity()
    for n in sorted(pop, key=lambda n: -pop[n]):
        print(f'{pop[n]:7d}  {n}')


def build_portal():
    """一番上のページ: プロジェクトの一覧"""
    ps = listed()
    pop = popularity()
    rows = []
    body = side = ''
    feed = []
    per = []
    for p in ps:
        c = p.cfg
        av = f'<img src="{p.icon}" alt="">' if p.icon else f'<span class="av">{esc(c["title"][:1].upper())}</span>'
        owner = f'<span class="o">{esc(c["owner"])} / </span>' if shown_owner(c) else ''
        meta = []
        dl = os.path.join(p.root, 'releases', 'download')
        tags = [t for t in os.listdir(dl) if os.path.isdir(os.path.join(dl, t)) and os.listdir(os.path.join(dl, t))] if os.path.isdir(dl) else []
        if tags and os.path.exists(os.path.join(p.root, 'releases', 'index.html')):
            t = max(tags, key=vkey)
            meta.append(f'<a href="{p.url}releases/tag/{q(t)}/">{esc(t)}</a>')
        if c['license']:
            meta.append(esc(c['license']))
        commits = []
        try:
            with open(os.path.join(p.root, 'source', 'commits.json'), encoding='utf-8') as f:
                commits = json.load(f)
        except (OSError, ValueError):
            pass
        if commits:
            meta.append('更新 ' + when(commits[0][3], short=True))
        if p.has_site:
            meta.append(f'<a href="{p.url}">サイト</a>')
        if pop.get(p.name):
            meta.append(f'<span class="pv" title="過去 30 日のページの表示回数">{ICON_EYE}{pop[p.name]:,}</span>')
        feed += [(x[3], p, x) for x in commits]
        try:
            with open(os.path.join(p.root, 'source', 'activity.json'), encoding='utf-8') as f:
                per.append((p, json.load(f)))
        except (OSError, ValueError):
            pass
        side += f'<li><a href="{p.src}">{av}<span>{owner}{esc(c["repo"])}</span></a></li>\n'
        rows.append([pop.get(p.name, 0), commits[0][3] if commits else '', len(rows)])
        body += (f'<div class="repo-row" style="--p:\x00p{len(rows) - 1};--u:\x00u{len(rows) - 1}">{av}<div><a class="name" href="{p.src}">{owner}{esc(c["repo"])}</a>'
                 f'<p>{esc(c["title"])} — {esc(c["summary"] or c["description"])}</p><div class="meta">' + ''.join(f'<span>{m}</span>' for m in meta) + '</div></div></div>\n')
    # 並び順 (人気順・更新順) は、行ごとの順位を CSS の order に渡して、ラジオボタンと CSS だけで切り替える。人気を数えていなければ、設定の order の順
    for k, key in (('p', lambda r: (-r[0], r[2])), ('u', lambda r: r[1])):
        for rank, r in enumerate(sorted(rows, key=key, reverse=(k == 'u'))):
            body = body.replace(f'\x00{k}{r[2]}"', f'{rank}"').replace(f'\x00{k}{r[2]};', f'{rank};')
    feed.sort(key=lambda x: x[0], reverse=True)
    feed = ''.join(f'<li><a class="p" href="{p.src}commits.html">{esc(p.cfg["repo"])}</a><span class="s">{esc(x[1])}</span><span class="d">{esc(x[2])} · {when(x[3], short=True)}</span><code>{esc(x[0])}</code></li>\n'
                   for _, p, x in feed[:20])
    with open(os.path.join(HOME, 'portal.html'), encoding='utf-8') as f:
        tpl = f.read()
    icon = 'data:image/svg+xml,' + quote('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#1f2328"/><path d="M19.5 10.5 25 16l-5.5 5.5M12.5 10.5 7 16l5.5 5.5" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    write(os.path.join(WEBROOT, 'index.html'), redact(tpl.replace('{{projects}}', body).replace('{{sort}}', '人気順' if pop else '標準').replace('{{side}}', side).replace('{{feed}}', feed).replace('{{activity}}', activity_graph(per)).replace('{{script}}', REL_JS).replace('{{css}}', css_href()).replace('{{count}}', str(len(ps))).replace('{{footer}}', site_footer(ps)).replace('{{favicon}}', icon)))
    inject_footers(ps)
    publish_css()
    relabel(os.path.join(WEBROOT, 'index.html'))


HOOK = '#!/bin/sh\n# GitCodes: push されたらページを作り直す\nexec {exe} hook\n'


RESERVED = ('api', 'gitcodes.css', 'index.html', 'CLAUDE.md', 'AGENTS.md')


def cmd_init(name, quiet=False):
    if name in RESERVED:
        raise SystemExit(f'この名前は使えません: {name}')
    p = Project(name)
    bare = p.git.dir
    os.makedirs(STORE, exist_ok=True)
    if not os.path.isdir(bare):
        subprocess.run(['git', 'init', '-q', '--bare', bare], check=True, env=ENV)
    hook = os.path.join(bare, 'hooks', 'post-receive')
    os.makedirs(os.path.dirname(hook), exist_ok=True)
    with open(hook, 'w') as f:
        f.write(HOOK.format(exe=os.path.join(HOME, 'gitcodes.py')))
    os.chmod(hook, 0o755)
    os.makedirs(p.root, exist_ok=True)
    relabel(p.root)
    host = SITE.get('ssh', 'gitcodes')
    if quiet:
        return
    print(f'{name} を用意しました。プロジェクトのフォルダで:\n  git remote add gitcodes {host}:{bare}\n  git push gitcodes main      # 以後は push するたびに {SITE_URL}{name}/source/ が作り直されます\n仕組みの説明 (AI 向け): ssh {host} gitcodes guide')


def cmd_build(name):
    if Project(name).build():
        build_portal()


def cmd_api(a):
    """API の申請とトークン (持ち主がサーバーで使う)"""
    import api
    d = api.load_tokens()
    if a == ['requests'] or a == ['requests', '--all']:
        rows = [(i, r) for i, r in d.items() if len(a) == 2 or r['status'] == 'pending']
        for i, r in rows:
            print(f'{i}  {r["status"]:<9} {r["project"]:<20} {r["created"]}  {r.get("from", "")}  {r["note"]}')
        if not rows:
            print('承認待ちの申請はありません' if len(a) == 1 else '申請はありません')
        elif len(a) == 1:
            print('\n承認: gitcodes approve <id>   断る: gitcodes deny <id>')
    elif a[0] in ('approve', 'deny', 'revoke') and len(a) == 2:
        if a[1] not in d:
            raise SystemExit(f'その申請はありません: {a[1]}')
        r = d[a[1]]
        r['status'] = {'approve': 'approved', 'deny': 'denied', 'revoke': 'revoked'}[a[0]]
        api.save_tokens(d)
        if a[0] == 'approve':
            cmd_init(r['project'], quiet=True)
            print(f'{a[1]} を承認しました: このトークンで {r["project"]} に送れます ({SITE_URL}{r["project"]}/)')
        else:
            print(f'{a[1]}: {r["status"]}')
    elif a[0] == 'token' and len(a) == 2:   # 申請なしで、承認済みのトークンを出す
        cmd_init(a[1], quiet=True)
        rid, token = api.new_request(a[1], 'サーバーで発行', status='approved')
        print(f'プロジェクト {a[1]} のトークン (id {rid})。もう表示されないので、安全な場所に保存してください:\n{token}')
    else:
        raise SystemExit('gitcodes requests [--all] | approve <id> | deny <id> | revoke <id> | token <name>')


def main():
    os.umask(0o022)
    a = sys.argv[1:]
    if a[:1] == ['hook']:   # post-receive: いまのフォルダが push 先のリポジトリ
        sys.stdin.read()
        name = os.path.basename(os.path.abspath(os.environ.get('GIT_DIR', '.')))
        try:
            cmd_build(name[:-4] if name.endswith('.git') else name)
        except Exception as e:   # push 自体は済んでいる。ページだけ作れなかった
            print(f'gitcodes: ページを作れませんでした: {e}')
            sys.exit(1)
    elif a[:1] == ['init'] and len(a) == 2:
        cmd_init(a[1])
    elif a[:1] == ['build'] and len(a) == 2:
        cmd_build(a[1])
    elif a == ['build-all']:
        for n in projects():
            Project(n).build()
        build_portal()
    elif a == ['portal']:
        build_portal()
    elif a in (['popular'], ['popular', '--all']):
        cmd_popular(len(a) == 2)
    elif a == ['guide']:
        # サーバーごとの覚え書き (AGENTS.md。公開しない) があればそれを、無ければ公開している AI 向けの説明を出す
        guide = next(f for f in (os.path.join(HOME, n) for n in ('AGENTS.md', 'README-AI.md')) if os.path.exists(f))
        with open(guide, encoding='utf-8') as f:
            sys.stdout.write(f.read())
    elif a[:1] in (['requests'], ['approve'], ['deny'], ['revoke'], ['token']):
        cmd_api(a)
    elif a == ['list']:
        for n in projects():
            print(n)
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == '__main__':
    main()
