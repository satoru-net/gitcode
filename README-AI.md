# GitCodes — AI 向けの説明

このファイルは、GitCodes を入れる・動かす・直すときに、AI (Claude Code など) に最初に読ませるためのもの。
人向けの使い方は `README.md`。この 2 つを読めば、ソースを全部読まなくても作業を始められる。

AI に渡すときの例:

    https://git.satoru.net/gitcodes/source/raw/README-AI.md を読んでから、GitCodes を入れてください。

## ひとことで

GitCodes は、`git push` されたリポジトリから GitHub 風の静的なページを作る仕組み。
**プロジェクト側はソースを送るだけ。ページはサーバーの `gitcodes` が全プロジェクト同じ形で作る。**
できるのは HTML とファイルだけなので、nginx などでそのまま配る。Python 3.11 以降の標準ライブラリと git だけで動く。

## 絶対に守ること

1. 公開フォルダの中の次のものは**生成物**。手で直さない (次の push で消える)。直すのは GitCodes 自身 (`gitcodes.py`・`gitcodes.css`・`portal.html`)。
   `/<name>/source/`・`/<name>/releases/index.html`・`/<name>/releases/tag/`・`/<name>/issues/`・一番上の `index.html`・`gitcodes.css`
2. プロジェクトのサイト本体を rsync で置くときは、必ず `--exclude source --exclude releases --exclude issues` を付ける。
   `--delete` を公開フォルダの一番上に向けない (ほかのプロジェクトが消える)。
3. プロジェクトごとに見た目を変えない。見た目は `gitcodes.css` と `gitcodes.py` の 1 か所で、全プロジェクト共通。
4. push 先のリポジトリ (`<store>/<name>.git`) は公開しない (全履歴・メールアドレスを含む)。公開フォルダに置かない・コピーしない。
   公開する clone 用のリポジトリは、gitcodes が `/<name>/source/<repo>.git` に別に作る。
5. `site.toml` と `state/` は公開しない (サーバーのアドレスやトークンのハッシュが入る)。リポジトリにも入れない (`.gitignore` 済み)。
6. サーバーのアドレス・IP を、公開されるもの (リポジトリの中の文書・スクリプト・コミットの件名、ページ) に書かない。
   ssh の別名 (`site.toml` の `ssh`。既定は `gitcodes`) を使う。うっかり入っても伏せられるように、`site.toml` の `[redact]` にも書いておく。

## どこに何があるか

以下、GitCodes を置いたフォルダを `/opt/gitcodes`、push 先を `<store>`、公開フォルダを `<webroot>` と書く (`<store>` と `<webroot>` は `site.toml` で決める)。

| 場所 | 中身 |
|---|---|
| `gitcodes.py` | 本体。コマンド `gitcodes` (`/usr/local/bin/gitcodes` からのリンク) |
| `api.py` | API (申請・承認つきの受け口)。使わなくても動く |
| `gitcodes.css` | 全ページ共通の見た目。`/gitcodes.css?v=<ハッシュ>` で配る |
| `portal.html` | 一番上のページのひな形 (`{{projects}}`・`{{feed}}`・`{{activity}}` などを差し替える) |
| `site.toml` | サイト全体の設定 (`site.example.toml` をコピーして作る。公開しない) |
| `projects/<name>.toml` | プロジェクトごとの設定 (サーバー側。リポジトリの `.gitcodes.toml` より優先。無くてもよい) |
| `state/tokens.json` | API の申請とトークン (ハッシュ)。API が作る。公開しない |
| `examples/` | nginx と systemd の設定の例 |
| `site/` | GitCodes 自身の紹介ページ (動かすのには要らない) |
| `<store>/<name>.git` | push 先 (bare)。`hooks/post-receive` が `gitcodes hook` を呼ぶ |
| `<webroot>/<name>/` | 公開フォルダ (`<url>/<name>/`) |

## 入れる手順

1. Python 3.11 以降・git・Web サーバー (nginx など) があることを確かめる。
2. 置く: `git clone https://git.satoru.net/gitcodes/source/gitcodes.git /opt/gitcodes`
3. 設定: `cp site.example.toml site.toml` して、`url`・`webroot`・`store`・`owner` を書き換える。
4. コマンド: `ln -s /opt/gitcodes/gitcodes.py /usr/local/bin/gitcodes`
5. Web サーバー: `examples/nginx.conf` を元に、`<webroot>` を配る。大事な点は 3 つ。
   - `/<name>/source/raw/` は `text/plain` で返す (置かれた HTML をページとして動かさない)。
   - `.git/` の中はそのまま返す (dumb HTTP の `git clone` 用)。
   - API を使うなら `/api/` を `127.0.0.1:8791` に渡し、`X-Real-IP` に本当の接続元を入れる。
6. API を使うなら: `examples/gitcodes-api.service` を元に systemd に入れる (書き込めるのは `<store>`・`<webroot>`・`state/` だけにする)。
7. プロジェクトを作る: `gitcodes init <name>` → 手元から `git push` (下を参照)。
8. フッターのリンクや API の説明には、元のサイト (git.satoru.net) 向けの言葉が入っている。
   自分のサイト用に `gitcodes.py` の `site_footer()` と `api.py` の `HELP` を書き換える。

## コマンド (サーバーで)

    gitcodes init <name>     プロジェクトを作る (push 先とフック、公開フォルダ)
    gitcodes build <name>    ページを作り直す (push すると自動で走る)
    gitcodes build-all       全プロジェクトを作り直す (見た目を変えたあと)
    gitcodes portal          一番上のページと共通フッターだけ作り直す
    gitcodes list            プロジェクトの一覧
    gitcodes guide           この説明を出す
    gitcodes requests [--all]            API の申請 (承認待ち / 全部)
    gitcodes approve <id> / deny <id> / revoke <id>    承認 / 断る / 承認を取り消す
    gitcodes token <name>                申請なしでトークンを出す

`approve` は、サーバーの持ち主がはっきり指示したときだけ実行する (AI が勝手に承認しない)。

## 公開フォルダの中: だれが作るか

| パス | 作るもの |
|---|---|
| `/<name>/source/` (tree・blob・raw・commits.html・`<repo>-<branch>.zip`・`<repo>.git`) | gitcodes (push のたびに丸ごと作り直す) |
| `/<name>/releases/index.html`・`releases/tag/<tag>/`・`releases/latest/index.html` | gitcodes |
| `/<name>/issues/index.html` | gitcodes (設定が `issues = "page"` のときだけ) |
| `/index.html`・`/gitcodes.css` | gitcodes |
| サイトのページの中の共通フッター (目印 `<!-- gitcodes:footer -->` 〜 `<!-- /gitcodes:footer -->` のあいだ) | gitcodes |
| `/<name>/releases/download/<tag>/*`・`releases/latest/download/*` (配布ファイル) | **プロジェクト** (git には入れない) |
| `/<name>/index.html`・`en/`・`docs/`・`img/` など (サイト本体) | **プロジェクト** |

- `/<name>/img/icon.png` がプロジェクトのアイコン (ヘッダー・一覧・favicon に使う)。
- サイト本体が無いプロジェクトは、gitcodes が `/<name>/index.html` に `source/` への転送を置く。
- サイトのページ (`index.html` と `en/index.html`。設定 `site_pages` で変えられる) には、共通フッターが自動で入る。
  ページの元には、`</body>` の前に空の目印 `<!-- gitcodes:footer --><!-- /gitcodes:footer -->` だけを置く (中身を書き写さない)。

## プロジェクトを公開する

### ssh で入れる人 (サーバーの管理者)

    ssh gitcodes gitcodes init <name>                 # 最初の 1 回
    git remote add gitcodes gitcodes:<store>/<name>.git
    git push gitcodes main                            # 以後は push するだけ (タグも: git push gitcodes --tags)
    rsync -a --delete --exclude source --exclude releases --exclude issues <サイト>/ gitcodes:<webroot>/<name>/
    rsync -a App-1.2.3.dmg gitcodes:<webroot>/<name>/releases/download/v1.2.3/

サイトやリリースのファイルを置いたあとは、`ssh gitcodes gitcodes build <name>` (または git push) で反映する。

### API (ssh を使わない)

使い方の全文は `curl <url>/api/` に出る。流れだけ書く。

1. 申請: `POST /api/requests` に `{"project":"<name>","note":"…"}` → `id` と `token` が返る。
   token は手元の `~/.config/gitcodes/<name>.token` (chmod 600) に保存する。リポジトリ・スクリプト・ログに書かない。
2. サーバーの持ち主が `gitcodes approve <id>` するまで待つ (それまで token は使えない)。
3. ソース: `curl -fsS <url>/api/client -o gitcodes-push && chmod +x gitcodes-push` して、リポジトリのフォルダで `./gitcodes-push <name> [branch]`。
4. リリースのファイル: `curl -T App-1.2.3.dmg "<url>/api/projects/<name>/releases/v1.2.3/App-1.2.3.dmg?latest=App.dmg"`
5. サイト本体: `tar -czf - -C <サイトのフォルダ> . | curl -T - <url>/api/projects/<name>/site`

どれも `Authorization: Bearer <token>` を付ける。トークンは、承認されたプロジェクトにだけ使える。
`site.toml` の `auto_approve` に書いたアドレスからの申請は、その場で承認済みになる (判定は nginx が入れた `X-Real-IP` だけ)。

## 設定 (`.gitcodes.toml` をリポジトリの一番上に。全部省略できる)

    title = "My App"              # 表示する名前
    summary = "ひとことの説明"     # 一覧と About
    description = "ヘッダーの説明"
    license = "MIT License"
    group = "シリーズの名前"       # 一覧の見出し (site.toml の [groups] に注記を書ける)
    order = 30                    # 一覧の並び順 (小さいほど先)
    repo = "my-app"               # 既定は <name>。clone の URL (source/<repo>.git) と ZIP の名前になる
    owner = "yourname"
    branch = "main"               # 公開するブランチ
    clone = "mirror"              # "snapshot" = clone 用は履歴なしの 1 コミット (履歴を出したくないとき)
    snapshot_author = "名前 <メール>"
    github = "owner/repo"         # README の中の GitHub へのリンクをこのサイトの中へ向ける
    issues = "https://example.com/contact"   # "page" なら /<name>/issues/ を作る (本文は issues_html)
    docs = "docs/ja/"             # About のドキュメントへのリンク
    download = "releases/latest/download/MyApp.dmg"
    notice = "トップのお知らせ (HTML)"
    icon = "img/icon.png"
    hidden = false                # true なら一覧に出さない
    site_dark = false             # サイトのページがダークモード対応なら true (共通フッターも対応する)
    activity_authors = ["名前"]   # 更新の頻度のグラフに数える作者 (フォークで、元のプロジェクトのコミットを数えたくないとき)

    [releases]
    changelog = "docs/releases.md"          # 1 つの Markdown に「## v1.2.3 (日付)」の見出しで全部の版 (おすすめ)
    notes = "docs/releases/{tag}.md"      # 版ごとのリリースノート (Markdown)
    list = "docs/releases/releases.txt"   # 「タグ 日付」の行 (日付を決める)
    history = "docs/history.html"         # <h2 id="v1.2.3">1.2.3 (日付)</h2><ul>…</ul> の並び
    history_base = "docs/ja/"
    asset_note = "macOS 10.14 以降"

同じ項目をサーバーの `projects/<name>.toml` に書くと、そちらが優先される。
リリースの一覧は、`releases/download/<tag>/` にあるファイル + `list` + `history` の版を合わせたもの。
日付は list → history → git のタグ → ファイルの日時 の順で決まる。

## 仕組みを直すとき

- 流れ: push → `post-receive` → `gitcodes hook` → `Project.build()` → `.source.new` に作って `source` と入れ替え → clone 用リポジトリ → releases → issues → 一番上のページ。
- `gitcodes.py` の構成: `History` (コミットの情報)、`Project` (設定 `load`・枠 `page`・一覧 `listing`・`markdown`・`build_source`・`build_clone`・`scan_releases`/`build_releases`・`build`)、
  `site_footer` (共通フッター)、`activity_graph` (更新の頻度のグラフ)、`build_portal` (一番上のページ)。
- ページの中のリンクは全部 `/` から始まる絶対パス。
- 絵は SVG (`ICON_*`)。文字の記号や絵文字は環境で欠けて見えるので使わない。
- 色は CSS の変数 (`--bg` など)。ライト・ダーク両方で確かめる。幅 360px でもはみ出さないこと。
- ページは静的。見る人ごとに変わるもの (「5 分前」などの表示) だけ、ページの中の小さな JavaScript (`REL_JS`) でやる。
- メールアドレスはページに出さない。
- 一番上のページの「最近のコミット」と「更新の頻度」は、各プロジェクトの `source/commits.json`・`source/activity.json` (build のたびに作る) を集めて作る。
- 直したら `python3 -m py_compile gitcodes.py` → `gitcodes build-all`。CSS は内容のハッシュが URL に付くので、作り直せばキャッシュは切り替わる。
  `api.py` を直したら API のサービスを再起動する。
- 本番を触らずに試す: `GITCODES_WEBROOT=<dir> GITCODES_STORE=<dir> gitcodes init test` して、`<dir>/test.git` に push する。
- CDN を通しているサイトでは、置いた直後は古いページや 404 がキャッシュされて見えることがある。確かめるときは URL に `?x=1` を付けるか、サーバーの中から直接見る。

## サーバーごとの覚え書き

そのサーバーだけの事情 (いまのプロジェクト、運用の決まり、控えの場所など) は、`/opt/gitcodes/AGENTS.md` に書く。
`AGENTS.md` と `CLAUDE.md` は `.gitignore` に入っていて、公開されない。あれば、このファイルより先にそちらを読む。
