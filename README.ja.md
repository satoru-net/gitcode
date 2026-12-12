# GitCodes

[English](README.md) | 日本語

`git push` されたリポジトリから、GitHub 風のページを **どのプロジェクトも同じ形で** 作る仕組み。
できるのは静的な HTML だけなので、nginx などでそのまま配れる。動いている例: https://git.satoru.net/

- ファイルの一覧・README・ソースの表示・Raw・最近のコミット・ZIP・`git clone` (dumb HTTP)
- リリースのページ (配布ファイルとリリースノートから作る)
- 一番上のページ: リポジトリの一覧・最近のコミット・更新の頻度のグラフ・コードの検索
- API: ssh を使わずに、ソース・リリース・サイトを受け付ける (既定では申請を断る。開けても公開は承認制)
- 公開したくない文字列 (サーバーのアドレスなど) を、公開するものから自動で伏せる
- Python の標準ライブラリと git だけで動く (ほかに入れるものは無い。確かめているのは Python 3.12)

**AI (Claude Code など) に作業させるときは、まず [`README-AI.md`](README-AI.md) を読ませてください** (入れ方・決まり・直し方を AI 向けにまとめてあります)。
AI は、API を開くか・自分だけが使うか・申請を受け付けるか、といった外に向けた設定を、勝手に決めずに質問してきます (どれも既定は「開かない」)。
AI にはこう頼めば足ります: 「https://git.satoru.net/gitcodes/source/raw/README-AI.md を読んでから、GitCodes を入れてください」

見た目 (CSS・アイコン・枠) はここ 1 か所にあり、プロジェクト側はソースを push するだけ。

    gitcodes.py          本体 (ページを作る。コマンド gitcodes)
    api.py               API (申請・承認つきの受け口)
    README-AI.md         AI 向けの説明 (AI に作業させるときに読ませる)
    gitcodes.css         全ページ共通の見た目
    portal.html          一番上のページのひな形
    site.example.toml    サイト全体の設定の例 (site.toml にコピーして使う)
    examples/            nginx と systemd の設定の例
    site/                GitCodes の紹介ページ (https://git.satoru.net/gitcodes/)

## 入れ方

    git clone https://git.satoru.net/gitcodes/source/gitcodes.git /opt/gitcodes
    cd /opt/gitcodes
    cp site.example.toml site.toml          # url・webroot・store などを書き換える
    ln -s /opt/gitcodes/gitcodes.py /usr/local/bin/gitcodes
    gitcodes init <name>                    # プロジェクトを作る (push 先とフック、公開フォルダ)

Web サーバーは `examples/nginx.conf` を元にする。ここまでで開くのは、静的なページと `git clone` だけ。

### 外からの受け口は、どれも既定でオフ

入れただけでは、外からの申請やファイルは一切受け付けない。使うものだけ、自分で順にオンにする。

| 何を | 既定 | オンにするには |
|---|---|---|
| API (トークンを持つ人が送れる・コードの検索) | オフ | `site.toml` に `api = true`、`examples/nginx.conf` の `/api/` の部分の `#` を外す、`examples/gitcodes-api.service` を systemd に入れる |
| 申請の受け付け (だれでも申請を送れる) | オフ | さらに `site.toml` に `requests = "open"` (公開されるのは `gitcodes approve` したものだけ。承認待ちは全部で 30 件、同じ接続元から 3 件まで) |
| 自動承認 | オフ | `site.toml` の `auto_approve` に、持ち主だけが使う固定のアドレスを書く (おすすめしない) |

API をオンにして申請はオフのまま、という使い方がおすすめ (自分だけが使う)。そのときは `gitcodes token <name>` でトークンを出す。
設定を変えたら `systemctl restart gitcodes-api`。安全面の注意は `README-AI.md` の「安全のために」にまとめてある。
以下の説明では、置き場所を `/opt/gitcodes`、push 先を `/srv/git/<name>.git`、公開フォルダを `<webroot>/<name>/`、サイトを `git.satoru.net` として書いている。

フッターの文言は、だれのサイトでも通じる既定の文面になっている。運営者の名前や自分のサイトの言葉は、`site.toml` の `[footer]` に書く。
フッターのプロジェクトの欄には、全部ではなく、人気順 (過去 30 日の PV。`access_log` が無ければコミットの多い順) に 5 件だけが出る (残りは「すべてのプロジェクト」のリンク。件数は `[footer]` の `projects`、必ず出したいプロジェクトには設定 `featured = true`)。
いまのところ、API の説明の文面 (`api.py` の `HELP`) などには git.satoru.net 向けの言葉 (運営者の名前など) がそのまま入っているので、API を使うときは書き換える。

## コマンド

    gitcodes init <name>     プロジェクトを作る
    gitcodes build <name>    ページを作り直す (push すると自動で走る)
    gitcodes build-all       全プロジェクトを作り直す (見た目を変えたあと)
    gitcodes portal          一番上のページだけ作り直す
    gitcodes popular         アクセスログからプロジェクトごとの PV を数え直す (--all で残っているログ全部。site.toml の access_log。1 時間ごとに自動実行する)
    gitcodes list            プロジェクトの一覧
    gitcodes requests [--all] / approve <id> / deny <id> / revoke <id> / token <name>    API の申請と承認

## プロジェクトを公開する (API)

ふつうは API を使う (ssh もサーバーのアドレスもいらない)。使い方: `curl https://git.satoru.net/api/`

    0. (サーバーの設定) 既定では申請を受け付けない。受け付けるなら site.toml に requests = "open"。
       閉じたまま使うなら、管理者が gitcodes token <name> でトークンを出して渡す (下の 3 から)
    1. 申請        curl -X POST https://git.satoru.net/api/requests -d '{"project":"<name>","note":"…"}'   → id と token
    2. 承認        (持ち主がサーバーで) gitcodes requests → gitcodes approve <id>
    3. 送る        GITCODES_TOKEN=… ./gitcodes-push <name>        (curl https://git.satoru.net/api/client で取れる)

承認まわり: `gitcodes requests [--all]`・`approve <id>`・`deny <id>`・`revoke <id>`・`token <name>`。
API の本体は `api.py` (`systemctl status gitcodes-api`、ログは `journalctl -u gitcodes-api`)。

## 新しいプロジェクトを足す (ssh で入れる人の別の方法)

`gitcodes` は ssh の別名 (手元の `~/.ssh/config` に `Host gitcodes` / `HostName <サーバーのアドレス>` / `User root`)。
サーバーのアドレスは、文書やリポジトリの中に書かない (書いても、公開するときに `site.toml` の `[redact]` で伏せられる)。

    ssh gitcodes gitcodes init <name>          # 最初の 1 回だけ (<name> が URL になる)
    git remote add gitcodes gitcodes:/srv/git/<name>.git
    git push gitcodes main                             # 以後は push するだけ (タグも: git push gitcodes --tags)

push すると次ができる (一番上のページの一覧にも載る):

    /<name>/source/             ファイル一覧・README・About・Clone
    /<name>/source/tree|blob|raw/…   フォルダ・ファイル・ファイルそのもの
    /<name>/source/commits.html 最近のコミット (名前と件名だけ。メールアドレスは出さない)
    /<name>/source/<repo>-<branch>.zip   ソース一式
    /<name>/source/<repo>.git   git clone 用
    /<name>/releases/           リリース (下を参照)

## 設定 (どれも省略できる)

リポジトリの一番上に `.gitcodes.toml` を置く。同じ項目をサーバーの `projects/<name>.toml` に書くと、そちらが優先。

    title = "My App"                 # 表示する名前
    summary = "ひとことの説明"        # 一覧のカードと About
    description = "ヘッダーに出す説明"
    license = "MIT License"
    group = "Win名作復興シリーズ"     # 一覧での見出し
    order = 30                       # 一覧での並び順 (小さいほど先)
    repo = "my-app"                  # リポジトリの名前 (既定は <name>)。clone の URL と ZIP の名前になる
    owner = "satorunet"            # サイトの持ち主 (site.toml の owner) と違うときだけ、名前の前に「持ち主 / 」と出る
    branch = "main"                  # 公開するブランチ (既定は push されたもの)
    clone = "mirror"                 # "snapshot" にすると、clone 用は履歴なしの 1 コミット (履歴を出したくないとき)
    github = "owner/repo"            # README の中の GitHub へのリンクを、このサイトの中に向ける
    issues = "https://x.com/satorunet"   # "page" にすると /<name>/issues/ を作る (issues_html に本文)
    docs = "docs/ja/"                # About に出すドキュメントへのリンク (サイトのフォルダからの相対)
    download = "releases/latest/download/MyApp.dmg"
    notice = "トップに出すお知らせ (HTML)"

    [releases]
    changelog = "docs/releases.md"          # 1 つの Markdown に「## v1.2.3 (日付)」の見出しで全部の版 (おすすめ)
    notes = "docs/releases/{tag}.md"         # 版ごとのリリースノート (Markdown)
    list = "docs/releases/releases.txt"      # 「タグ 日付」の行の一覧 (日付を決めたいとき)
    history = "docs/history.html"            # <h2 id="v1.2.3">1.2.3 (日付)</h2><ul>…</ul> の並びから作る
    history_base = "docs/ja/"                # history の中の相対リンクの基準
    asset_note = "macOS 10.14 以降"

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

## リリース

配るファイル (DMG など) は git に入れず、サーバーの `/<name>/releases/download/<tag>/` に置く (最新版は `releases/latest/download/` にも)。
そこにあるファイルと、上の `[releases]` の設定・git のタグから、`releases/` のページを作る。置いたあとは `git push` するか `gitcodes build <name>`。

    rsync -a MyApp-1.2.3.dmg gitcodes:<webroot>/<name>/releases/download/v1.2.3/

## サイト本体 (紹介ページ・docs・img など)

`/<name>/` の `index.html`・`docs/`・`img/icon.png` (アイコン) などは、これまでどおりプロジェクトが rsync で置く。
**GitCodes が作るフォルダを消さないように、rsync には次を付ける:**

    rsync -a --delete --exclude source --exclude releases --exclude issues <サイト>/ gitcodes:<webroot>/<name>/

サイトが無いプロジェクトは、`/<name>/` を開くと `source/` へ送られる。

一番上のページと同じ共通のフッターが、`index.html` と `en/index.html` の `</body>` の前に自動で入る
(元のページに目印 `<!-- gitcodes:footer --><!-- /gitcodes:footer -->` を置いておくと、そこに入る)。
rsync したあとは `ssh gitcodes gitcodes portal` で入れ直す。

## 見た目を変えたいとき

`gitcodes.css` や `gitcodes.py` を直して `gitcodes build-all`。全プロジェクトが同じ形で作り直される。

## ライセンス

MIT License (`LICENSE`)。
