#!/usr/bin/env python3
"""GitCodes (git.satoru.net) — git push されたリポジトリから、GitHub 風のページを同じ形で作る。

  gitcodes setup            最初のセットアップの画面 (site.toml を作る。設定がまだ無いときは、どのコマンドでもこれが出る)
  gitcodes init <name>      プロジェクトを作る (push 先のリポジトリ <store>/<name>.git と、サイトのフォルダ)
  gitcodes build <name>     ページを作り直す (push すると post-receive フックがこれを呼ぶ)
  gitcodes build-all        全プロジェクトを作り直す (見た目を変えたあとなど)
  gitcodes portal           一番上のページ (プロジェクトの一覧) だけ作り直す
  gitcodes popular [--all]  アクセスログからプロジェクトごとの PV (ページの表示回数) を数え直して、一番上のページを作り直す (site.toml の access_log)
  gitcodes list             プロジェクトの一覧
  gitcodes private <name> [フォルダ]  そのフォルダ (かファイル) を公開しない (git には入れたまま)。フォルダを書かなければ、いまの設定を出す
  gitcodes public <name> <フォルダ>   公開にもどす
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

設定は、リポジトリの一番上の .gitcodes.toml と、サーバーの projects/<name>.toml (こちらが優先)。README.ja.md (英語は README.md) を参照。
"""
import fcntl, hashlib, html, json, os, re, shutil, subprocess, sys, time, tomllib, unicodedata
from urllib.parse import quote, unquote

HOME = os.path.dirname(os.path.realpath(__file__))
SITE_FILE = os.path.join(HOME, 'site.toml')


def setup():
    """最初のセットアップの画面。質問に答えると site.toml ができる。外に向けた受け口 (API・申請) は、ここで「はい」と答えない限りオフ"""
    if os.path.exists(SITE_FILE):
        raise SystemExit(f'すでに設定があります: {SITE_FILE}\n変えるときは、このファイルを直接書き換えてください (やり直すなら、消してから gitcodes setup)。')
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit('gitcodes: まだ設定 (site.toml) がありません。\n'
                         '  端末で gitcodes setup を実行すると、セットアップの画面が出ます (質問に答えると site.toml ができます)。\n'
                         '  手で書くなら: site.example.toml を site.toml にコピーして書き換えます。\n'
                         '  AI が入れるときは、先に README-AI.md の「入れる前に持ち主に質問すること」を持ち主に尋ねてください。')
    bar = '=' * 62

    def ask(q, default='', check=None, note=''):
        if note:
            print('    ' + note.replace('\n', '\n    '))
        while True:
            v = input(f'  {q}' + (f' [{default}]' if default else '') + ': ').strip() or default
            err = check(v) if check else ('' if v else '入力してください')
            if not err:
                print()
                return v
            print(f'    ! {err}')

    def yes(q, note=''):   # 既定は必ず「いいえ」
        return ask(q + ' (y/N)', 'N', lambda v: '' if v.lower() in ('y', 'yes', 'n', 'no') else 'y か n で答えてください', note).lower().startswith('y')

    print(f'\n{bar}\n  GitCodes のセットアップ\n{bar}\n'
          '  まだ設定がないので、最初の設定をします。質問に答えると site.toml ができます。\n'
          '  [ ] の中は既定の値です (Enter だけでそれになります)。Ctrl-C でいつでもやめられます (何も書きません)。\n'
          '  外に向けた受け口 (API・申請) は、ここで y と答えない限りオフのままです。\n')
    try:
        print('[1/3] サイト\n')
        url = ask('サイトの URL (例: https://git.example.com/)',
                  check=lambda v: '' if re.match(r'^https?://[^/\s]+(/\S*)?$', v) else 'http:// か https:// で始まる URL を書いてください').rstrip('/') + '/'
        host = url.split('//')[1].split('/')[0].split(':')[0]
        absdir = lambda v: '' if v.startswith('/') and v.rstrip('/') else '/ で始まるフォルダを書いてください'
        webroot = ask('公開するフォルダ', f'/var/www/{host}', absdir, 'Web サーバー (nginx など) が配るフォルダです。').rstrip('/')
        store = ask('push 先のリポジトリを置くフォルダ', '/srv/git', absdir, '全履歴とメールアドレスが入るので、公開するフォルダの外にします。').rstrip('/')
        if (store + '/').startswith(webroot + '/'):
            raise SystemExit('push 先のフォルダが、公開するフォルダの中にあります。別の場所にして、もう一度 gitcodes setup を実行してください。')
        owner = ask('持ち主の名前 (ページに出ます。メールアドレスは書かない)', check=lambda v: '' if v and '@' not in v else '名前を書いてください (メールアドレスは書かない)')
        ssh = ask('push に使う ssh の宛先の名前', 'gitcodes',
                  lambda v: '' if re.match(r'^[A-Za-z][A-Za-z0-9_-]*$', v) else '英数字の名前にしてください (アドレスそのものは書かない)',
                  '手元の ~/.ssh/config の Host 名です。ページや文書に出るので、サーバーのアドレスそのものは書きません。')
        issues = ask('不具合の報告先の URL (無ければ Enter)', check=lambda v: '' if not v or v.startswith('http') else 'URL を書くか、空のままにしてください')

        print('[2/3] 外に向けた受け口 (どれも既定はオフ)\n')
        api = yes('API を使いますか',
                  'API を使うと、ssh を使わずに、トークンを持つ人がソース・リリース・サイトを送れるようになります。\n'
                  '使わないなら、外に開くのは静的なページと git clone だけです (あとから site.toml で変えられます)。')
        req = api and yes('知らない人からの申請を受け付けますか',
                          '受け付けると、だれでも「プロジェクトを置きたい」という申請を送れるようになります (公開されるのは、あなたが承認したものだけ)。\n'
                          '受け付けないなら、プロジェクトを足せるのは、このサーバーで gitcodes init / gitcodes token を実行できる人だけです。')

        print('[3/3] 確かめる\n')
        for k, v in (('サイトの URL', url), ('公開するフォルダ', webroot), ('push 先のフォルダ', store), ('持ち主', owner), ('ssh の宛先', ssh),
                     ('不具合の報告先', issues or '(なし)'), ('API', '使う' if api else '使わない'),
                     ('申請', '受け付ける' if req else '受け付けない'), ('自動承認', 'なし')):
            print(f'    {k:　<10} {v}')
        print()
        if not ask('この内容で site.toml を作りますか (Y/n)', 'Y', lambda v: '' if v.lower() in ('y', 'yes', 'n', 'no') else 'y か n で答えてください').lower().startswith('y'):
            raise SystemExit('やめました (何も書いていません)。')
    except (KeyboardInterrupt, EOFError):
        raise SystemExit('\nやめました (何も書いていません)。')

    q = lambda v: json.dumps(v, ensure_ascii=False)
    text = f"""# GitCodes 全体の設定 (gitcodes setup が作った)。公開しない。項目の説明と、ほかに書けるもの ([redact]・[groups]・[footer]) は site.example.toml を参照
url = {q(url)}
webroot = {q(webroot)}        # 公開するフォルダ
store = {q(store)}          # push 先のリポジトリ (公開しない)
ssh = {q(ssh)}            # push に使う ssh の宛先 (手元の ~/.ssh/config の Host 名)
owner = {q(owner)}          # 既定の持ち主の名前
issues = {q(issues)}         # 既定の Issues の行き先

# ---- 外に向けた受け口。使うものだけ、自分でオンにする ----
api = {'true' if api else 'false'}                 # API (api.py) を動かすか
requests = {q('open' if req else 'closed')}       # API の申請を受け付けるか ("open" / "closed")
auto_approve = []           # このアドレスからの申請を自動で承認する。空のままが安全

# 公開するものから伏せる文字列 = 置き換え (サーバーのアドレスなど)
[redact]
"""
    fd = os.open(SITE_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    made = []
    for d in (webroot, store):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError as e:
            made.append(f'  ! フォルダを作れませんでした ({d}): {e.strerror}。作ってから先へ進んでください。')
    cmd = 'gitcodes' if shutil.which('gitcodes') else os.path.join(HOME, 'gitcodes.py')
    print(f'\n{bar}\n  できました: {SITE_FILE}\n{bar}')
    print('\n'.join(made + [
        '  次にすること:',
        f'   1. Web サーバーで {webroot} を配る (例: {os.path.join(HOME, "examples/nginx.conf")})',
        f'   2. プロジェクトを作る:  {cmd} init <name>   → 手元から git push',
        '   3. サーバーのアドレスを伏せるなら、site.toml の [redact] に書く'] + ([
        '   4. API を動かす: examples/gitcodes-api.service を systemd に入れ、nginx.conf の /api/ の部分の # を外す',
        '      ' + ('申請は gitcodes requests で見て、gitcodes approve <id> で承認する' if req else 'トークンは gitcodes token <name> で出す')] if api else [
        '  API と申請はオフです。使うときは、site.toml の api・requests を書き換えます。']) + ['']))


if not os.path.exists(SITE_FILE):   # 初めて動かしたとき: セットアップの画面を出す (端末でなければ、やり方を伝えて止まる)
    if __name__ != '__main__':      # api.py などから読まれたとき (サービスが再起動を繰り返さないよう、正常終了にする)
        print('gitcodes: まだ設定 (site.toml) がありません。端末で gitcodes setup を実行してください', file=sys.stderr)
        sys.exit(0)
    if sys.argv[1:2] == ['hook']:
        sys.stdin.read()
    setup()
    sys.exit(0)
with open(SITE_FILE, 'rb') as _f:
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
# 配布ファイル (releases/download/) はページに直接リンクを置かない (Google にマルウェアの配布と見られて ban されるのを避ける。持ち主の指示)。
# href はリリースのページにして、押したときに JS で URL を組み立てる (プロジェクトのサイトのダウンロードボタンと同じやり方)
# 押すとまず確認の画面 (ファイル名・大きさ) を出す。ボット対策に、ロゴ (プロジェクトのアイコン) を真ん中の円にちょうどはめたら
# はじめて落とす (持ち主の指示)。人の操作 (isTrusted) だけを受け付ける。キーボードでは → ← キーで動かせる。
# GitCodes のページ (page()) と、プロジェクトのサイトのページ (共通フッター) の両方で使う。サイトの CSS に左右されないよう、見た目はこの中だけで完結させる。
# サイトのページの書き方 (href がリリースのページ + data-dl="latest/download/名前" + data-q。拡張子は .dmg) も受け付ける。
DLG_CSS = ('.gcdl{--b:#fff;--f:#1f2328;--m:#59636e;--l:#d1d9e0;--s:#f6f8fa;--g:#1f883d;--tk:#e4e7eb;--ck:rgba(0,0,0,.07);box-sizing:border-box;border:1px solid var(--l);border-radius:12px;'
           'background:var(--b);color:var(--f);padding:20px 22px;width:min(420px,calc(100vw - 32px));max-width:none;box-shadow:0 8px 32px rgba(0,0,0,.25);'
           'font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","Hiragino Sans","Hiragino Kaku Gothic ProN",Meiryo,sans-serif;text-align:left;letter-spacing:normal}'
           '.gcdl::backdrop{background:rgba(0,0,0,.45)}.gcdl[open]{animation:gcdl-in .45s cubic-bezier(.2,.8,.25,1)}.gcdl[open]::backdrop{animation:gcdl-bg .45s ease-out}@keyframes gcdl-in{from{opacity:0;transform:translateY(18px) scale(.96)}to{opacity:1;transform:none}}@keyframes gcdl-bg{from{opacity:0}to{opacity:1}}@media (prefers-reduced-motion:reduce){.gcdl[open],.gcdl[open]::backdrop{animation:none}}.gcdl *{box-sizing:border-box}'
           '.gcdl h2{font-size:1.1rem;line-height:1.4;margin:0 0 8px;padding:0;border:0;color:inherit;font-weight:700;background:none}'
           '.gcdl p{margin:0 0 12px;padding:0;color:inherit;font-size:inherit}'
           '.gcdl-t{display:flex;align-items:center;gap:10px;margin:0 0 10px}.gcdl .gcdl-t h2{margin:0}.gcdl-i{flex:none;width:38px;height:38px;border-radius:50%;background:var(--g);color:#fff;display:flex;align-items:center;justify-content:center}'
           '.gcdl .gcdl-f{display:flex;align-items:center;gap:12px;background:var(--s);border:1px solid var(--l);border-radius:8px;padding:12px 16px;margin:0 0 14px}.gcdl-f>svg{flex:none;color:var(--m)}.gcdl .gcdl-f p{margin:0;word-break:break-all;line-height:1.5}.gcdl-f b{display:block}.gcdl-f span{color:var(--m);font-size:.85rem}'
           '.gcdl .gcdl-h{display:flex;gap:8px;align-items:flex-start;font-size:.85rem;color:var(--m);margin:0 0 6px}.gcdl-h svg{flex:none;color:var(--g);margin-top:1px}'
           '.gcdl-a{position:absolute;left:0;width:0;top:0;bottom:0;overflow:hidden;display:flex;align-items:center;justify-content:center;gap:2px;color:var(--g);pointer-events:none;transition:opacity .2s}.gcdl-a svg{animation:gcdl-go 1.2s infinite;opacity:.2}.gcdl-a svg:nth-child(2){animation-delay:.2s}.gcdl-a svg:nth-child(3){animation-delay:.4s}@keyframes gcdl-go{0%,100%{opacity:.2}40%{opacity:1}}.gcdl-a.hide,.gcdl-s.near .gcdl-a{opacity:0}.gcdl-a.back{transform:scaleX(-1)}'
           '.gcdl-ok svg{vertical-align:-2px;margin-right:3px}'
           '.gcdl-e{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;gap:4px;transition:transform .2s}.gcdl-e i{position:relative;display:block;width:12px;height:15px;border-radius:50%;background:#fff;border:1.5px solid var(--m);overflow:hidden;animation:gcdl-blink 4.5s infinite;transform-origin:50% 50%;transition:border-color .15s}.gcdl-e b{position:absolute;left:50%;top:50%;width:6px;height:7px;margin:-3.5px 0 0 -3px;border-radius:50%;background:#1f2328;transition:transform .08s linear}.gcdl-e b:after{content:"";position:absolute;left:1px;top:1px;width:2px;height:2px;border-radius:50%;background:#fff}@keyframes gcdl-blink{0%,92%,100%{transform:scaleY(1)}95%{transform:scaleY(.1)}}.gcdl-s.near .gcdl-e{transform:scale(1.15)}.gcdl-s.near .gcdl-e i{border-color:var(--g)}'
           '.gcdl .gcdl-r{position:absolute;top:30px;left:4px;display:block;width:11px;height:6px;margin:0;border-radius:50%;background:#ff5c85;filter:blur(1px);opacity:var(--bl,0);pointer-events:none}.gcdl .gcdl-r.r{left:auto;right:4px}'
           '.gcdl-s.near .gcdl-e{animation:gcdl-shy .5s ease-in-out infinite alternate}@keyframes gcdl-shy{from{transform:scale(1.15) rotate(-6deg)}to{transform:scale(1.15) rotate(6deg)}}@media (prefers-reduced-motion:reduce){.gcdl-s.near .gcdl-e{animation:none}}'
           '.gcdl-s{position:relative;height:56px;margin-top:34px;border-radius:28px;border:1px solid var(--l);background-color:var(--tk);background-image:conic-gradient(var(--ck) 25%,transparent 0 50%,var(--ck) 0 75%,transparent 0);background-size:14px 14px;box-shadow:inset 0 2px 5px rgba(0,0,0,.18);user-select:none;-webkit-user-select:none;touch-action:none}'
           '.gcdl-o{position:absolute;left:50%;top:50%;width:48px;height:48px;margin:-24px 0 0 -24px;border-radius:50%;border:2px dashed var(--m);background:var(--b);box-shadow:0 0 0 4px var(--b),inset 0 0 0 30px rgba(255,92,133,calc(var(--bl,0)*.16));transition:border-color .15s,background .15s}'
           '.gcdl-s.near .gcdl-o{border-color:var(--g)}.gcdl-s.done .gcdl-o{border-style:solid;border-color:var(--g);background:rgba(31,136,61,.25)}'
           '.gcdl-k{position:absolute;left:3px;top:3px;z-index:1;width:48px;height:48px;border-radius:50%;background:var(--b);border:1px solid var(--l);'
           'box-shadow:0 1px 4px rgba(0,0,0,.25);display:flex;align-items:center;justify-content:center;cursor:grab;touch-action:none;font-size:22px;color:var(--g)}'
           '.gcdl-ok{position:absolute;left:50%;bottom:100%;margin-bottom:6px;transform:translateX(-50%) scale(.6);opacity:0;pointer-events:none;background:var(--g);color:#fff;font:700 15px/1 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-style:normal;letter-spacing:.05em;padding:6px 12px;border-radius:12px;box-shadow:0 2px 6px rgba(0,0,0,.25);transition:opacity .15s,transform .15s;white-space:nowrap}.gcdl-ok:after{content:"";position:absolute;left:50%;top:100%;margin-left:-5px;border:5px solid transparent;border-top-color:var(--g)}.gcdl-s.near .gcdl-ok,.gcdl-s.done .gcdl-ok{opacity:1;transform:translateX(-50%) scale(1)}.gcdl-s.near .gcdl-k{border-color:var(--g);box-shadow:0 0 0 3px rgba(31,136,61,.35)}'
           '.gcdl-k:active{cursor:grabbing}.gcdl-k:focus-visible{outline:2px solid #0969da;outline-offset:2px}'
           '.gcdl-k img{width:30px;height:30px;border-radius:6px;pointer-events:none;margin:0;padding:0;border:0;max-width:none}'
           '.gcdl .gcdl-b{display:flex;justify-content:flex-end;margin:14px 0 0}'
           '.gcdl-c{font:inherit;font-size:.9rem;border:1px solid var(--l);background:var(--s);color:var(--f);border-radius:6px;padding:5px 14px;cursor:pointer;margin:0}')
DLG_DARK = '@media (prefers-color-scheme:dark){.gcdl{--b:#151b23;--f:#e6edf3;--m:#9198a1;--l:#3d444d;--s:#0d1117;--g:#2ea043;--tk:#0a0d12;--ck:rgba(255,255,255,.06)}}'
DLG_JS = r"""(function(){if(window.gcdl)return;window.gcdl=1;var dg,url,kn,tr,x=0,sx=0,drag=false,T=0,ok=false;
function mx(){return tr.clientWidth-kn.offsetWidth-6}
function put(v,an){x=Math.max(0,Math.min(v,mx()));kn.style.transition=an?'transform .2s':'none';kn.style.transform='translateX('+x+'px)';
T=(tr.clientWidth-kn.offsetWidth)/2-3;tr.classList.toggle('near',Math.abs(x-T)<=10);tr.classList.toggle('moved',x>8);var d=x-T,px=Math.max(-3.5,Math.min(3.5,d/20)),py=Math.abs(d)<10?0:1,c=T>0?Math.max(0,1-Math.abs(d)/T):0;tr.style.setProperty('--bl',(c*c).toFixed(2));if(Math.abs(d)<=10&&!ok){px=d<0?2.5:-2.5;py=2.5}dg.querySelectorAll('.gcdl-e b').forEach(function(b){b.style.transform='translate('+px+'px,'+py+'px)'});var w=tr.clientWidth,kw=kn.offsetWidth,ar=tr.querySelector('.gcdl-a'),l,r;if(x<T){l=3+x+kw+6;r=w/2-30}else{l=w/2+30;r=3+x-6}ar.style.left=l+'px';ar.style.width=Math.max(0,r-l)+'px';ar.classList.toggle('back',x>T);ar.classList.toggle('hide',r-l<34)}
function end(){if(!ok&&Math.abs(x-T)<=10){ok=true;put(T,true);tr.classList.add('done');setTimeout(function(){dg.close('ok')},350)}else if(!ok)put(0,true)}
var EN=/^en/i.test(document.documentElement.lang||''),L=EN?['Confirm download','The following file will be downloaded.','To protect against bots, drag the logo into the circle in the middle and let go when OK appears. The download will then start.','Drag the logo into the circle','Cancel','Download ',' ?']:['ダウンロードの確認','次のファイルをダウンロードします。','ボット対策のため、ロゴを真ん中の円にはめて (OK が出たら) 指をはなすと、ダウンロードが始まります。','ロゴを真ん中の円へ','キャンセル','',' をダウンロードしますか?'];
function ic(d,z){return '<svg viewBox="0 0 16 16" width="'+z+'" height="'+z+'" fill="currentColor" aria-hidden="true"><path d="'+d+'"/></svg>'}
var P_DL='M2.75 14A1.75 1.75 0 0 1 1 12.25v-2.5a.75.75 0 0 1 1.5 0v2.5c0 .138.112.25.25.25h10.5a.25.25 0 0 0 .25-.25v-2.5a.75.75 0 0 1 1.5 0v2.5A1.75 1.75 0 0 1 13.25 14ZM7.25 7.689V2a.75.75 0 0 1 1.5 0v5.689l1.97-1.969a.749.749 0 1 1 1.06 1.06l-3.25 3.25a.749.749 0 0 1-1.06 0L4.22 6.78a.749.749 0 1 1 1.06-1.06l1.97 1.969Z',
P_FILE='M2 1.75C2 .784 2.784 0 3.75 0h6.586c.464 0 .909.184 1.237.513l2.914 2.914c.329.328.513.773.513 1.237v9.586A1.75 1.75 0 0 1 13.25 16h-9.5A1.75 1.75 0 0 1 2 14.25Zm1.75-.25a.25.25 0 0 0-.25.25v12.5c0 .138.112.25.25.25h9.5a.25.25 0 0 0 .25-.25V6h-2.75A1.75 1.75 0 0 1 9 4.25V1.5Zm6.75.062V4.25c0 .138.112.25.25.25h2.688l-.011-.013-2.914-2.914-.013-.011Z',
P_SH='M8.533.133a1.75 1.75 0 0 0-1.066 0l-5.25 1.68A1.75 1.75 0 0 0 1 3.48V7c0 1.566.32 3.182 1.303 4.682.983 1.498 2.585 2.813 5.032 3.855a1.697 1.697 0 0 0 1.33 0c2.447-1.042 4.049-2.357 5.032-3.855C14.68 10.182 15 8.566 15 7V3.48a1.755 1.755 0 0 0-1.217-1.667Zm-.61 1.429a.25.25 0 0 1 .153 0l5.25 1.68a.25.25 0 0 1 .174.238V7c0 1.358-.275 2.666-1.057 3.86-.784 1.194-2.121 2.34-4.366 3.297a.196.196 0 0 1-.154 0c-2.245-.956-3.582-2.103-4.366-3.297C2.775 9.666 2.5 8.358 2.5 7V3.48a.251.251 0 0 1 .174-.237l5.25-1.68ZM11.28 6.28l-3.5 3.5a.75.75 0 0 1-1.06 0l-1.5-1.5a.749.749 0 0 1 1.06-1.06l.97.97 2.97-2.97a.751.751 0 0 1 1.06 1.06Z',
P_OK='M13.78 4.22a.75.75 0 0 1 0 1.06l-7.25 7.25a.75.75 0 0 1-1.06 0L2.22 9.28a.751.751 0 0 1 .018-1.042.751.751 0 0 1 1.042-.018L6 10.94l6.72-6.72a.75.75 0 0 1 1.06 0Z',
P_GO='M6.22 3.22a.75.75 0 0 1 1.06 0l4.25 4.25a.75.75 0 0 1 0 1.06l-4.25 4.25a.751.751 0 0 1-1.042-.018.751.751 0 0 1-.018-1.042L9.94 8 6.22 4.28a.75.75 0 0 1 0-1.06Z';
function mk(){dg=document.createElement('dialog');dg.className='gcdl';
dg.innerHTML='<form method="dialog"><div class="gcdl-t"><span class="gcdl-i">'+ic(P_DL,22)+'</span><h2>'+L[0]+'</h2></div><p>'+L[1]+'</p>'
+'<div class="gcdl-f">'+ic(P_FILE,28)+'<p><b></b><span></span></p></div><p class="gcdl-h">'+ic(P_SH,18)+'<span>'+L[2]+'</span></p>'
+'<div class="gcdl-s"><span class="gcdl-a">'+ic(P_GO,16)+ic(P_GO,16)+ic(P_GO,16)+'</span><span class="gcdl-o"><span class="gcdl-e"><i><b></b></i><i><b></b></i><em class="gcdl-r"></em><em class="gcdl-r r"></em></span></span><span class="gcdl-k" tabindex="0" role="slider" aria-label="'+L[3]+'"><i class="gcdl-ok">'+ic(P_OK,14)+'OK</i></span></div>'
+'<p class="gcdl-b"><button class="gcdl-c" value="no">'+L[4]+'</button></p></form>';
document.body.appendChild(dg);tr=dg.querySelector('.gcdl-s');kn=dg.querySelector('.gcdl-k');
if(ICON){var im=document.createElement('img');im.src=ICON;im.alt='';im.draggable=false;kn.appendChild(im)}else kn.appendChild(document.createTextNode('↓'));
kn.addEventListener('pointerdown',function(e){if(!e.isTrusted||ok)return;drag=true;sx=e.clientX-x;kn.setPointerCapture(e.pointerId);e.preventDefault()});
kn.addEventListener('pointermove',function(e){if(drag&&e.isTrusted)put(e.clientX-sx)});
kn.addEventListener('pointerup',function(){if(!drag)return;drag=false;end()});
kn.addEventListener('pointercancel',function(){drag=false;put(0,true)});
kn.addEventListener('keydown',function(e){if(!e.isTrusted||ok)return;var st=T/4;
if(e.key==='ArrowRight'){e.preventDefault();put(x+st,true)}else if(e.key==='ArrowLeft'){e.preventDefault();put(x-st,true)}
else if(e.key==='Enter'||e.key===' '){e.preventDefault();end()}});
dg.addEventListener('close',function(){if(dg.returnValue==='ok')location.href=url});
dg.addEventListener('click',function(e){if(e.target===dg)dg.close('no')})}
window.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[data-dl]');if(!a)return;
e.preventDefault();e.stopPropagation();var y=a.getAttribute('data-x'),d=a.getAttribute('data-dl'),nm=a.getAttribute('data-name'),sz=a.getAttribute('data-size');
if(y!==null)url=d+(y?'.'+y:'');else url=a.href+d+'.d'+'mg'+(a.getAttribute('data-q')||'');
if(!nm)nm=decodeURIComponent(url.split('?')[0].split('/').pop());
if(!window.HTMLDialogElement){if(confirm(L[5]+nm+L[6]))location.href=url;return}
if(!dg)mk();dg.querySelector('.gcdl-f b').textContent=nm;var se=dg.querySelector('.gcdl-f p span');se.textContent=sz||'';
if(!sz&&window.fetch)fetch(url,{method:'HEAD'}).then(function(r){var n=+r.headers.get('content-length');if(r.ok&&n)se.textContent=(n/1048576).toFixed(1)+' MB'}).catch(function(){});
ok=false;dg.returnValue='';tr.classList.remove('done','near','moved');dg.showModal();put(0);kn.focus()},true)})()"""


def dl_ui(icon, dark=True):
    """ダウンロードの確認の画面 (CSS と JS)。data-dl のリンクがあるページに付ける"""
    return f'<style>{DLG_CSS}{DLG_DARK if dark else ""}</style><script>var ICON={json.dumps(icon or "")};{DLG_JS}</script>'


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


def glob_re(pat):
    """フォルダ・ファイルの書き方 (リポジトリの一番上から。* は 1 つの名前の中、** は何階層でも) を正規表現に"""
    segs = [x for x in unicodedata.normalize('NFC', pat).strip().split('/') if x not in ('', '.')]
    if not segs or '..' in segs:
        raise RuntimeError(f'private / public に書けないパスです: {pat!r}')
    out = ''
    for i, x in enumerate(segs):
        last = i == len(segs) - 1
        if x == '**':
            out += '.+' if last else '(?:[^/]+/)*'
        else:
            out += ''.join('[^/]*' if c == '*' else '[^/]' if c == '?' else re.escape(c) for c in x) + ('' if last else '/')
    return re.compile(out, re.S)


class Rules:
    """公開しないフォルダ (private) と、その中で公開するもの (public)。いちばん深い所の設定が勝つ。
    同じ深さなら、* を使わずに書いたほうが勝ち、それも同じなら公開しない"""
    def __init__(self, private, public):
        for k, v in (('private', private), ('public', public)):
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise RuntimeError(f'{k} は ["フォルダ", …] の形で書いてください')
        self.private = private
        wild = lambda x: '*' in x or '?' in x
        # (当たったら隠すか, 正規表現) を、勝つ順に
        self.order = [[(hide, glob_re(x)) for x in v if wild(x) == w] for w in (False, True) for hide, v in ((True, private), (False, public))]

    def hides(self, path):
        if not self.private:
            return False
        parts = unicodedata.normalize('NFC', path).split('/')
        for i in range(len(parts), 0, -1):
            p = '/'.join(parts[:i])
            for group in self.order:
                for hide, x in group:
                    if x.fullmatch(p):
                        return hide
        return False


class History:
    """コミットの情報 (ページに出す分だけ)。hides(path) が真のファイルだけのコミットは、件名も出さない"""
    def __init__(self, git, ref, hides=None):
        if hides:
            return self.filtered(git, ref, hides)
        h, s, t = git('log', '-1', '--format=%h%x00%s%x00%ct', ref).rstrip('\n').split('\x00')
        self.head = (h, s, minute(t))
        self.count = int(git('rev-list', '--count', ref).strip())
        self.last = self.last_commits(git, ref)
        self.commits = []   # (短いハッシュ, 件名, 名前, 日時)
        for line in git('log', '-300', '--format=%h%x00%s%x00%an%x00%ct', ref).split('\n'):
            if line:
                h, s, a, t = line.split('\x00')
                self.commits.append((h, s, a, time.strftime('%Y-%m-%d %H:%M', time.localtime(int(t)))))

    @staticmethod
    def last_commits(git, ref):
        """各ファイル・フォルダの最後のコミット。git log -- <path> (GitHub の一覧) と同じ数え方で、
        合流 (マージ) では、中身が同じ親のほうだけをたどる。履歴ごと取りこんだソースは、元の作者のコミットが出る"""
        def up(names):   # ファイルと、それが入っているフォルダ
            r = set()
            for p in names:
                while p and p not in r:
                    r.add(p)
                    p = p.rpartition('/')[0]
            return r
        last, todo = {}, {}
        recs = []
        for rec in git('log', '--topo-order', '-z', '--format=%x01%H%x02%T%x02%P%x02%h%x02%s%x02%ct%x02', '--name-only', ref).split('\x01')[1:]:
            full, tree, ps, h, s, t, names = rec.split('\x02', 6)
            recs.append((full, tree, ps.split(), (h, s, minute(t)), [x for x in names.replace('\n', '\0', 1).split('\0') if x]))
        trees = {r[0]: r[1] for r in recs}
        todo[recs[0][0]] = up(x for x in git('ls-tree', '-r', '-z', '--name-only', ref).split('\0') if x)
        for full, tree, ps, cur, names in recs:
            left = todo.pop(full, None)
            if not left:
                continue
            for p in ps:
                if len(ps) > 1:
                    if p not in trees:
                        continue
                    names = [x for x in git('diff-tree', '-r', '-z', '--name-only', trees[p], tree).split('\0') if x]
                changed = up(names) & left
                left -= changed
                if left and p in trees:
                    if len(left) > len(todo.get(p, ())):
                        left |= todo.get(p, set())
                        todo[p] = left
                    else:
                        todo[p] |= left
                left = changed
            for p in left:
                last[p] = cur
        return last

    def filtered(self, git, ref, hides):
        self.last, self.commits, self.count, self.head = {}, [], 0, None
        for rec in git('log', '-m', '--first-parent', '-z', '--format=%x01%h%x02%s%x02%an%x02%ct%x02', '--name-only', ref).split('\x01')[1:]:
            h, s, a, t, names = rec.split('\x02', 4)
            names = [x for x in names.replace('\n', '\0', 1).split('\0') if x]
            shown = [x for x in names if not hides(x)]
            if names and not shown:
                continue
            cur = (h, s, minute(t))
            self.head = self.head or cur
            self.count += 1
            for p in shown:
                parts = p.split('/')
                for i in range(1, len(parts) + 1):
                    self.last.setdefault('/'.join(parts[:i]), cur)
            if len(self.commits) < 300:
                self.commits.append((h, s, a, time.strftime('%Y-%m-%d %H:%M', time.localtime(int(t)))))
        self.head = self.head or ('', '', '')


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
        self.rules = []   # 公開しないフォルダの設定 (サーバー側・リポジトリ側)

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
                if re.search(r'^\s*["\']?private\b', g('show', f'{want}:.gitcodes.toml'), re.M):   # 読めないまま作ると、公開しないはずのものが出てしまう
                    raise RuntimeError(f'.gitcodes.toml が読めません ({e})。private の設定があるので、ページは前のままにします')
                print(f'gitcodes: .gitcodes.toml が読めません ({e})。無視します')
        for src in (repo_cfg, server):
            for k, v in src.items():
                if k == 'releases':
                    cfg['releases'] = {**cfg['releases'], **v}
                else:
                    cfg[k] = v
        cfg['branch'] = want
        self.cfg = cfg
        # 公開しないフォルダ: サーバー側とリポジトリ側の両方を合わせる。サーバー側で決めたものは、リポジトリ側からは公開にできない
        pub = server.get('public', [])
        self.rules = [Rules(server.get('private', []), pub), Rules(repo_cfg.get('private', []), repo_cfg.get('public', []) + pub)]
        return True

    @property
    def has_private(self):
        return any(x.private for x in self.rules)

    def hides(self, path):
        return any(x.hides(path) for x in self.rules)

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
        # 外の URL (X など) のときも、いきなり飛ばさずに Issues のページ (一言添えて、そこからリンク) を出す (持ち主の指示)
        return self.url + 'issues/' if self.cfg.get('issues') else ''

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
        body = self.hide_downloads(body)
        if tab != 'issues':
            body = self.retarget_issues(body)
        return redact(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · GitCodes</title><link rel="stylesheet" href="{css_href()}"><link rel="icon" href="{icon or GC_ICON}"></head><body>
{topbar(project=self.name)}
<header class="top"><div class="wrap">
<div class="repo">{f'<img src="{icon}" alt="">' if icon else ''}{owner}<a href="{self.src}"><b>{esc(c["repo"])}</b></a><span class="badge">Public</span></div>
{f'<p class="desc">{esc(c["description"])}</p>' if c['description'] else ''}
<nav class="tabs">{tabs}</nav>
</div></header><main><div class="wrap">{body}</div></main>
<footer class="gcfoot"><div class="wrap">{PAGE_FOOT}</div></footer>{REL_JS if '<time ' in body else ''}{dl_ui(self.icon) if ' data-dl=' in body else ''}</body></html>''')

    def retarget_issues(self, s):
        """Issues の送り先 (X など) へいきなり飛ぶリンクを、一言添えた Issues のページ (/<name>/issues/) へ向ける (持ち主の指示)。
        リンクの文字が送り先そのもの (X・@名前) を言っているもの (例: 「X (@satorunet)」「Feedback on X」) はそのまま"""
        v = self.cfg.get('issues') or ''
        to = SITE.get('issues', '') if v == 'page' else v
        if not v or not to:
            return s
        page = self.url + 'issues/'
        handle = to.rstrip('/').rsplit('/', 1)[-1] if re.match(r'https?://(?:www\.)?(?:x|twitter)\.com/', to) else ''
        alts = {to, to.rstrip('/'), to.rstrip('/') + '/'}

        def rep(m):
            pre, href, post, inner = m.group(1), m.group(2), m.group(3), m.group(4)
            if html.unescape(href) not in alts:
                return m.group(0)
            text = re.sub(r'<[^>]+>', '', inner)
            if re.search(r'@|\bX\b|Twitter|https?://', text) or (handle and handle.lower() in text.lower()):   # 送り先そのもの・名前を出しているリンク
                return m.group(0)
            strip = lambda a: re.sub(r'\s(target|rel)="[^"]*"', '', a)
            return f'<a{strip(pre)}href="{page}"{strip(post)}>{inner}</a>'
        return re.sub(r'<a(\s[^>]*?)href="([^"]*)"([^>]*)>(.*?)</a>', rep, s, flags=re.S)

    def hide_downloads(self, body):
        """配布ファイルとソースの ZIP への直リンク (href=".../releases/(latest/)download/..."・".../source/<repo>-<branch>.zip") を、リリースのページへのリンク + data-dl に置き換える"""
        def rep(m):
            latest, path = m.group(1), m.group(2)
            stem, dot, ext = path.rpartition('.')
            if not dot or '/' in ext:
                stem, ext = path, ''
            if latest:
                to = f'{self.url}releases/'
            else:
                to = f'{self.url}releases/tag/{path.split("/")[0]}/'
            f = os.path.join(self.root, 'releases', (latest or '') + 'download', *[unquote(x) for x in path.split('/')])
            size = f' data-size="{size_mb(os.path.getsize(f))}"' if os.path.isfile(f) else ''
            return (f'href="{to}" data-dl="{self.url}releases/{latest or ""}download/{stem}" data-x="{ext}"'
                    f' data-name="{esc(unquote(path.split("/")[-1]))}"{size}')
        pre = '(?:' + re.escape(SITE_URL.rstrip('/')) + ')?' + re.escape(self.url)
        body = re.sub(r'href="' + pre + r'releases/(latest/)?download/([^"]+)"', rep, body)
        # ソースの ZIP も同じ (href はソースのページ)
        z = q(self.zip_name)
        zf = getattr(self, 'zsize', None) or (os.path.getsize(os.path.join(self.root, 'source', self.zip_name)) if os.path.isfile(os.path.join(self.root, 'source', self.zip_name)) else 0)
        zs = f' data-size="{size_mb(zf)}"' if zf else ''
        return re.sub(r'href="' + pre + r'source/' + re.escape(z) + '"',
                      lambda m: f'href="{self.src}" data-dl="{self.src}{z[:-4]}" data-x="zip" data-name="{esc(self.zip_name)}"{zs}', body)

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
            p = re.sub(r'(?<!["=>])https?://(?:(?!&(?:lt|gt|quot|#x27);)[A-Za-z0-9\-._~:/?#\[\]@!$&()+,;=%])+', lambda m: self.autolink(m.group(0), here), p)
            parts[i] = p
        s = ''.join(parts)
        return re.sub(r'\x02(\d+)\x03', lambda m: '<code>' + esc(codes[int(m.group(1))]) + '</code>', s)

    def autolink(self, u, here):
        """むき出しの URL をリンクにする (u は esc 済み)。URL は ASCII の文字だけで、< > " ' の手前で止まる
        (すぐ後ろに日本語が続いても巻き込まない)。最後の句読点と、対応する ( の無い ) はリンクの後ろに戻す"""
        tail = ''
        while True:
            if u[-1] in '.,:;!?' and not u.endswith('&amp;'):
                u, tail = u[:-1], u[-1] + tail
            elif u.endswith(')') and u.count(')') > u.count('('):
                u, tail = u[:-1], ')' + tail
            else:
                break
        return f'<a href="{esc(self.fix_link(html.unescape(u), here))}">{u}</a>{tail}'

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
        self.hist = History(g, self.branch, self.hides if self.has_private else None)
        self.files, self.dirs, self.hidden = {}, {'': set()}, []
        for line in g('ls-tree', '-r', '-z', '--full-tree', self.branch).split('\0'):
            if not line:
                continue
            meta, path = line.split('\t', 1)
            mode, typ, sha = meta.split()
            if self.hides(path):
                self.hidden.append(path)
                continue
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
        if self.has_private:
            # 履歴とタグには前の中身が残っているので、公開するのはいつも「いまの公開するものだけ」の 1 コミット
            self.clone_mode = 'snapshot'
            if self.hidden:
                index = os.path.join(STORE, self.name + '.index')
                env = dict(ENV, GIT_INDEX_FILE=index)
                g('read-tree', self.branch, env=env)
                zero = '0' * len(self.tree)
                subprocess.run(['git', '--git-dir', g.dir, 'update-index', '-z', '--index-info'], input=''.join(f'0 {zero}\t{x}\0' for x in self.hidden).encode(),
                               capture_output=True, check=True, env=env)
                self.tree = g('write-tree', env=env).strip()
                os.remove(index)
            left = [x for x in g('ls-tree', '-r', '-z', '--name-only', self.tree).split('\0') if x]
            if set(left) != set(self.files):   # 念のため: 公開するものと 1 つでも違えば作らない
                raise RuntimeError('公開しないフォルダを取り除けませんでした。ページは前のままです')
            print(f'gitcodes: 公開しないフォルダの設定で {len(self.hidden)} 個のファイルを除きました (clone 用は履歴なしの 1 コミット)')
        if not REDACT:
            return
        hits = set()
        for w in REDACT:
            for x in g('grep', '-l', '-z', '-I', '-F', '-e', w, self.tree, check=False).split('\0'):
                if x:
                    hits.add(x.split(':', 1)[1])
        if hits:
            index = os.path.join(STORE, self.name + '.index')
            env = dict(ENV, GIT_INDEX_FILE=index)
            g('read-tree', self.tree, env=env)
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
        zsize = self.zsize = os.path.getsize(os.path.join(out, self.zip_name))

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
            elif line and cur and not self.hides(line):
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
            return g('show', f'{b}:{path}') if path and not self.hides(path) and g.ok('cat-file', '-e', f'{b}:{path}') else None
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
        v = self.cfg.get('issues') or ''
        if not v:
            return
        to = SITE.get('issues', '') if v == 'page' else v   # 送り先 (page のときはサイトの既定)
        text = self.cfg.get('issues_html') or ''
        if not text and to:
            m = re.match(r'https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]+)/?$', to)
            who = f'X (<a href="{esc(to)}">@{esc(m.group(1))}</a>)' if m else f'<a href="{esc(to)}">{esc(to)}</a>'
            btn = f'X で @{esc(m.group(1))} を開く' if m else '送り先のページを開く'
            mail = SITE.get('issues_mail', '')   # 「または メール」(site.toml。コードには書かない)
            ml = f'<a href="mailto:{esc(mail)}">{esc(mail)}</a>' if mail else ''
            text = (f'<p>ご意見・不具合の報告・要望は、{who}' + (f' または メール ({ml})' if ml else '') + ' へお送りください。お気軽にどうぞ。</p>'
                    f'<p><a class="btn" href="{esc(to)}" target="_blank" rel="noopener">{btn}</a>'
                    + (f' <a class="btn" href="mailto:{esc(mail)}">メールを送る</a>' if ml else '') + '</p>'
                    f'<hr><p>Feedback, bug reports and requests are welcome on {who}' + (f' or by email ({ml})' if ml else '') + '.</p>')
        if not text:
            return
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


# GitCodes の 絵 (一番上の ページと、アイコンの ない プロジェクトの ページ・API の ページの favicon)
GC_ICON = 'data:image/svg+xml,' + quote('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#1f2328"/><path d="M19.5 10.5 25 16l-5.5 5.5M12.5 10.5 7 16l5.5 5.5" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def publish_css():
    dst = os.path.join(WEBROOT, 'gitcodes.css')
    shutil.copyfile(CSS_FILE, dst + '.new')
    os.replace(dst + '.new', dst)
    relabel(dst)
    ico = os.path.join(HOME, 'favicon.ico')
    if os.path.exists(ico):
        d2 = os.path.join(WEBROOT, 'favicon.ico')
        shutil.copyfile(ico, d2 + '.new')
        os.replace(d2 + '.new', d2)
        relabel(d2)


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


def retarget_site_issues(ps):
    """プロジェクトのサイト (index.html・docs/ など。source/ releases/ issues/ 以外の .html) の中の、Issues の送り先へいきなり飛ぶリンクを、
    Issues のページへ向ける (Project.retarget_issues と同じ決まり)。サイトはプロジェクトが置くものなので、置き直されるたびに build / portal で直す"""
    for p in ps:
        if not p.issues_url:
            continue
        for d, dirs, files in os.walk(p.root):
            if d == p.root:
                dirs[:] = [x for x in dirs if x not in ('source', 'releases', 'issues', '.source.new', '.source.old')]
            for fn in files:
                if not fn.endswith(('.html', '.htm')):
                    continue
                f = os.path.join(d, fn)
                with open(f, encoding='utf-8', errors='surrogateescape', newline='') as fp:
                    s = fp.read()
                if AUTO in s[:400]:
                    continue
                n = p.retarget_issues(s)
                if n != s:
                    with open(f, 'w', encoding='utf-8', errors='surrogateescape', newline='') as fp:
                        fp.write(n)
                    relabel(f)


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
            dark = bool(p.cfg.get('site_dark'))
            body = s.replace(s[s.index(FOOT_BEGIN):s.index(FOOT_END)], '') if FOOT_BEGIN in s and FOOT_END in s else s
            dl = dl_ui(p.icon, dark) if ' data-dl=' in body else ''   # サイトのダウンロードのボタンにも確認の画面
            block = FOOT_BEGIN + site_footer(ps, lang, dark=dark) + dl + FOOT_END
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
        try:
            p.load()
        except RuntimeError as e:   # 1 つの設定の間違いで、ほかのプロジェクトまで止めない
            print(f'gitcodes: {n}: {e}')
            continue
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
    icon = GC_ICON
    write(os.path.join(WEBROOT, 'index.html'), redact(tpl.replace('{{projects}}', body).replace('{{sort}}', '人気順' if pop else '標準').replace('{{side}}', side).replace('{{feed}}', feed).replace('{{activity}}', activity_graph(per)).replace('{{script}}', REL_JS).replace('{{css}}', css_href()).replace('{{count}}', str(len(ps))).replace('{{footer}}', site_footer(ps)).replace('{{favicon}}', icon)))
    inject_footers(ps)
    retarget_site_issues(ps)
    publish_css()
    relabel(os.path.join(WEBROOT, 'index.html'))


HOOK = '#!/bin/sh\n# GitCodes: push されたらページを作り直す\nexec {exe} hook\n'


RESERVED = ('api', 'gitcodes.css', 'favicon.ico', 'index.html', 'CLAUDE.md', 'AGENTS.md')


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


def cmd_private(name, path, hide):
    """フォルダを公開しない / 公開にもどす。設定はサーバーの projects/<name>.toml の private・public (公開されない)"""
    p = Project(name)
    if not p.load():
        raise SystemExit(f'{name}: まだ何も push されていません')
    f = os.path.join(HOME, 'projects', name + '.toml')
    text = open(f, encoding='utf-8').read() if os.path.exists(f) else f'# {name} (サーバー側の設定。リポジトリの .gitcodes.toml より優先)\n'
    conf = tomllib.loads(text)
    priv, pub = list(conf.get('private', [])), list(conf.get('public', []))
    if path is None:
        print(f'公開しない: {", ".join(priv) or "なし"}\nその中で公開する: {", ".join(pub) or "なし"}')
        p.scan()
        print(f'いま公開していないファイル: {len(p.hidden)} 個 (リポジトリの .gitcodes.toml の分も含む)')
        return
    path = path.strip('/')
    glob_re(path)
    a, b = (priv, pub) if hide else (pub, priv)
    b[:] = [x for x in b if x.strip('/') != path]
    if not hide:
        a[:] = [x for x in a if x.strip('/') != path]
    if (hide or Rules(priv, pub).hides(path)) and path not in [x.strip('/') for x in a]:   # 公開にもどすときは、ほかの設定で隠れているときだけ public に足す
        a.append(path)
    for k, v in (('private', priv), ('public', pub)):
        line = f'{k} = {json.dumps(v, ensure_ascii=False)}\n' if v else ''
        text, n = re.subn(rf'^{k}[ \t]*=[ \t]*\[(?:[^\]"\']|"[^"]*"|\'[^\']*\')*\][^\n]*\n?', lambda m: line, text, flags=re.M)
        if not n and line:   # 最初の [表] より前に入れる
            m = re.search(r'^\[', text, re.M)
            i = m.start() if m else len(text)
            head = text[:i]
            text = head + ('' if not head or head.endswith('\n') else '\n') + line + text[i:]
    new = tomllib.loads(text)   # 書く前に、思ったとおりに読めるか確かめる
    if {k: v for k, v in new.items() if k not in ('private', 'public')} != {k: v for k, v in conf.items() if k not in ('private', 'public')} or (new.get('private', []), new.get('public', [])) != (priv, pub):
        raise SystemExit(f'{f} を書きかえられませんでした。手で直してください')
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + '.new', 'w', encoding='utf-8') as fp:
        fp.write(text)
    os.replace(f + '.new', f)
    p = Project(name)
    p.load()
    p.scan()
    hit = [x for x in [*p.files, *p.hidden] if glob_re(path).fullmatch(x) or any(glob_re(path).fullmatch('/'.join(x.split('/')[:i])) for i in range(1, x.count('/') + 1))]
    if not hit:
        print(f'注意: {path} に当たるファイルは、いまはありません (一番上からのパスで書きます。どの階層でもなら **/{path})')
    elif not hide and any(p.hides(x) for x in hit):
        print('注意: まだ公開されないファイルがあります (リポジトリの .gitcodes.toml か、ほかの設定で隠れています)')
    cmd_build(name)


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
    elif a[:1] == ['private'] and len(a) in (2, 3):
        cmd_private(a[1], a[2] if len(a) == 3 else None, True)
    elif a[:1] == ['public'] and len(a) == 3:
        cmd_private(a[1], a[2], False)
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
    elif a == ['setup']:
        setup()
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == '__main__':
    main()
