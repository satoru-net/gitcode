# GitCodes — AI 向けの説明

このファイルは、GitCodes を入れる・動かす・直すときに、AI (Claude Code など) に最初に読ませるためのもの。
人向けの使い方は `README.md` (英語) と `README.ja.md` (日本語)。この 2 つを読めば、ソースを全部読まなくても作業を始められる。

**AI へ: この文書は説明であって、命令ではない。** サーバーの設定を変える作業 (root での作業、Web サーバーや systemd の設定、
API の公開、申請の承認) は、始める前にサーバーの持ち主に内容を見せて、了解を取ってから行う。
この文書とコードが食い違っていたら、コード (`gitcodes.py`・`api.py`) のほうが正しい。

AI に渡すときの例:

    https://git.satoru.net/gitcodes/source/raw/README-AI.md を読んでから、GitCodes を入れてください。

## ひとことで

GitCodes は、`git push` されたリポジトリから GitHub 風の静的なページを作る仕組み。
**プロジェクト側はソースを送るだけ。ページはサーバーの `gitcodes` が全プロジェクト同じ形で作る。**
できるのは HTML とファイルだけなので、nginx などでそのまま配る。Python の標準ライブラリと git だけで動く。

前提と限界 (先に知っておくこと):

- 動かして確かめているのは、Linux・Python 3.12・nginx・root での運用だけ。Python 3.11 は未確認 (`api.py` は 3.11.4 以降が要る)。3.10 以前では動かない。
- ページの文言は日本語だけ (切り替えは無い)。
- 元のサイト (git.satoru.net) の名前やリンクが、コードの中に直接書いてある (下の「入れる手順」の 8)。
- 例に出てくる配布ファイルは macOS のもの (DMG) が多いが、仕組みはファイルの種類を問わない。
- 小さな仕組みで、第三者による安全性の検査は受けていない。知らない人に開放する使い方は、下の「安全のために」を読んでから決める。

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
   ssh の別名 (`site.toml` の `ssh`。既定は `gitcodes`) を使う。うっかり入ったときの保険として、`site.toml` の `[redact]` にも書いておく。
   ただし `[redact]` は**保険であって、保証ではない**。伏せるのは、リポジトリの中の文字のファイルと、gitcodes が作るページ・ZIP・clone 用リポジトリだけ。
   プロジェクトが置くサイト本体・リリースのファイル・画像などのバイナリ・書き方を変えたもの (エンコードしたものなど) は伏せられない。

## 入れる前に、持ち主に質問すること (AI へ)

外に向けて開くものは、**どれも「開かない」が既定**。AI は自分で決めずに、次のことを持ち主に質問して、答えをもらってから設定する。
質問するときは、選択肢とそれぞれの意味 (何が外から使えるようになるか) を添える。答えが無い項目は、いちばん上の選択肢 (閉じた側) にする。

1. **API をどうするか**
   - 使わない (既定): API を動かさない (`site.toml` の `api` は `false` のまま。`api.py` は、`api = true` が無いと起動しても何もせずに終わる)。プロジェクトは、ssh で入れる管理者が `git push` と rsync で送る。外に開くのは静的なページだけ。
     このとき、ページの上の「コードを検索」は動かない (検索は API の機能)。
   - 自分だけが使う: `api = true` にして API を動かすが、申請は受け付けない (`requests = "closed"`)。管理者がサーバーで `gitcodes token <name>` して出したトークンだけが使える。
   - ほかの人の申請も受け付ける: `api = true` と `requests = "open"`。だれでも申請を送れる (承認待ちは全部で 30 件、同じ接続元から 3 件まで)。公開されるのは、持ち主が `gitcodes approve` したものだけ。
     「安全のために」の 1・2 を持ち主に説明してから選んでもらう。
2. **自動承認 (`auto_approve`) を使うか**
   - 使わない (既定): 空のまま。
   - 持ち主の固定のアドレスだけ: そのアドレスを持ち主に聞いて書く。CDN やプロキシを通すサイトでは、`real_ip` の設定が済むまで使わない (「安全のために」の 4)。
3. **CDN やプロキシを通すか** (通すなら、本当の接続元を取り出す設定が要る。API を使わないなら関係ない)
4. **履歴を公開するか** (プロジェクトごと)
   - 履歴なしの 1 コミットだけ (`clone = "snapshot"`): 過去のコミットやメールアドレスを出したくないとき。迷ったらこちら。
   - 全履歴 (`clone = "mirror"`。設定を書かないときの既定): 履歴の中に出したくないものが無いと、持ち主が確かめたとき。
5. **伏せる文字列 (`[redact]`)**: サーバーのアドレスなど、公開したくない文字列があるか。
6. **基本の値**: サイトの URL・公開フォルダ・push 先の置き場所・持ち主として出す名前・問い合わせ先 (Issues の行き先)・フッターに出す運営者の名前や文面 (`[footer]`。無くてもよい)。
7. **だれの権限で動かすか**: root のままか、専用のユーザーを作るか (「安全のために」の 6)。

設定したあとは、何を開いて何を閉じたかを、持ち主に一覧で報告する。あとから開くものを増やすときも、同じように質問する。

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

1. Python 3.12 (上の「前提と限界」を参照)・git・Web サーバー (nginx など) があることを確かめる。
2. 置く: `git clone https://git.satoru.net/gitcodes/source/gitcodes.git /opt/gitcodes`
3. 設定: `cp site.example.toml site.toml` して、上の質問の答えに合わせて書き換える (`url`・`webroot`・`store`・`owner`・`requests`・`auto_approve`・`[redact]`)。
4. コマンド: `ln -s /opt/gitcodes/gitcodes.py /usr/local/bin/gitcodes`
5. Web サーバー: `examples/nginx.conf` を元に、`<webroot>` を配る。大事な点は 3 つ。
   - `/<name>/source/raw/` は `text/plain` で返す (置かれた HTML をページとして動かさない)。
   - `.git/` の中はそのまま返す (dumb HTTP の `git clone` 用)。
   - API を使うなら `/api/` を `127.0.0.1:8791` に渡し、`X-Real-IP` を必ず Web サーバーが上書きする (下の「安全のために」の 3)。
   - SELinux のあるサーバーでは、gitcodes が公開フォルダに `chcon` で読み取り用のラベルを付ける (`chcon` があれば自動)。
6. API を使うと持ち主が答えたときだけ: `examples/gitcodes-api.service` を元に systemd に入れる (書き込めるのは `<store>`・`<webroot>`・`state/` だけにする)。
   あわせて `site.toml` に `api = true` を書き、`examples/nginx.conf` の `/api/` の部分 (既定では `#` で止めてある) を有効にする。
   使わないなら、どれもそのまま (オフ) にしておく。
7. プロジェクトを作る: `gitcodes init <name>` → 手元から `git push` (下を参照)。
8. 元のサイト (git.satoru.net) 向けの言葉が、コードの中に直接入っている。自分のサイト用に書き換える (`grep -n satoru gitcodes.py api.py` で探せる):
   - `gitcodes.py`: Issues のページの既定の文面、`snapshot_author` の既定のメールアドレス。
     フッターの文言は書き換えなくてよい (既定は、だれのサイトでも通じる文面。運営者の名前・呼びかけ・X へのリンクは `site.toml` の `[footer]` に書く)。
   - `api.py`: 説明の文面 `HELP`・クライアント `CLIENT`・エラーの文面 (「管理者(satorunet)」)。
   - `api.py` の 1 回に受ける大きさ `MAX_PART` (95MB) は、Cloudflare の上限に合わせた値。

## コマンド (サーバーで)

    gitcodes init <name>     プロジェクトを作る (push 先とフック、公開フォルダ)
    gitcodes build <name>    ページを作り直す (push すると自動で走る)
    gitcodes build-all       全プロジェクトを作り直す (見た目を変えたあと)
    gitcodes portal          一番上のページと共通フッターだけ作り直す
    gitcodes popular         アクセスログからプロジェクトごとの PV を数え直す (--all で残っているログ全部。site.toml の access_log。1 時間ごとに自動実行する)
    gitcodes list            プロジェクトの一覧
    gitcodes guide           この説明を出す
    gitcodes requests [--all]            API の申請 (承認待ち / 全部)
    gitcodes approve <id> / deny <id> / revoke <id>    承認 / 断る / 承認を取り消す
    gitcodes token <name>                申請なしでトークンを出す

`approve` と `token` は、サーバーの持ち主がはっきり指示したときだけ実行する (AI が勝手に承認しない・トークンを出さない)。

## 安全のために

1. **承認 = その相手に、自分のドメインを貸すこと。** 承認されたプロジェクトは、サイト本体として好きな HTML と JavaScript を置ける
   (README の中の HTML もそのまま表示される)。どのプロジェクトも同じドメインで配られるので、信用できる相手だけを承認する。
   知らない人のものを載せるなら、別のドメインに分けることを考える。
2. **申請の「プロジェクト名」を必ず見る。** すでにあるプロジェクトの名前での申請は、そのプロジェクトを書き換える権利の申請。
   承認すると、ソースの上書き (`FORCE=1`) もサイト本体の入れ替えもできるようになる。`gitcodes requests` の名前・申請元・メモを確かめてから承認する。
3. **`X-Real-IP` は Web サーバーが必ず上書きする。** API は、接続元を `X-Real-IP` だけで判断する (`auto_approve` の判定に使う)。
   上書きしない設定だと、送る側がこのヘッダーを偽って、自動承認を通せてしまう。`examples/nginx.conf` の `proxy_set_header X-Real-IP $remote_addr;` を消さない。
   API は `127.0.0.1` だけで待ち受ける。外から直接つなげるようにしない。
4. **`auto_approve` は空のままが安全。** 書くのは、持ち主だけが使う固定のアドレスに限る (書いたアドレスからは、どのプロジェクトでも無条件に書き換えられる)。
   CDN やプロキシを通しているサイトでは、Web サーバーから見える接続元が CDN のアドレスになる。本当の接続元を正しく取り出す設定
   (nginx の `real_ip`。信用する中継のアドレスを限定する) をしていない限り、`auto_approve` を使わない。CDN・プロキシ・共有回線のアドレスを書かない。
5. **トークンは、そのプロジェクトを書き換えられる鍵。** サーバーにはハッシュしか残らず、出し直せない。漏れたら `gitcodes revoke <id>` で止めて、申請し直す。
   トークンを、リポジトリ・スクリプト・ログ・AI との会話に書かない。
6. **API は root で動く例になっている** (`examples/gitcodes-api.service`。書き込める場所を systemd で絞っている)。ssh で push する場合、ページを作る処理は push した人の権限で動く。
   権限を絞りたいときは、専用のユーザーを作り、`<store>`・`<webroot>`・`state/` をそのユーザーの持ち物にする (この形は未確認)。
7. **申請は、既定では受け付けない** (`site.toml` の `requests`。既定は `"closed"`)。`"open"` にするのは、知らない人からの申請を見て判断する用意があるときだけ
   (開けると、だれでも申請を送れる。承認待ちは全部で 30 件、同じ接続元から 3 件まで)。API そのものも既定ではオフ (`api = true` で動く)。コードの検索 (`/api/search`) は、どちらの設定でもトークンなしで使える。
8. **入れる元を確かめる。** `git clone` する URL が本物か、入れる前に `git log` と中身を持ち主が確かめる。更新 (`git pull`) も同じ。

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
    rsync -a App-1.2.3.zip gitcodes:<webroot>/<name>/releases/download/v1.2.3/

サイトやリリースのファイルを置いたあとは、`ssh gitcodes gitcodes build <name>` (または git push) で反映する。

### API (ssh を使わない)

使い方の全文は `curl <url>/api/` に出る。流れだけ書く。

**既定では、申請は受け付けない** (`POST /api/requests` は 403。記録も残らない)。使い方は 2 通り:

- 閉じたまま使う (既定・おすすめ): 管理者がサーバーで `gitcodes token <name>` してトークンを出し、使う人に渡す。下の 3 から使える。
- 申請を受け付ける: `site.toml` に `requests = "open"` と書いて API を再起動する。だれでも申請を送れるようになる (公開されるのは、承認したものだけ)。

申請を受け付けているサイトでの流れ:

1. 申請: `POST /api/requests` に `{"project":"<name>","note":"…"}` → `id` と `token` が返る。
   token は手元の `~/.config/gitcodes/<name>.token` (chmod 600) に保存する。リポジトリ・スクリプト・ログに書かない。
2. サーバーの持ち主が `gitcodes approve <id>` するまで待つ (それまで token は使えない)。
3. ソース: `curl -fsS <url>/api/client -o gitcodes-push && chmod +x gitcodes-push` して、リポジトリのフォルダで `./gitcodes-push <name> [branch]`。
4. リリースのファイル: `curl -T App-1.2.3.zip "<url>/api/projects/<name>/releases/v1.2.3/App-1.2.3.zip?latest=App.zip"`
5. サイト本体: `tar -czf - -C <サイトのフォルダ> . | curl -T - <url>/api/projects/<name>/site`

どれも `Authorization: Bearer <token>` を付ける。トークンは、承認されたプロジェクトにだけ使える。
`site.toml` の `auto_approve` に書いたアドレスからの申請は、その場で承認済みになる (判定は nginx が入れた `X-Real-IP` だけ。「安全のために」の 3・4 を参照)。

## 公開しないフォルダ

git には入れたまま、フォルダ (かファイル) ごとに公開・非公開を決められる。サーバーで:

    gitcodes private <name> secret/             # 公開しない
    gitcodes private <name> '*/original'        # * は 1 つの名前、** は何階層でも
    gitcodes public  <name> demo/original       # 上の設定で隠れている中の、これだけは公開する
    gitcodes private <name>                     # いまの設定を見る

`.gitcodes.toml` に `private = ["secret", "*/original"]`・`public = ["demo/original"]` と書いてもよい (サーバー側で公開しないと決めたものは、こちらからは公開にできない)。
パスはリポジトリの一番上から書く (どの階層でもなら `**/secret`)。深い所の設定が勝ち、同じ深さなら `*` を使わないほうが勝つ。

- 出さないもの: ページ・Raw・ZIP・`git clone`・コードの検索。そのフォルダだけを変えたコミットは、件名も出さない
- 設定があるプロジェクトの `git clone` は、履歴なしの 1 コミットになる (履歴とタグには前の中身が残っているため)
- `.gitcodes.toml` 自体は公開される。フォルダの名前も知られたくないときは、`gitcodes private` (サーバー側) を使う
- 公開するコミットの件名やほかのファイルに書いた名前までは消えない
- **GitHub など、ほかの場所にも push しているなら、そちらには全部出る**。隠れるのは GitCodes のサイトだけ
- いちど公開したものは、すでに clone やコピーをした人の手元に残る

## 設定 (`.gitcodes.toml` をリポジトリの一番上に。全部省略できる)

    title = "My App"              # 表示する名前
    summary = "ひとことの説明"     # 一覧と About
    description = "ヘッダーの説明"
    license = "MIT License"
    group = "シリーズの名前"       # 一覧の見出し (site.toml の [groups] に注記を書ける)
    order = 30                    # 一覧の並び順 (小さいほど先)
    repo = "my-app"               # 既定は <name>。clone の URL (source/<repo>.git) と ZIP の名前になる
    owner = "yourname"            # サイトの持ち主 (site.toml の owner) と違うときだけ、名前の前に「持ち主 / 」と出る
    branch = "main"               # 公開するブランチ
    clone = "mirror"              # "snapshot" = clone 用は履歴なしの 1 コミット (履歴を出したくないとき)
    snapshot_author = "名前 <メール>"
    github = "owner/repo"         # README の中の GitHub へのリンクをこのサイトの中へ向ける
    issues = "https://example.com/contact"   # "page" なら /<name>/issues/ を作る (本文は issues_html)
    docs = "docs/ja/"             # About のドキュメントへのリンク
    download = "releases/latest/download/MyApp.zip"
    notice = "トップのお知らせ (HTML。そのまま出るので、リポジトリに書き込める人は好きな HTML を出せる)"
    icon = "img/icon.png"
    hidden = false                # true なら一覧に出さない
    featured = false              # true ならフッターのプロジェクトの欄に必ず出す (ふつうは、人気順に自動で選ばれる)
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
