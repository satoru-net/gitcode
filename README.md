# GitCodes

English | [日本語](README.ja.md)

GitCodes builds GitHub-style pages from repositories you `git push` to it. **Every project gets pages in the same layout.**
The output is plain static HTML, so nginx or any web server can serve it as is. Live example: https://git.satoru.net/

- File browser, README, source view, Raw, recent commits, ZIP download, `git clone` (dumb HTTP)
- Release pages, built from your download files and release notes
- Top page: list of repositories, recent commits, an activity graph and code search
- API: accepts source, releases and site files without ssh. Requests are refused by default. If you open them, nothing is published until you approve it.
- Strings you don't want to publish (such as your server's address) are masked automatically in everything published
- Runs on the Python standard library and git only. Nothing else to install. Tested with Python 3.12.

**If you have an AI agent (such as Claude Code) do the work, have it read [`README-AI.md`](README-AI.md) first.** It covers installation, rules and how to make changes, written for AI agents (in Japanese).
Settings that face the outside world are off by default: opening the API, keeping it to yourself, accepting requests. The AI asks you about each one instead of deciding on its own.
This is all you need to tell the AI: "Read https://git.satoru.net/gitcodes/source/raw/README-AI.md, then install GitCodes."

The look of every page (CSS, icons, layout) lives in this one place. Projects only push their source.

    gitcodes.py          the main program (builds the pages; the gitcodes command)
    api.py               the API (an entry point with requests and approval)
    README-AI.md         guide for AI agents (give it to the AI before it starts)
    gitcodes.css         styles shared by every page
    portal.html          template for the top page
    site.example.toml    example site settings (copy to site.toml)
    examples/            example nginx and systemd configs
    site/                the GitCodes introduction page (https://git.satoru.net/gitcodes/)

## Installation

    git clone https://git.satoru.net/gitcodes/source/gitcodes.git /opt/gitcodes
    cd /opt/gitcodes
    cp site.example.toml site.toml          # edit url, webroot, store, etc.
    ln -s /opt/gitcodes/gitcodes.py /usr/local/bin/gitcodes
    gitcodes init <name>                    # create a project (push target, hook and public folder)

Base your web server config on `examples/nginx.conf`. At this point, only the static pages and `git clone` are open.

### Every external entry point is off by default

A fresh install accepts no requests and no files from outside. Turn on only what you use, one step at a time.

| What | Default | To turn it on |
|---|---|---|
| API (token holders can send files; code search) | Off | Set `api = true` in `site.toml`, uncomment the `/api/` part of `examples/nginx.conf`, and install `examples/gitcodes-api.service` in systemd |
| Accepting requests (anyone can send a request) | Off | Also set `requests = "open"` in `site.toml`. Only what you `gitcodes approve` is published. At most 30 pending requests in total, 3 per source address. |
| Auto-approval | Off | List fixed addresses that only the owner uses in `auto_approve` in `site.toml` (not recommended) |

The recommended setup is API on, requests off, so only you use it. Issue a token with `gitcodes token <name>`.
After changing settings, run `systemctl restart gitcodes-api`. Security notes are in the "安全のために" (For safety) section of `README-AI.md`.
The rest of this document assumes the install path `/opt/gitcodes`, push targets at `/srv/git/<name>.git`, public folders at `<webroot>/<name>/`, and the site `git.satoru.net`.

The footer text is a generic default that fits any site. Put the operator's name and your own wording in the `[footer]` section of `site.toml`.
The footer's project column shows only the 5 most popular projects (page views over the last 30 days; by commit count if there is no `access_log`). The rest are behind an "all projects" link. Change the count with `projects` in `[footer]`, and set `featured = true` on any project that must always appear.
For now, some text, such as the API help text (`HELP` in `api.py`), still contains wording specific to git.satoru.net, like the operator's name. Edit it if you use the API.

## Commands

    gitcodes init <name>     create a project
    gitcodes build <name>    rebuild its pages (runs automatically on push)
    gitcodes build-all       rebuild every project (after changing the look)
    gitcodes portal          rebuild only the top page
    gitcodes popular         recount page views per project from the access log (--all for every log still there; access_log in site.toml; runs hourly)
    gitcodes list            list projects
    gitcodes requests [--all] / approve <id> / deny <id> / revoke <id> / token <name>    API requests and approval

## Publishing a project (API)

Normally you use the API. No ssh or server address needed. Usage: `curl https://git.satoru.net/api/`

    0. (server setting) Requests are refused by default. To accept them, set requests = "open" in site.toml.
       To keep them closed, the admin issues a token with gitcodes token <name> and hands it over (start at 3)
    1. Request     curl -X POST https://git.satoru.net/api/requests -d '{"project":"<name>","note":"…"}'   → id and token
    2. Approve     (the owner, on the server) gitcodes requests → gitcodes approve <id>
    3. Send        GITCODES_TOKEN=… ./gitcodes-push <name>        (get it with curl https://git.satoru.net/api/client)

Approval commands: `gitcodes requests [--all]`, `approve <id>`, `deny <id>`, `revoke <id>`, `token <name>`.
The API itself is `api.py` (`systemctl status gitcodes-api`; logs with `journalctl -u gitcodes-api`).

## Adding a new project (alternative for people with ssh access)

`gitcodes` is an ssh alias. Your local `~/.ssh/config` has `Host gitcodes`, `HostName <server address>` and `User root`.
Don't write the server's address in documents or repositories. If you do, it is masked on publish by `[redact]` in `site.toml`.

    ssh gitcodes gitcodes init <name>          # once only (<name> becomes the URL)
    git remote add gitcodes gitcodes:/srv/git/<name>.git
    git push gitcodes main                             # after that, just push (tags too: git push gitcodes --tags)

A push creates the following, and the project is listed on the top page:

    /<name>/source/             file list, README, About, Clone
    /<name>/source/tree|blob|raw/…   folders, files and raw files
    /<name>/source/commits.html recent commits (name and subject only; email addresses are never shown)
    /<name>/source/<repo>-<branch>.zip   the full source
    /<name>/source/<repo>.git   for git clone
    /<name>/releases/           releases (see below)

## Settings (all optional)

Put a `.gitcodes.toml` at the top of the repository. The same keys in `projects/<name>.toml` on the server take precedence.

    title = "My App"                 # display name
    summary = "One-line summary"     # list cards and About
    description = "Description shown in the header"
    license = "MIT License"
    group = "Classic Windows apps revived"   # heading in the list
    order = 30                       # sort order in the list (smaller comes first)
    repo = "my-app"                  # repository name (default <name>); used for the clone URL and ZIP name
    owner = "satorunet"            # shows "owner / " before the name only when it differs from the site owner (owner in site.toml)
    branch = "main"                  # branch to publish (default: the one pushed)
    clone = "mirror"                 # "snapshot" makes the clone a single commit with no history (to hide history)
    github = "owner/repo"            # points GitHub links in the README to this site instead
    issues = "https://x.com/satorunet"   # "page" builds /<name>/issues/ (body in issues_html)
    docs = "docs/ja/"                # documentation link shown in About (relative to the site folder)
    download = "releases/latest/download/MyApp.dmg"
    notice = "Notice shown on the top page (HTML)"

    [releases]
    changelog = "docs/releases.md"          # one Markdown file with every version under "## v1.2.3 (date)" headings (recommended)
    notes = "docs/releases/{tag}.md"         # release notes per version (Markdown)
    list = "docs/releases/releases.txt"      # lines of "tag date" (when you want to set the dates)
    history = "docs/history.html"            # built from a series of <h2 id="v1.2.3">1.2.3 (date)</h2><ul>…</ul>
    history_base = "docs/ja/"                # base for relative links inside history
    asset_note = "macOS 10.14 or later"

## Private folders

Keep a folder (or file) in git without publishing it. On the server:

    gitcodes private <name> secret/             # do not publish
    gitcodes private <name> '*/original'        # * matches one name, ** any depth
    gitcodes public  <name> demo/original       # publish just this one, inside what the rules above hide
    gitcodes private <name>                     # show the current rules

You can also write `private = ["secret", "*/original"]` and `public = ["demo/original"]` in `.gitcodes.toml` (it cannot unhide what the server side made private).
Paths start at the top of the repository (use `**/secret` for any depth). The deepest rule wins; at the same depth, a rule without `*` wins.

- Left out of: pages, Raw, the ZIP, `git clone` and code search. Commits that only touch private folders are not listed either
- `git clone` of a project with private folders is a single commit with no history (the history and tags still hold the earlier contents)
- `.gitcodes.toml` itself is published. To keep even the folder names secret, use `gitcodes private` (server side)
- Names written in the subjects of public commits or in other files are not removed
- **If you also push to GitHub or elsewhere, everything shows there.** Only the GitCodes site hides it
- Anything already published stays with whoever cloned or copied it

## Releases

Keep download files (DMGs and so on) out of git. Put them in `/<name>/releases/download/<tag>/` on the server, and the latest version in `releases/latest/download/` too.
The `releases/` pages are built from those files, the `[releases]` settings above and the git tags. After uploading, `git push` or run `gitcodes build <name>`.

    rsync -a MyApp-1.2.3.dmg gitcodes:<webroot>/<name>/releases/download/v1.2.3/

## The site itself (introduction page, docs, img, etc.)

Projects still upload `index.html`, `docs/`, `img/icon.png` (the icon) and so on under `/<name>/` with rsync, as before.
**Add these options to rsync so it doesn't delete the folders GitCodes builds:**

    rsync -a --delete --exclude source --exclude releases --exclude issues <site>/ gitcodes:<webroot>/<name>/

For a project without a site, opening `/<name>/` redirects to `source/`.

The same shared footer as the top page is inserted automatically before `</body>` in `index.html` and `en/index.html`.
If the page contains the marker `<!-- gitcodes:footer --><!-- /gitcodes:footer -->`, the footer goes there instead.
After an rsync, run `ssh gitcodes gitcodes portal` to insert it again.

## Changing the look

Edit `gitcodes.css` or `gitcodes.py`, then run `gitcodes build-all`. Every project is rebuilt in the same layout.

## Note

The pages GitCodes builds are in Japanese only for now (no language switch).

## License

MIT License (`LICENSE`).
