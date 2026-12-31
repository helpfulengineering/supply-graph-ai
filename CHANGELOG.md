# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.20.0] - 2026-12-31

People who run a node now sign in as themselves, and use Settings with their own password
instead of the admin key. **If you already run a node:** your admin key, everyone's sign-in
and existing keys keep working. After upgrading, sign in, then
[make your account an admin](https://github.com/helpfulengineering/supply-graph-ai/blob/main/docs-site/docs/guides/manage-people.md#make-someone-an-admin)
once with the admin key, and check **People → Members** for anyone who was an admin through a
grant.

### Added

- A new guide, [Signing in, accounts and keys](https://github.com/helpfulengineering/supply-graph-ai/blob/main/docs-site/docs/guides/signing-in-accounts-and-keys.md), says which of an account, a recovery code, a script key and the admin key you need, and how to get each one.
- You can change your password while signed in, on your account page or with `ohm identity password` (`POST /api/identity/password`). It asks for the current one and signs you out in every other browser. Your keys and your recovery code keep working. Before this, the only way was to use up your recovery code.
- An account can be made an admin, under **People → Members** or with `ohm identity accounts make-admin` and `remove-admin`. Admins sign in as themselves and enter their password again to use **Settings**, instead of pasting the admin key into the browser. Admin access locks by itself after 30 minutes without admin work, and with **Lock now**. If it locks while a form is open, OHM asks for the password and sends the same form. An admin's password needs at least 15 characters.
- An admin can add a person under **Settings → Keys & accounts**, or with `ohm identity setup-link create`, and send them a one-time link. The person chooses their own username and password with it, also on a node that is closed to sign-ups. A member who has lost both their password and their recovery code can be let back in the same way: they keep their account and records, and their account page shows when a link was used and which admin made it.
- The installer ends with a one-time setup link that makes you the node's first admin: choose a username and password, and configure the node from **Settings**. It no longer prints the admin key, which is saved with the node's encryption secrets in `~/.ohm/<name>-secrets.env`. The link is printed only while the node has no admin. Nodes started another way get one with `ohm identity setup-link create --admin`.
- **Settings → Keys & accounts** has **Add a script** in place of **Create key**. Each script gets its own account and an expiring key, so two scripts can no longer change each other's records, and **Replace key** keeps the ones it made. The page warns from 14 days before a key expires, when a script used to simply stop. From a terminal: `ohm identity scripts add`, `list`, `replace-key` and `disable`. Keys made before this still work, and are listed under **Older keys** with the account each belongs to.

### Changed

- A key created while signed in to the website now belongs to your own account and expires, also when you are an admin. `GET /api/identity/keys?mine=true` lists only your own.
- **Create account** in Settings is replaced by **Add a person**. It made accounts that nobody could sign in to; those are now marked **Cannot sign in yet**, with **Create setup link** beside them. Creating an organisation moved to **Settings → Spaces**.

### Fixed

- Signing back in straight after signing out no longer leaves you signed out. The late answer to the sign-out could delete the new session.
- The account page said a key that had expired earlier the same day "expires today", and was wrong by your time zone's distance from UTC. It now says **expired** as soon as it is.

### Security

- A new password is refused if it is one that many people use, such as `password123`. The list comes with OHM, so this works offline. Passwords already in use are not affected.
- A grant can no longer give admin access. It used to give a member's ordinary sign-in full admin access through the API, with no second password check. Issuing a grant with `admin` in it is refused, and existing ones stop giving it when you upgrade; anything else in them still works. **Check after upgrading:** **People → Members** lists who was affected, with **Make admin** beside each, and `ohm identity accounts list` marks them. Nobody is made an admin automatically, and a script that relied on such a grant needs an admin key. If you go back to 0.19, those grants work again: [revoke them first](https://github.com/helpfulengineering/supply-graph-ai/blob/main/docs-site/docs/guides/upgrades-and-backups.md#from-0200-to-0192).

## [0.19.2] - 2026-12-30

### Fixed

- People using a website that reaches its API over the internet, as on the hosted node,
  no longer share sign-in, sign-up and recovery limits with each other (#746).
  **Operators of such a node:** set the same `OHM_PROXY_SECRET` on the website and the
  API to turn this on. Without it, limits work as before. Installer and Compose nodes
  need no change. See the Security modes guide.

## [0.19.1] - 2026-12-29

### Fixed

- A key pasted into **Settings → Session** while you are signed in is now used, as the page says. It was ignored without a message. Signing in again drops the key.
- On Azure Container Apps, visitors no longer share one set of request limits. The API did not trust the address range that Azure's ingress connects from, so it saw every visitor as the same one, and five sign-ins or ten sign-ups a minute was the limit for everybody together. The general limit is also higher, at 300 requests a minute for each address instead of 100, because two people signing up from the same place could reach it. **If your node is behind another kind of proxy**, compare the `client_ip` in the API's log for two people on different networks. If they match, set `FORWARDED_ALLOW_IPS`, listing every proxy, because your value replaces the default.
- The sign-up and recovery pages show their form when the node does not say who may join. They used to show a spinner for good and ask the node again about 100 times a second, which could use up the request limit and keep the form away.

## [0.19.0] - 2026-12-29

### Added

- Every sign-up, sign-in and recovery attempt now writes one log line saying what was tried, how it ended and why, and never who tried. The API returns the same fixed `reason` beside its message. [Troubleshooting](https://github.com/helpfulengineering/supply-graph-ai/blob/main/docs-site/docs/guides/troubleshooting.md) lists each reason and what to do about it.
- `ohm identity accounts list --unused` (`GET /v1/api/identity/accounts?unused=true`) lists accounts nobody can sign in to or act as, which is what older versions left behind when a username was taken.
- **People → Members** now shows how many people tried to sign up, sign in or recover an account over the last 30 days, and what stopped those who could not. Days when nobody could join, or when the node broke, are listed first. Admins and coordinators see it there, with `ohm identity signup-stats`, or from `GET /v1/api/identity/signup-stats`. These are daily counts and never say who. See [Is anyone failing to join?](https://github.com/helpfulengineering/supply-graph-ai/blob/main/docs-site/docs/guides/manage-people.md#is-anyone-failing-to-join).

### Changed

- `GET /v1/api/utility/metrics` groups requests by route, such as `/v1/api/okh/{id}`. It used to list each address asked for, which exposed account and job IDs and grew with every one. Addresses that match no route are counted together as `(no route)`.

### Fixed

- The API's log now includes the status code, path, duration and client address of each request, which were dropped, and writes each error once instead of twice. Only a fixed list of fields can reach the log.
- A sign-up refused for a taken username no longer leaves an empty account behind, and one that fails part way is undone, so the person can try again under the same name.
- When storage cannot be reached, sign-in and recovery now report a fault on the node. They used to say that the password or recovery code was wrong.
- Opening or closing sign-ups now shows as soon as someone reloads the page. The browser kept the old answer for up to five minutes, so a person told that sign-ups were closed was still turned away after they had been opened. The sign-up counts and member list under **People → Members** are now up to date each time you open them. They could be an hour old.

### Security

- Usernames are no longer written to the log, including inside storage errors, and a `shielded` node leaves client addresses out of its own log.
- The web app no longer leaves an API key or a person's records behind in the browser. A key pasted into **Settings → Session** was also written to the browser's lasting storage, where it stayed after the tab was closed, and records only you could see stayed readable there after you signed out. Upgrading erases what was saved the next time the site is opened in that browser. **If you have pasted an admin or script key on a computer other people use, revoke it and make a new one.** For the operator's key, change `API_KEYS` and restart the node.

## [0.18.2] - 2026-12-29

### Fixed

- Members' identity keys now survive replacing the server. They are stored with the
  node's records, encrypted with `OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD`,
  instead of on the server's own disk, where a hosted node lost them at each deploy.
  Existing keys are copied across at the first start, and the originals are kept. A
  member whose key was already lost gets a new identity the next time they sign in or
  recover their account; their records stay theirs, but roles must be given again.
  **Upgrading:** back those two values up, because the keys can't be read without them.
  On a cloud node with no lasting disk, copy `/app/storage/federation` out first.
- Recovering an account works when the node has lost its identity key. It used to
  change the password, use up the recovery code, and then show an error.
- Rotating an identity takes effect every time. About half the time, the node went on
  using the old one.

## [0.18.1] - 2026-12-29

### Added

- Admins choose who can use the language model, under **Settings → LLM providers** or
  with `ohm llm access`: nobody, signed-in members (the default), or everyone. With
  everyone, visitors who are not signed in share a daily limit, 20 runs unless you
  change it. The Generate page says before a run whether the language model will be
  used and why not, and offers another run with it afterwards.

### Changed

- The sign-up, sign-in and recovery forms explain themselves. Username and
  password rules are shown before you type, each error appears beside its field and
  says what to do next, and what you typed is kept. Passwords can be shown.
  **Forgot your password?** is on the sign-in page, and the recovery page says
  where your code came from and what to do without one. After signing up you carry
  on to where you were going, or choose what to do first. If your session ends
  while you are filling in a form, you can sign in again without leaving the page.
- `GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM` is now a limit on who can use the language
  model, not the setting itself. `true` rules out opening it to everyone, `false`
  starts a node there, and unset (the default) leaves the choice to the admin. A node
  that never set it still keeps the language model for signed-in members.
  **Upgrading:** update the API and the worker together.

### Fixed

- Every page that needs an account now says so, and leads to sign-up or sign-in
  instead of asking for an API key. **New design**, **New facility** and
  **Register asset** open the form, which says what it needs before you fill it
  in. After signing up or signing in you return to the page you came from. The
  header has **Sign in** and **Create account**. Signed out, signed in without
  permission, and an ended session each get their own message. On Generate you can
  now sign in, not only sign up, without losing your work. A node closed to
  sign-ups names its operator and no longer promises an account the operator
  cannot create. Signing in again after a session ended now works the first time; before, the
  page signed you straight back out without saying so.
- Drawing a box on the map no longer scrolls the page when the drag nears the bottom
  of the window.
- Who may sign up is now stored with the node's records instead of on the server's own
  disk, so replacing the server no longer resets it. An existing choice is moved
  across on the first start. If it cannot be read, sign-ups are refused rather than
  opened. The Azure files give the node's identity keys a lasting file share, and any
  node logs an error at startup when its members' identities are missing.

## [0.18.0] - 2026-12-28

### Added

- Machines in a facility record can hold an ID, a name, a status, an expected
  return date, how they were entered, and lathe sizes. A machine without an ID gets
  one that stays the same, written the next time the facility is saved. Sizes accept
  fractions, such as 304.8 mm.
- Choose who sees a facility's machines, separately from who sees the facility:
  `GET` and `PUT /api/okw/{id}/inventory-visibility`, and
  `ohm okw inventory-visibility show|set`. The levels are private, members, followers
  and public. Hidden machines still match designs, without their details in the
  result. Serial numbers, owners, locations and notes are only returned to the
  account that created the facility.
- Register a facility's machines and keep them up to date, with `ohm okw machine` and
  `/api/okw/{id}/machines`. Register a whole workshop from one JSON or YAML file, check a
  machine before registering it, change its status, replace it, or split a grouped entry.
  Only the account that created the facility can change them. Facilities and machines now
  carry a `revision`; send it back as `expected_revision` and a change is refused with 412
  if someone else changed the record first. See the guide "Register your machines".
- Matching compares part sizes with a facility's machines. Every solution gains
  `machine_fit`: `verified`, `unverified` or `not_applicable`, and the explanation says which
  machine fits, or that it is too small. For designs that do not state part sizes, give the
  largest part: `ohm match requirements --largest-part 12x12in`, or `largest_part` in
  `POST /api/match` and `/api/match/upload`.
- Register your machines in the web app. A facility's new Machines page lists them, and the
  account that created the facility can register, edit, replace, split, de-register, and
  change the status of each one. You see what a machine will match before you register it.
- Give the largest part you need on the Match page, in mm or inches, for designs that do not
  state part sizes. Each result now says "Size verified" or "Size not verified", or nothing
  when size does not apply.
- Match results that rely on the machines of a facility copied from another node say how old
  their status is: "Machine status as of 2026-12-01" on the Match page and in `ohm match`, and
  `status_as_of` in the API. New guide: Build a machine importer.

### Changed

- Resin printing is now its own process, with SLA and DLP under it, so "resin
  printing" and "MSLA" no longer count as plain 3D printing. Carpentry is new, with
  joinery, inlay, wood turning, wood carving and wood finishing. This changes some
  matches: woodturning no longer matches CNC turning, and the labels "FDM 3D
  Printing", "SLA 3D Printing", "SLS 3D Printing" and "DLP 3D Printing" keep their
  type instead of being read as plain 3D printing. The facility form shows all
  three levels of process, and `GET /api/taxonomy` returns `size_check`, which says
  how a part's size is compared for each process.
- A facility's machines now count towards what it can do. Each machine can carry a
  status: `operational`, `down`, `broken` or `retired`. The map, the coordinator's
  member list and the Maps of Making document show processes that come only from a
  working machine, and drop a process while the only machine for it is down or
  broken. `GET /api/okw/{id}` returns this list as `effective_processes`.
- **The machines of a public facility are no longer public by default.** Until the
  owner chooses a level, only signed-in members see them, and responses say so with
  `inventory_hidden: true`. Facilities whose owner had ticked Equipment in the sharing
  panel for their current audience keep showing them. To show machines to everyone,
  run `ohm okw inventory-visibility set <id> public`. A supply tree no longer carries
  `equipment_count`.
- A facility with registered machines may match fewer designs. Its machines answer for
  their own process and every broader one, so a declared "3D printing" no longer counts
  while the resin printer is down, and a machine only counts for its own kind of process: a
  filament printer no longer matches a resin design. Facilities marked `Closed` no longer
  match at all. Facilities without machines match as before.
- "Machine inventory visible to" in a facility's Sharing panel replaces the Equipment
  checkbox, and the facility form links to the Machines page instead of editing equipment.
  "What does matching see?" on the facility page now counts machines you may not see.

### Fixed

- The network map now always frames the Near me circle. The circle could be left
  partly out of view when the distance changed while the map was still zooming, and
  whenever Near me was turned on in the list before opening the map.
- Editing a facility no longer erases what the edit did not touch. The web form
  wiped the owner, affiliations, capacity, products, map coordinates and any
  machine without a make or model, and loading a facility dropped machine sizes,
  partners, reviews and record metadata, so any save erased them. `PUT
  /api/okw/{id}` now keeps fields the request leaves out; send `null` or an empty
  list to clear one. Contact details typed into the web form are kept, and whoever
  uploads a facility file can edit it afterwards. Data erased by earlier edits
  cannot be recovered.
- `GET /api/okw/search?capabilities=` failed as soon as a facility had a machine. It
  now finds facilities by what they can do, using the same process names as matching.
- Matching against more than 200 facilities considers the most suitable ones. The first 200
  were taken whatever they could do, so a suitable facility further down was never found.
- An API key created with a timezone in `expires_at` now works. It used to be refused every time.

### Security

- `POST /api/match/upload` matched against every facility on the node, private ones
  included, and named them in its results. It now uses only facilities the caller may
  see. `GET /api/okw/{id}/disclosure` and its `/preview` answered for private
  facilities to anyone with the id; they now return 404.
- Disabling an account now stops its API keys and browser sessions from the next request on.
  Before, only password sign-in and recovery were blocked. No new key can be created for a
  disabled account, and the root account and the last admin cannot be disabled. An account you
  disabled earlier loses access when you upgrade.
- Keys that ordinary users create now expire after the node's `key_ttl_days` (180 by default),
  as do keys issued by `ohm identity recover`. They used to last forever, or until any date the
  user chose. A longer expiry is refused. Keys that exist already, and keys an admin creates,
  are unchanged. The account page and `ohm identity keys create` show when a new key expires.

## [0.17.2] - 2026-12-28

### Fixed

- On nodes that use local storage, requests sent at the same time with one API key no
  longer fail at random. Private records could be reported as not found to the person who
  created them. Local storage now replaces a file in one step, so nothing reads it half
  written.

### Security

- A revoked API key or browser session now always stays revoked. Before, a request that
  was in progress with a key at the moment it was revoked could make the key valid again.
  If you revoked a key on an earlier version, check that it still shows as revoked, and
  revoke it again if it does not.
- Updated pypdf to 7.4.2 to fix CVE-2026-150312, where a crafted PDF could use up the
  node's memory. Removed streamlit, which nothing used. It was the only reason pillow was
  installed, and pillow has a known problem with no fixed release yet (CVE-2026-137940).

## [0.17.1] - 2026-12-21

### Added

- The footer of every page now says which release is running (#704): `v0.17.0 · 9ff79be`, the API's version and the build commit. The web app and the API roll out separately, so each is read from where it is served: the web build from `/build-info.json` and the API's from a new, public `GET /v1/api/utility/version` (just `version` and `build`, with none of `/health`'s storage details). If the two are on different builds, the footer shows both and flags it, so a deploy that reached one and not the other is visible instead of a mystery.

### Removed

- The "Spaces in view" sheet on the home page (#702). Any touch of the map (a drag, a scroll-wheel zoom, a key press) raised a grid of facility cards over up to 70% of the screen, covering the map the reader had just reached for. The map now just moves. The Facilities page still lists the spaces in view under its map.

### Fixed

- The footer's "OpenSource" link pointed at a different repository (`binaryLady/OHM`); it now points at this project, `helpfulengineering/supply-graph-ai`, on the branch the build came from.

## [0.17.0] - 2026-12-20

### Added

- The network map now lets you draw a box and list the workshops inside it (#697). Press **Select area** on the Map view and drag; the list becomes exactly what is inside the box and stays that way while you pan and zoom, until you press **Clear area**. **Use this view as the area** makes the same selection from what the map is showing, with no drag, so it works from the keyboard. The box is saved in the page address as `?area=south,west,north,east`, so a link shows the same selection, and the existing filters still apply on top.
- The network page has a **Near me** action (#698). With your permission, it lists the spaces within a chosen distance of you, nearest first with the distance on each card, in both the List and Map views; the Map also draws where you are and the radius. The distance is 5 to 250, in kilometres or miles. Your location is held in the page's memory only. It is never put in the address, in browser storage, or in a request, and it is forgotten on Clear, on leaving or reloading the page, and after ten idle minutes. When the browser can't or won't share location, the page says why in one sentence and stays usable. Near me and a drawn area replace each other.

## [0.16.2] - 2026-12-19

### Fixed

- Settings → Session now says why the node refused a pasted API key, and keeps saying so (#649). Before, a refused paste ended with "No API key in this session.", as if the key had never been stored, and the field was already cleared. The page now shows the node's reason and tells the cases apart: not recognised (including a key id or the CLI's `Token (store now, shown once):` label pasted with the secret), revoked, expired, and not shaped like a key. The message stays until you save another key or press **Clear session**, which is now available after a refusal. Other 401s from the node's identity check no longer flash the raw error for a moment before the explanation appears.
- Seven `ohm` commands that failed on every call now run (#683): `package download-zip`, `package describe`, `okh download-file`, and `okh generate-jobs` `submit`, `status`, `events` and `wait`. Each stopped with `got an unexpected keyword argument 'strict_mode'` before sending anything, because the shared command decorator adds the LLM options to every command and these seven functions did not accept them. The `generate-jobs` commands are the ones the async-import guides tell you to run. `package download-zip` also now sends `OHM_API_KEY`, as the other commands do (#664). A new test walks the whole command tree and fails if any command declares an option its function cannot take, so an eighth cannot ship unnoticed.
- `ohm okh set-compatible-manifests` now works (#684). It failed on every call before sending anything: its two helpers took a `cli_ctx` argument that nothing passed, and it read a `server_url` the CLI context does not have. It now uses the shared client, so it also sends `OHM_API_KEY` on both the read and the write, and a refusal from the node is reported with the node's reason. Replacing the list, `--add`, `--remove` and `--clear` each checked against a real node.
- The `ohm` CLI now reads `OHM_SERVER_URL`, the variable the help text, `.env.example` and the docs already named (#685). Before, nothing set the server address except `--server-url`: the code looked for a different name, `OME_SERVER_URL`, a leftover from the project's earlier name, and the flag's built-in default overrode it anyway, so the documented variable quietly sent every command to `localhost:8001`. `OME_SERVER_URL` is retired and now ignored, with no alias; `--server-url` still wins over the variable. If you exported `OME_SERVER_URL`, rename it.
- Facilities pulled from a followed peer with `ohm federation okw-sync` are now owned by the node's root account and shared the way their publisher shares them (#686). Before, every pulled facility was stored private with no owner, the defect #667 fixed for designs: it was missing from every list, and nobody could change, share or delete it. A catalogue entry whose visibility this node does not recognise is refused rather than guessed at. Facilities already pulled by an earlier release stay private and unowned; pulling again does not replace them.
- CI now runs the same ruff, black and bandit as a contributor's machine, from `uv.lock`, instead of installing the newest release on every run (#687). Ruff was in no manifest at all, so a ruff release could turn `main` red with no change in the repo, and `make lint` used whatever ruff was on the contributor's PATH. All three are now pinned in the `dev` extra (`uv sync --extra dev`, as `CONTRIBUTING.md` already says), and a parity test fails if a workflow installs a package on top of the sync. `make lint` also checks `tests/`, as CI always did, so a lint error there no longer passes locally and fails in CI.
- Settings → Matching rules now says when a button's call fails (#688). **Reload from disk**, **Export**, **Check processes**, **Reload processes** and **Check file types** showed nothing on failure: a forgotten API key (401), a refusal (403) and a server error (500) all looked like a button that stopped spinning. Each now shows the server's reason beside the buttons, and a 401 or 403 also raises the usual "connect an API key" prompt.

## [0.16.1] - 2026-12-18

### Changed

- The public docs are reorganised by job (a landing-page router, six task tabs with hub pages) and gain eight operator guides: connecting to other nodes, curated lists, asking workshops for a quote, roles and permissions, security modes, upgrading and backing up a node, troubleshooting, and the `ohm` CLI (#668). Several document current defects, tracked in #663 to #667. A docs-status test (R10) now requires each tab hub to link every page in its tab.

### Fixed

- Generating an OKH manifest from a GitHub URL now reads the repository's README (#662). A function-local `import base64` made the earlier README decode raise `UnboundLocalError`, which a bare `except` swallowed, so the README was silently dropped from every GitHub-sourced generation. Surfaced by ruff 0.17's F823 once CI could install dependencies again.
- Importing from GitHub no longer invents a project when the GitHub API call fails (#663). It used to fill in a placeholder description, an MIT licence, a "Mock Project" README and a LICENSE file and report success; now the import fails with the reason (rate limit, token rejected, repository not found, or GitHub unreachable). Designs imported by earlier versions while GitHub was refusing requests may carry that placeholder data.
- The `ohm` CLI now sends `OHM_API_KEY` as a bearer token with every request to the node's API (#664). Before, only `identity` and `federation lists` did, so `okh`, `okw`, `match`, `storage` and the other commands were refused with `401 Missing authentication token` by any node that needs a key for writes, which includes every node made by the installer. One `auth_headers()` helper replaces the two private copies in `identity` and `federation`.
- `/health` no longer reports `ok` when a saved storage configuration exists but cannot be used (#665). When the saved settings can't be decrypted (the encryption secrets changed), are unreadable, or have an unknown schema, the node still starts on its environment's storage as before, but `/health` now answers `"status": "degraded"` with the reason in `storage.config_error`. It stays HTTP 200, so container health checks and the installer are unaffected.
- The installer now keeps the secrets it mints and reuses them on a reinstall (#665). The admin key and the encryption pair are saved in `~/.ohm/<name>-secrets.env` (0600, outside the mounted data directory; `OHM_SECRETS_FILE` moves it), so removing the containers and running `install.sh` again brings back the same node, with its saved storage settings still readable. It refuses to mint a new pair over a data directory that holds saved storage settings and has no secrets file (a node installed by an older installer): pass the pair it already runs on once, as `OHM_ENCRYPTION_SALT`, `OHM_ENCRYPTION_PASSWORD` and `API_KEYS`.
- `ohm system health` now reports on the node it is pointed at (#666). With the node unreachable it fails instead of falling back to checking itself and printing "System is healthy". `ohm system ping` now takes its host and port from `--server-url` (the scheme's default port when the URL has none; `--port` still overrides) and exits non-zero when it cannot connect.
- Designs pulled from a federated peer are now owned by the node's root account and shared the way their publisher shares them, instead of being stored private with no owner (#667). The signed catalogue record gains a `visibility` field (`followers` or `public`), so a pulled design shows up in **Designs** and can be managed with the node's root admin key. Records from nodes that predate the field are stored as `followers`. Designs pulled by earlier versions stay private and unowned.
- The sign-in, register and recover forms now show the server's reason for a refusal ("Username or password is incorrect", "That invite has expired.", "That recovery code is not valid", "Too many attempts…") instead of "This action needs an API key" (#669). The generic 401/403 wording is written for requests that carry a key, and these three routes are unauthenticated, so it sent people looking for an API key problem that did not exist.
- Settings → LLM: the Runtime panel now refreshes after you save a key, make a provider active, or delete one, and is no longer kept in the browser's persisted cache (#670). Before, it showed the old model as unhealthy next to a stored record of the new one, for up to an hour and across page reloads, so an operator who had fixed a bad model could not tell the fix had worked.
- Settings → LLM can now change the model without re-entering the API key (#680). New `PATCH /api/llm/credentials/{provider}` (`{"model": ...}`) keeps the stored key and applies the model to the running service; the form pre-fills the model from the stored credential and offers **Save model** when only the model changed. Also fixed: activating a stored provider ("Make active", `ohm llm providers set`) and the **Test** button used the service default model instead of the stored one; `ohm llm providers set --model` printed the model but never saved it; and re-saving a key with a blank model field erased the stored model.

### Security

- Frontend lockfile updated for three advisories that were failing the dependency audit on `main` (#650): `react-router` 7.18.3 → 7.18.8 (GHSA-2rq8-3rm6-2w8f, GHSA-qhgm-jj2j-75wj, GHSA-mjj8-rxh9-q8f5), `ws` 8.21.3 → 8.23.4 (GHSA-37g9-w4hg-h9qr), and `semver` 7.8.5 → 7.8.6 (GHSA-rfgr-cjwv-66j6). Lockfile only, within the ranges already in `package.json`; no direct dependency changed.

## [0.16.0] - 2026-11-17

### Added

- An operator can set who may register on a node to open, invite, or closed
  (#568). Unset, the security mode still decides: peacetime and crisis are open,
  shielded is closed. A stored choice overrides the mode. The public security
  policy reports the value in force, and the register page follows it.
- An admin can mint, list, and revoke invite links (#569). A link is multi-use
  until it expires, is revoked, or reaches an optional use limit. On an
  invite-only node, following the link registers a member. The register page
  names the node and who runs it.
- An admin can grant `coordinate` on this node (#573). The grant lasts 180 days
  in every mode, and the expiry is shown when it is issued. A coordinator can
  mint and revoke invites and see the member inventory, and cannot reconfigure
  the node or read a private record.
- An organisation's admin can affiliate a member, see when it expires, renew
  it, and unaffiliate them (#578), from the API, the CLI (`ohm identity
  affiliate`), and Settings → Organisations. The grant lasts as long as the
  security mode allows. A member with one affiliation publishes new records,
  including Save from Generate, for that organisation; with several, they choose.
  A design synced to another node still names the organisation.
- A collection zip carries each design's provenance, including the organisation's
  evidence chain (#579). Import restores it, and the organisation shows as
  verified or unverified by the same check a synced design uses. Visibility is
  not in the archive: imported designs take this node's default. A zip written
  before this change still imports.
- A node admin or an organisation admin can publish a curated list of pinned
  designs (#580). The list is one signed document of its current membership.
  Peers fetch it and check the signature offline. A private or members design
  cannot be put on the list. The list has a page, and `ohm federation lists`
  publishes and edits it.
- A node admin can subscribe to a peer's curated list (#581). Sync pulls
  that list's designs and nothing else from that node, and a pin the publisher
  adds arrives on the next sync. `ohm federation lists subscribe` and the lists
  page do the same thing. Unsubscribing stops the pull and leaves stored designs
  in place.
- A subscribed list that bumps or drops a pin leaves the old design in place
  (#582). The old pin is labelled superseded, with the hash that replaced it,
  or removed from the list. `ohm federation lists marks` reads those labels.
  Nothing on the subscriber is deleted because a list changed.
- A node that receives a design checks the organisation's evidence chain offline
  (#588). A chain that holds is shown as verified, on the record and from
  `ohm okh provenance` / `ohm okw provenance`. A missing, tampered, or
  expired-at-signing chain is kept and shown as unverified, including a record
  that never carried one. Unverified means this node could not check.
- The owner of a design or facility can add or remove its organisation after
  the record exists (#589), from the record, the account page, and `ohm okh
  attribute` / `ohm okw attribute`. Adding it needs the same affiliation as
  publishing a new record, and stores the same evidence chain. Removing it
  does not. The content hash does not change.
- A top-level People area for Invites, Members, and Organisations, with
  Settings regrouped into Access / Node / Identity and short panel guides
  linking to the matching docs.

  People guides for [managing invites, members, and coordinators](/docs-site/docs/guides/manage-people.md)
  and [publishing for an organisation](/docs-site/docs/guides/publish-for-an-organisation.md),
  with PanelGuide links retargeted off the adjacent self-host / add-a-design pages.

### Changed

- Publishing for an organisation requires a current affiliation (#577).
  `on_behalf_of` is accepted only when the caller holds a space-scoped `publish`
  grant from that organisation's admin. A missing identity, an unaffiliated
  organisation, an expired or revoked grant, free text, and an unclaimed DID are
  refused, and nothing is stored. The publisher signs the provenance; the
  organisation's key is not used. The facility form and the JSON create page
  offer the caller's affiliations, and a lapsed affiliation can be saved without
  the organisation in one click.
- The published guides describe who may register, a coordinator's reach,
  publishing a design for an organisation, and subscribing to a curated list
  (#638). An operator's registration setting overrides the security mode.
- Frontend release audit scopes to production dependencies (`npm audit
  --omit=dev`): `shadcn` moved to `devDependencies` so the gate matches what the
  Next standalone image can load (#658). Dev-tool advisories remain via
  Dependabot.

## [0.15.1] - 2026-11-02

### Fixed

- Maps of Making facilities show on the network again (#636). The directory
  republished its vocabulary, and the query still asked for the old type, which
  matches nothing and was cached as an empty result.

## [0.15.0] - 2026-11-02

### Added

- The generation canary corpus gains its first electronics repository with ground
  truth, `mitra42/frugal-iot-hw-sensor` from #561 (#563). The baseline report now
  scores version, manufacturing processes, BOM file and file roles against ground
  truth, and tracks known defects as expected failures that flag themselves once
  fixed.
- A signed-in designer can save a generated design to this node. It is stored
  private, and the generation record is kept beside it so the record page can
  open that view again. The design's content hash is unchanged.
- The home page's Getting started section now has a second path, **Add your
  design**, leading to Generate, alongside the steps for finding something to
  build (#567). A new [For designers](https://www.openhardwaremanager.org/docs/guides/for-designers/)
  guide explains that a designer becomes a member of an existing node and installs
  nothing; running a node is for organisations.
- Members sign in with a username and password. The browser keeps the session
  in a cookie. Registering on the website no longer returns an API token. The
  command-line registration still does, for one release.
- Recovering an account sets a new password and signs the browser in. Signup
  shows only the recovery code, with a download and a confirmation before
  continuing. A token for a script is created from the account page.
- Signing up from Generate stays on the page, so an edited result and the
  repository address are still there afterwards. The form names the node and
  who runs it.
- A fourth visibility level, `members` (#574): visible to every account signed in
  to the node, never entered in the federation catalogue or sync. Settable through
  the API, `ohm okh|okw visibility set`, and the visibility control in the web UI.
- Match against this node's member facilities only (#575): tick "This node's
  members' facilities only" on the Match page, send
  `network_filter: {"members_only": true}` with a match, or pass
  `ohm match requirements --network-members`. Only facilities created by the
  node's enabled person accounts are candidates; synced and Maps of Making
  facilities are left out.
- Design list cards and rows show each design's visibility as a badge —
  Private, Members, Followers or Public (#576).
- Change the visibility of many designs or facilities at once: `POST /api/okh/visibility` and `POST /api/okw/visibility` take a list of ids and report, per id, whether it was changed, isn't yours, or wasn't found. `ohm okh|okw visibility set` accepts several ids.
- Facility cards on the facilities list and map show each facility's visibility
  (#576). `GET /api/okw/spaces` returns `visibility` per space — the level for a
  local facility, null for Maps of Making.
- List only your own records, shared or not (#576): `mine=true` on
  `GET /api/okh`, `GET /api/okw` and `GET /api/okw/search`, and `--mine` on
  `ohm okh list-manifests` and `ohm okw list-facilities`.

### Changed

- The account page lists every design and facility you created, shared or not, with its visibility, and changes the visibility of the ones you select in one step, showing who will receive them before it applies.
- Changing a design's or facility's visibility now shows who will receive it at
  the new level, and applies only when confirmed (#576). Picking a level in the
  web UI no longer changes it immediately.
- The dependency audit no longer fails unrelated pull requests (#594). PRs audit
  only when they change dependencies; a daily audit of `main` reports drift as
  one tracking issue; releases always audit; Dependabot opens grouped Python
  security PRs. `make audit` runs the same check locally against the lockfile
  (all extras), which also surfaced and fixed mkdocs-material PYSEC-2026-3864
  (9.7.7) in the docs extra.
- `make audit` now also audits `frontend/package-lock.json`, failing on high and
  critical npm advisories (#601). It runs under the same rules as the Python audit:
  on PRs that change frontend dependencies, daily on `main`, and on every release.
  Dependabot opens grouped npm security PRs as well.

### Fixed

- The Generate editor keeps process requirements and TSDC codes in line with the
  process list as you edit, so a process you remove is gone from the downloaded
  YAML and JSON and from what "Find who can build this" matches on (#562, #561).
  TSDC codes are now shown read-only under the processes.
- Saving an OKH manifest now derives `manufacturing_specs.process_requirements`
  and the process codes in `tsdc` from `manufacturing_processes`, whichever
  client saves it, so a removed process no longer lingers in the other two
  (#562). Detail on kept processes and codes that are not process codes are
  preserved; records received over federation are stored as their publisher
  signed them. `POST /api/okh/normalize` and `ohm okh normalize` apply the same
  rule without saving.
- Generation recognises electronics design drawings (#563, from #561): a file named
  as a schematic (`SCHEMATIC.pdf`, `power-supply-schematic.png`) or a PCB layout
  (`PCB-LAYOUT.pdf`) is categorised as a design file wherever it lives, and
  KiCad schematics (`.kicad_sch`) by their extension. These used to fall through
  to the default category at confidence 0.3.
- The review form explains the bill of materials (#564, from #561): what it is,
  the parts needed to build the design, and which file it was read from.
- Generated designs carry their bill of materials (#564, from #561). The BOM file
  is linked as `bom.external_file`, assembly-service exports such as
  `BOM_JLCPCB.csv` are recognised, and KiCad and JLCPCB CSV exports are read into
  components (quoted fields, parts named by value, quantity from the designator
  count when there is no quantity column). Web and API generation now embed the
  full component list in the manifest; the CLI keeps writing it to a separate
  file unless `--unified-bom` is given.
- Generation keeps only manufacturing processes the taxonomy knows (#564, from
  #561). A phrase used to be kept, title-cased, when it merely contained a word
  like "bend" or "cast"; those invented processes are now dropped, and a known
  process is recorded under its taxonomy name.
- Generation no longer adds Sheet Metal Forming to a design because its
  documentation says "sheet", as in "see the data sheet" (#564, from #561). The
  word on its own is no longer a process alias, and a process code found in text
  counts only when written as a code (`SHEET`); "sheet metal" still matches.
- Generation no longer invents a version (#564, from #561). The version is read
  from a release or tag, a root version file (`VERSION`, `package.json`,
  `pyproject.toml`, `library.properties`) or a KiCad project's title-block
  revision, and its source is recorded in the provenance file. The LLM can no
  longer set it, and the `1.0.0` defaults are gone: with no declared version the
  field is left blank, with a quality note naming any version-like strings seen.
- Generate explains, in plain words, that generating with the language model needs an account on this node, with links to register and sign in and a button to generate the same address without the language model. It used to show the API's "Pass Authorization: Bearer <token>" message (#561).
- Updating a design or facility no longer drops its owner (#623). The first edit
  erased the record's creator, so a private record became unreadable and
  uneditable even by the person who made it. Records damaged before this fix
  are not restored automatically.

### Security

- Changing a record's visibility (`PUT /api/okh/{id}/visibility`,
  `PUT /api/okw/{id}/visibility`) or a facility's disclosure
  (`PUT /api/okw/{id}/disclosure`) now requires owning the record (#590). Any
  credentialed caller — every self-registered account — could previously make
  another user's private record public. `GET …/visibility` now 404s for an
  anonymous caller on a private record, matching `GET /{id}`, instead of
  confirming the id exists. Ownership checks now also find manifests the
  catalogue skips (non-minimal ones), which previously refused their own creator
  on update, delete and visibility changes.
- Dependency security bump (#594), clearing 99 advisories that pip-audit reports
  against the lockfile: aiohttp 3.14.5, certifi 2026.10.23, dnspython 2.9.1,
  geopy 2.5.0, gitpython 3.2.1, multidict 6.9.1, pillow 13.0.0, pyasn1 0.6.5,
  pypdf 6.21.4, setuptools 84.2.1, tornado 6.6, urllib3 2.8.0, and black 26.10.1
  (dev).
- `POST /api/match` without a `network_filter` no longer matches against other
  users' private facilities (#595). The #503 fix scoped only the `network_filter`
  path; the default path drew its candidate pool unscoped and returned a private
  facility as a solution to any caller. `resolve_match_facilities` now takes a
  required `viewer`, so a caller has to state its scope.
- Frontend dependencies updated within their current major versions to clear every
  critical and high npm advisory (#601), including `next` 16.4.3, `zod` 4.6.7 and
  `shadcn` 4.23.0; the newer `shadcn` no longer pulls in the Express-based MCP SDK
  chain (`proxy-addr`, `body-parser`).
- The backend Docker image is scanned with Trivy again on every push to `main`
  (#604), reporting fixable high and critical vulnerabilities to code scanning
  under the category of the scan dropped in April, so its alerts, frozen since
  December 2025, are superseded rather than left open.
- Reads by id now follow the same rule as lists (#606). A signed-in account could
  fetch another account's private manifest or facility by id; the detail and
  visibility routes, `okh/from-storage`, `okh/harvest-parts`, `package/build`,
  match validation and reverse match now answer 404 to anyone the record would
  not be listed for. The main match by `okh_id`, which had no visibility check at
  all, gets the same rule.
- The facilities list and map (`GET /api/okw/spaces`) no longer show private
  facilities to other callers (#611). The browse surface built its local half
  without a viewer, so every visitor saw each private facility's name, location
  and website; it now follows the same visibility rule as the facility list.

## [0.14.1] - 2026-09-22

### Minor fixes to install.sh, such that it now checks host machine for docker installation, and if not present will install as per official docker installation instructions.

## [0.14.0] - 2026-09-21

### Removed

- **Breaking:** the combined `abandon_and_wipe` switch mode, over the CLI and the API
  (#543). Run from a separate process it erased the old storage while a running API
  was still serving from it (a live API's design count went from 1 to 0). It now
  answers 400 (API) or exits non-zero (CLI) with an explanation and changes nothing;
  `--wipe-confirm` and `--dry-run` are hidden but still accepted for that message.
  Until a guarded `ohm storage wipe` exists (#547), erasing old storage is manual.
- **Breaking:** `mode: "migrate"` over the API, the `migrate_storage_task` worker job,
  and `GET /api/storage/migration/{job_id}` (#543). The job never worked (it could not
  find its source storage), nothing called it, and it sent the destination's
  credentials through Redis as cleartext JSON. `ohm storage config set --mode migrate`
  is unchanged. Migrate over the API answers 400 and points at the CLI.

### Security

- Node-local state is no longer reachable as an object (#530). The identity model
  says private keys live "node-local, never in the object store", but the compose
  files mount one volume as the object root and keep the identity plane inside it,
  so a full walk of the store listed the plaintext signing keys and the saved
  storage configuration, and `--mode migrate` to a cloud provider (or a backup)
  copied them into the destination. The local provider now derives what is
  node-local from the node's own settings and neither lists it nor lets any
  operation read, write, delete or copy it, whatever the key (`..` segments,
  absolute paths and differently-cased names included). Layouts that keep the
  state outside the object root, like the installer's, are unchanged, and no
  provider loses any key name. The provider also now refuses keys that escape the
  object store; it used to join the key onto the base path unchecked. No API route
  passes a caller-supplied key to the storage layer, and the one service that
  derives keys from untrusted content already used `safe_key`, so this is
  defence in depth rather than a closed remote hole. Keys already copied to a
  destination by an earlier migrate or backup are not recalled: rotate any
  identity whose store was migrated or backed up from a compose deployment.

### Fixed

- The compose files did not set `OHM_STORAGE_CONFIG_PATH`, so saving storage
  settings from the UI wrote to a home directory the image does not create and
  failed. They now point it at `/app/storage/config/storage-config.json`, which
  is safe because the storage layer refuses to treat it as an object.
- The image defaults `OHM_FEDERATION_DATA_DIR` to `/app/storage/federation`, the
  path its own entrypoint already prepared. The application's default was under
  the user's home, so the two disagreed and every deployment file had to remember
  to override it. A bare `docker run` can now mint an identity.
- The web image reported `unhealthy` in `docker ps` for its whole life while
  serving normally: its `HEALTHCHECK` probed `localhost`, which resolves to
  `::1` first inside the container while the server listens on IPv4 only. It now
  probes `127.0.0.1`, and a failing probe reports why instead of an empty
  string.
- An unhandled exception under `/v1` answered a bare `text/plain "Internal
  Server Error"`: `/v1` is a mounted sub-app, so the exception handlers
  registered on the parent never saw it, and the client had no request id to
  find the log line by. It now answers the JSON error envelope, with the same
  request id that appears in the log. `HTTPException` and validation errors
  under `/v1` keep FastAPI's `{"detail": ...}` body, which the CLI reads.
- Minting an identity returned a 500 on a node made by `install.sh`. The
  installer never set `OHM_FEDERATION_DATA_DIR`, so the identity key store
  defaulted to a path under a home directory the image does not create. It now
  points at `<data dir>/federation` on the mounted volume, so the keys survive an
  upgrade alongside the space claims they sign for. Nodes installed by an earlier
  installer are not migrated.
- A node with nothing in it reported `okh_count: 1, okw_count: 1` on `/health`,
  listed one facility with an empty name, and told federation it held a design.
  Scaffolding writes a `.gitkeep` placeholder under each top-level prefix, and
  most readers counted it as an object while the OKH listing happened to reject
  it. One shared rule (`src/core/storage/placeholders.py`) now skips it in the
  health counter and in file discovery, which feeds both listings, matching and
  the federation catalogue. Whole-store operations (backup, transfer) are
  unchanged: they must see everything.
- The OpenAPI document declared the auth scheme as `apiKey` in the
  `Authorization` header, while the server requires `Authorization: Bearer
  <token>` and rejects anything else. A generated client, or the *Authorize*
  button in `/v1/docs`, sent what the document said and was refused. It now
  declares `http` / `bearer`. Authentication itself, and its error messages, are
  unchanged.
- The README, Docker Hub overview, the self-hoster guide, and `install.sh`'s
  own header all documented `curl ... https://openhardwaremanager.org/install.sh`
  — the bare apex host, which currently 404s. `www.openhardwaremanager.org`
  serves it correctly; the apex resolves to an unrelated domain-forwarding
  host and does not route to the app at all right now. Every documented
  command now uses `www` until that DNS is fixed — the redirect route itself
  (`frontend/app/install.sh/route.ts`) is host-agnostic and will serve the
  apex too the moment its DNS points here.
- A failed peer identify used to log `Could not identify peer at <url>: ` with
  nothing after the colon — an `httpx` connect/read timeout stringifies to
  `""`, so the message told an operator nothing about whether it was a
  timeout, a refused connection, or a bad response (friction log entry 12).
  It now includes the exception type and elapsed time, e.g. `ConnectTimeout
  after 13.1s`.

### Added

- Migrate detects drift and refuses to commit rather than trust a moving
  source (#546). Verifying the copy proves it matches what was read, not
  that the source held still while reading it — so the source is
  snapshotted (key, size, modified time, and an etag where the provider
  gives one) before the copy and again right after; anything added,
  changed, or removed in between refuses the switch, naming what moved,
  rather than committing on a copy that can no longer back up its own
  "verified". Re-running once the source is quiet just works — the refusal
  leaves no state behind to get stuck in. A successful migrate now also
  reports the exact cutoff after which a write to the old backend is not
  in the new one.
- Restart-pending state, and one switch at a time (#545). A restart is
  "pending" precisely when a *running* API's marker (#544) names a different
  backend than the saved configuration. `ohm storage config set` — any mode,
  and whether run from the CLI or the panel/API's own inline switch — now
  refuses while one is pending, naming what is live, what is saved, and since
  when, rather than letting a second switch silently overwrite a first one a
  running API never picked up. `GET /api/storage/config` gains a `runtime`
  block and `/health`'s `storage` block gains `restart_required` (no admin
  credentials needed for the latter — it is as safe to expose as the rest of
  `/health`). Every successful CLI switch or migrate now ends with a boxed
  reminder to restart, or, with no API running, that the next start applies
  it.
- `ohm storage status` (#544): whether an API is running and what it is actually
  serving, read from a local heartbeat marker rather than an HTTP call — the CLI
  has no way to authenticate to the API. Reports `running` / `stale` / `absent`,
  and flags when a running API is on a different backend than the saved
  configuration (a restart is pending to apply it). The marker fails closed: one
  that cannot be parsed reads as `running`, never as safer-looking `absent`.
  `--forget` clears a marker already showing `stale`; it refuses while the marker
  still looks running. The marker is node-local state, like the saved
  configuration beside it, and is invisible to a storage walk (migrate, backup).
- CI starts the web image and the API image and requires Docker to report each
  one `healthy` (`scripts/wait_container_healthy.sh`). The web image was not
  built by any CI job before, and no job looked at container health state.
- `make install-check` / `scripts/install_check.sh`, run by CI on every PR: the
  real `install.sh` against images built from the tree (served through a
  throwaway local registry, so the installer is untouched), then the node it
  made is used. It checks that both containers report `healthy`, the web UI and
  the admin key work through the proxy, the API port is loopback-only, storage
  is on the mount, an empty node counts 0 designs and 0 facilities in health and
  both listings, the served OpenAPI document declares http bearer, an identity
  can be minted, its key lands on the mounted directory, and it survives
  recreating the container. Calibrated against four known-broken variants (the
  unfixed installer, the unfixed web image, the API bound wide, an API image
  from before the placeholder and OpenAPI fixes), each failing exactly its own
  checks.
- `tests/parity/test_home_rooted_defaults.py`: every `Path.home()` default in
  server code must be declared, and the override it names must be set by the
  installer and the compose files; the image's own default must agree with its
  entrypoint; and in every compose layout the node's real state must be
  unreachable through the object store.
- Standalone, guarded `ohm storage wipe` (#547), the replacement for the
  combined switch-and-wipe mode retired in #543. Same echo guard and
  `wipe_storage` as before; what changed is when it can run. It refuses to
  erase a backend that is: pending a restart (#545), the saved
  configuration, the environment-configured backend when nothing is saved,
  or what a running API's marker says it is live on (#544) — an unreadable
  or ambiguous marker refuses regardless of the target, the same
  fail-closed rule the marker itself follows; a stale one does not refuse,
  since that is what staleness means. `--dry-run` reports what would be
  destroyed and deletes nothing. The documented sequence: switch or
  migrate, restart the API, confirm it is healthy on the new backend, then
  wipe the old one.
- A restart-pending banner on `/settings/storage` (#548): when the saved
  storage configuration differs from what the node is actually running,
  the panel now says so, naming both sides, instead of only the CLI and
  the API knowing. The inline panel switch is unaffected — it still
  applies at once and never leaves anything pending. Also regenerates
  `frontend/src/api/generated/schema.d.ts` to pick up the `runtime` field
  #545 added to `GET /api/storage/config`, which was missed when that
  slice shipped.
- CI now checks what a visitor actually gets, not just what the container
  reports. A new `verify-published-surface` job (#557) runs after every
  release: `install.sh` from `www.openhardwaremanager.org` against its
  published checksum (hard gate), the same from the bare apex host (warns
  only — known broken by DNS, not code, see #556), and the docs site plus
  `/healthz` on the public domain after an actual deploy. Every existing
  post-deploy check talks to the raw Azure Container App hostname, which
  is exactly why the apex install.sh regression (#556) went unnoticed: the
  app was healthy and the release was correct, and DNS routing to it broke
  anyway, outside anything CI looked at.
- Claim space guidance, closing friction log entry 08: helper text on both
  fields, a real `did:key:z6Mk…` format example, client-side validation that
  keeps an obvious typo from reaching the server, the admin DID prefilled
  from the session's own identity (or a "mint a person identity for me"
  action when the session has none — the bootstrap admin key's actual
  state on a fresh install), a "generate a new space DID" action instead of
  requiring one up front, a plain-language confirmation step naming exactly
  what will be bound before TOFU takes effect, and a link to `/v1/docs` for
  anything the form doesn't cover.

  Also closes the second half of entry 07: the storage panel's "Change
  backend" path field suggested `~/ohm-data`, which fails validation on
  every install — the image's unprivileged user has no home directory, so
  `~` expands to a parent that doesn't exist. The field now suggests the
  currently active path (or a real mount-backed one) instead.

### Changed

- The API guide now says the paths in `/v1/openapi.json` are relative to the
  `/v1` server URL. That was correct OpenAPI all along, but read by hand it looked
  like paths that 404; `tests/api/test_openapi_contract.py` now pins it.
- The storage documentation now says what a background worker does when the
  backend changes: it takes its storage from its own environment, never from the
  saved configuration, so after a switch its environment must be updated and the
  worker restarted (restarting alone changes nothing). It also records that
  `--mode migrate` requested over the API currently fails — the job cannot find its
  source storage and changes nothing (#539) — and that the CLI's migrate works.
- Corrected the storage documentation. It said the API applies a switch made from
  the CLI "at once" (it does not: the CLI is a separate process, so a running API
  keeps serving from the old backend until restarted) and that a backend change
  needs the worker's environment updated and the worker restarted (no background
  job uses the object store). It now says both accurately, warns that
  `--mode abandon_and_wipe` from the CLI erases storage a running node is still
  serving from, and that a command-line migrate leaves writes made until the restart
  behind. Design work is in #539.

## [0.13.0] - 2026-09-17

The security pass. A node reachable by strangers had no known anonymous
mutation surface before this release; after it, it does not — the epic that
gates the next stage of federation work (making it safe to turn on). A
build-time ratchet (`tests/parity/test_auth_ratchet.py`) found the scope by
asking the question of every mutating route at once rather than one surface
at a time: 59 routes across packages, assets, supply-trees, OKH ingest,
match/rules, and OKW/convert/rfq resolved no authorization dependency
whatsoever. That list is now empty, and the ratchet fails `make ready` on
any future regression rather than waiting to be audited by hand again.

Several fixes here are backward-incompatible by design, which is why this is
a minor rather than a patch release: two filesystem features now fail closed
behind a setting that must be configured before they work at all, and a
credentialed writer who previously could edit or delete *any* record on the
node now can only touch their own.

### Security

- **Every mutating route that resolved no authorization now does, or is
  declared exempt with a cited reason.** The full 59-route surface: package
  build/push/pull/delete/pin/download-zip, the asset surface
  (create/update/delete/triage/claim-component), supply-trees and saved
  solutions, OKH ingest/generation, `taxonomy/reload`, `okh/scaffold`, the
  match/rules routes, `rfq/generate`, and the okw/convert tail. Each route
  either gained `require_write`/`require_admin` or was verified — by reading
  the handler, not guessing from the route name — to persist nothing and
  moved to a declared-exempt list.
- **Write ownership is now enforced, not just write authentication.** Any
  credentialed caller could previously update or delete *any* OKH manifest,
  asset, or OKW facility on the node, and merge repair-doc content into any
  manifest by id — holding *a* credential was never the same as owning
  *that* record. `PUT`/`DELETE` on all three domains, plus the two OKH
  repair-doc routes, now check `ViewerScope.owns(...)` and refuse with
  `403`; an unattributed legacy record refuses everyone, including its own
  creator, rather than treating "nobody" as "anybody." Admin gets no
  bypass, matching the same rule already applied to reads.
- **Two routes leaked private records to any authenticated stranger, not
  just anonymous callers.** `okh/from-storage` and `okh/harvest-parts`
  returned a manifest's full content with no visibility check at all; a
  credential proved the caller was *someone*, not that they could see *this*
  manifest. `POST /match` and `/match/facility` returned private OKW
  facility contact details the same way. All four now enforce the same
  visibility rule `GET /{id}` already does, 404ing rather than confirming
  the record exists.
- **Assets had no visibility plane at all** — every asset read was
  anonymous and unscoped. Assets now carry creator attribution and are
  readable only by whoever created them; there is deliberately no way to
  share one, since nothing was asking for that capability.
- **Two arbitrary-filesystem write/delete sandboxes.** `okh/scaffold`
  (+`cleanup`) and `package/pull` each resolved a caller-supplied path
  directly, with nothing constraining where it could point — a write or
  delete anywhere the API process could reach, for any credentialed caller.
  Both now fail closed against a dedicated `SCAFFOLD_OUTPUT_ROOT` /
  `PACKAGE_PULL_OUTPUT_ROOT` setting: unset, the feature (or, for package
  pull, only the caller-directed part of it) refuses rather than falling
  back to "anywhere the process can write."
- **CORS could not represent its own dangerous configuration.**
  `allow_credentials=True` beside a wildcard `CORS_ORIGINS` made the
  middleware echo the caller's own `Origin` instead of sending `*` —
  individually approving every origin on earth for credentialed
  cross-origin requests. `allow_credentials` is now derived from the
  configured origins rather than set independently, so the pairing is
  unrepresentable rather than merely unused.
- **The API port now binds loopback by default**, on both the installer
  and `docker-compose.yml`/`docker-compose.federation.yml` — a node
  installed on a laptop joining an untrusted network no longer publishes
  its write surface to it. The browser never needed this port; the web
  container proxies `/v1` itself. Set `OHM_API_BIND`/`API_BIND=0.0.0.0` to
  reach it from another machine, deliberately.
- **`gitpython` bumped to 3.1.62**, fixing PYSEC-2026-3982/3983/3984. A
  transitive dependency of `streamlit`, not imported by application code.

### Fixed

- **`POST /match/validate` had never once returned a successful
  validation.** Two bugs stacked: it loaded manifests via a fixed storage
  key `okh_service.create()` never actually writes (always a miss), and the
  validator it pulled from the domain registry was a legacy sync stub whose
  `.validate()` hardcoded `return True` behind an incompatible signature.
  It now loads via `OKHService.get()` — the same path every other
  OKH-reading route uses — and calls a real, working validator.
- **`DomainRegistry`'s async-validator auto-wrap never worked from any real
  caller.** Its sync bridge refused to run inside an already-running event
  loop, which every real caller is, so all 8 live registration sites had
  quietly worked around it by registering a sync stub instead. The auto-wrap
  is retired; manufacturing now registers its real, working validator
  directly.
- **A private OKW facility was still matchable.** `POST /match` and
  `/match/facility` never passed a viewer into `OKWService`'s read path, so
  visibility was enforced everywhere except the one place it mattered.
  Reverse matching (asking what a facility can make, by id) is scoped the
  same way `GET /api/okw/{id}` already is — `404`, not `403`, so the
  response doesn't confirm the id exists.
- **A record created anonymously outside production vanished from every
  listing, including for the person who just created it.** With writes
  unenforced in development, an unauthenticated caller now resolves to a
  stable local identity that owns what it creates and can read it back,
  rather than "nobody" — which is also what let assets be owner-scoped at
  all without breaking every local dev flow.
- **Generating a manifest with LLM enrichment took far longer than
  necessary.** Eight sequential model calls to fill five fields, chunked to
  a fixed 4,000-token constant regardless of the model's actual context
  window. The request is now sized to the model. (Visible for the first
  time in 0.12.2, once the worker loop-affinity fix stopped silently
  skipping the layer after the first generation.)

### Changed

- **Saved supply-tree solutions are no longer durable objects.** A routing
  convenience (persisting a match result so the supply-tree explorer had an
  id to load) had grown into durable storage of who searched for what,
  readable by anyone holding the id, with a browse page and eleven derived
  projections on top — none of it chosen. A match result is now
  client-held and session-bounded; it leaves OHM via CSV/JSON export or an
  RFQ, both of which already worked from the request body directly. 16
  supply-tree routes, 15 storage methods, and the `solution` CLI group's 9
  commands are removed.

## [0.12.2] - 2026-09-01

The LLM layer now actually runs in production. It had not been, and three
separate causes were hiding behind one symptom — a node reporting "no provider
is configured" while holding a valid, readable credential.

### Fixed

- **Only the first generation after a worker restart used the LLM.** Every job
  after it reported "no provider is configured" while a valid, readable
  credential sat in storage — the reason the earlier fixes below changed nothing
  on a deployed node. The cause is the worker's process model, not the
  credential logic. Each Celery task calls `asyncio.run`, which closes its event
  loop on return, while the services are process-wide singletons that outlive
  it, holding aiohttp clients bound to that dead loop.
  `OKHService._initialize_dependencies` skips `configure()` when storage is
  already configured, so the second task inherits a service that reports itself
  ready and can read nothing. The read that failed was the LLM credential
  lookup, and `_stored_key` swallows its exception at `DEBUG`, a level
  production never emits — so the node reported the credential as absent. Tasks
  now rebuild those singletons on their own loop.
- **Generation now uses the provider chosen in Settings.** The active-provider
  record added in 0.12.1 was read by the credential listing and by startup
  activation — but not by the code that decides whether an LLM runs. That path
  resolved `LLM_DEFAULT_PROVIDER` instead, and an explicitly named provider is
  tried **alone**, without fallback. So a node with a stale
  `LLM_DEFAULT_PROVIDER` naming a provider it had no key for showed
  "anthropic [active]" in Settings and reported `not_configured` on every
  generated design. Precedence is now the request, then the recorded choice,
  then the environment — which is what the guide has always described.
- **A failed startup credential load is retried.** Activating a stored
  credential ends in `provider.connect()`, a network call. If it failed at boot,
  nothing tried again for the life of the process. Stored credentials are now
  loaded on demand, once per process, and never fatally: an LLM is optional and
  generation still degrades to heuristic extraction without one.
- **A credential the node cannot decrypt is no longer reported as working.**
  Everything the Settings panel showed about a stored key — provider, model,
  masked key, `configured`, `is_active` — is plaintext metadata stored beside
  the key, so all of it survived a change of encryption material that the key
  itself did not. A node that came back with a different
  `OHM_ENCRYPTION_SALT`/`OHM_ENCRYPTION_PASSWORD` listed the credential as
  stored and active while the runtime could load nothing. The credential list
  now carries `readable`, proved by actually decrypting, and Settings marks such
  a row **unreadable**, explains that the key must be saved again, and does not
  offer to activate it.
- **The one log line that explained an activation failure printed nothing.**
  `InvalidToken` carries an empty message, so a failed decrypt logged
  `Stored anthropic credential could not be activated: ` and stopped. Loading
  an undecryptable credential now raises a `CredentialUnreadableError` that
  names the cause and the fix, and the log line records the exception type.
- **An unreadable credential is distinct from a missing one.** Both were
  reported as `None`, which made "cannot decrypt" indistinguishable from "never
  saved" and sent operators to fix the wrong problem. `POST
  /api/llm/credentials/{provider}/test` answers `409` with the reason instead
  of a 500, and `ohm llm providers set` prints it rather than failing with a
  stack trace.
- **`ohm llm providers set` pointed at a command that does not exist.** With no
  credential stored it advised running `ohm llm credentials set`, which has
  never been a command — credentials are written through Settings or the API,
  and the CLI only reads them. It now says so.

### Added

- **`scripts/diagnose_llm.py`** — a read-only, in-container report of why a node
  will or will not use an LLM: the stored credentials, whether each one actually
  decrypts, and the availability answer generation itself uses. Keys stay
  masked. It exists because answering that question previously meant pasting a
  long `python -c` one-liner into a container console, and consoles mangle
  quoting. Run it in **every** container that generates: with `JOBS_ENABLED=true`
  the work happens in the Celery worker, whose answer the API's does not
  describe.

### Security

- **`tornado>=6.5.8`** for GHSA-wwv5-g3v4-889x and GHSA-8423-8fgw-73vq.
- **`pypdf>=6.16.1`** for CVE-2026-84309, CVE-2026-84310 and CVE-2026-84311,
  found by running `pip-audit` locally rather than waiting for the CI gate to
  report them separately.

### Notes

- The interface tour — themes, keyboard model, accessibility, responsive
  behaviour and the route table — moves from `README.md` to
  [The web interface](docs-site/docs/guides/frontend.md), taking its screenshots
  with it. Those images now sit inside the docs tree, so they reach the
  published site for the first time.
- `configure-an-llm.md` gains the precedence order, what to do when a credential
  reads as `unreadable`, how to ask a deployed node what it thinks, and what
  that diagnostic **cannot** see — it runs in a fresh process, so it is blind to
  faults that only exist in a long-lived worker.

## [0.12.1] - 2026-09-01

An LLM key saved in Settings now stays working. It did not: the key
persisted, the *activation* did not, so a node reported "unavailable" with a
perfectly good credential in storage.

### Fixed

- **A stored LLM credential is activated at startup.** Saving and activating
  had different lifetimes: the key was written to storage, while activation
  hot-swapped it into the **in-process** LLM service — and `/api/llm/health`
  reports in-process state. So the credential was live only in the worker that
  handled the request. Every other gunicorn worker, every other replica, and
  every process after a restart reported "unavailable". Nothing loaded stored
  credentials at boot; now the lifespan does, and never fatally — an LLM is
  optional, and generation still degrades to heuristic extraction without one.
- **`ohm llm providers set` did nothing at all.** It printed "Provider
  configuration updated" and changed no state.
- **Two CLI commands were never awaited.** `ohm llm providers set` and
  `ohm llm providers test` were `async def` under a plain click decorator, so
  click never ran them: they warned "coroutine was never awaited" and exited 0.
- **`ohm llm providers test` called a method that does not exist.** Awaiting it
  surfaced `service.health_check()`, which the never-awaited bug had hidden. It
  reads provider status now, and reports the model on success.
- **Importing or resetting matching rules no longer reports a success that did
  not happen.** Both mutated an in-memory dict: an imported rule set lived only
  in the worker that answered and vanished on the next restart, and a reset
  left that worker matching with *no rules at all* until it restarted. Rules
  ship with the image and load at startup, so both now refuse with the reason.
  Checking a rule set against a running node — validate, compare, export, and a
  dry-run import — is unchanged, and is the supported path before shipping one.

### Added

- **An explicit, durable active provider.** Which provider a node uses was
  decided by whichever worker last handled a save, and after a restart by a
  fallback rule. It is now recorded in the credential store:
  `PUT /api/llm/active/{provider}` makes a stored provider active without
  re-entering its key, the credential list reports `is_active`, and Settings
  badges the active one and offers **Make active** on the others. At boot the
  recorded choice wins.

### Notes

Storage configuration never had this problem — it persists to a file read at
boot rather than hot-swapping a singleton — and
`tests/integration/test_configuration_survives_restart.py` now pins both, so
the two surfaces cannot drift into one durable and one not.

## [0.12.0] - 2026-09-01

Anyone can now join a node, and an operator can point one at storage without a
redeploy. Plus a one-command installer, and the response-model work that closed
a class of silent API drift.

### Added

- **Self-service registration.** `/register` mints an account, an identity and
  a first key, and signs you in with it — no email, nothing to verify, nothing
  to leak. `/account` is the registered visitor's own page: their keys, what
  each can do, when each expires, and renew/revoke without finding an operator.
  Settings stays admin-only.
- **A way back in without email.** Registration issues a one-time recovery
  code; `/recover` redeems it for a fresh key and issues a replacement code.
  Nodes in `shielded` posture do not offer recovery.
- **Sessions that persist when they should.** A session you got by registering
  survives closing the tab; a key you pasted into Settings does not. The
  distinction is how the session began, not what it can do.
- **Storage configurable at runtime.** `GET`/`POST /api/storage/config`, a
  Settings panel, and `ohm storage config show|set`. Storage was the last
  setting with no runtime path, which is what made a hands-off installer
  impossible. A new backend is proved end to end — connect, write, read back,
  check the structure — before anything is committed, so a bad credential
  costs an error message rather than a working node.
- **Switch modes for existing data.** Leave it (the default), **migrate** it,
  or **move and erase**. Migrate copies and verifies before switching, so a
  failure leaves a working node on the original storage; it runs as a job over
  the API and in the foreground from the CLI. Wipe erases only after the switch
  succeeds, and only when the request echoes the exact bucket name.
- **A hands-off installer.** `curl -fsSLO https://openhardwaremanager.org/install.sh`
  — check the published checksum, then run it. Mints the admin key and the
  encryption secret, resolves the latest release, starts on local storage under
  one mounted volume, waits for health, and prints the URL and key. Shipped as
  a checksummed release asset.
- **Admin inventory** (`/settings/inventory`) — enumerate and delete records
  without reading their contents.
- **Crisis break-glass**, recorded against the reader who used it.
- **Generation provenance and a stage log** for generate-from-url runs, with a
  dedicated interface that fills in while the run happens.

### Changed

- **Every route the frontend calls now declares a response model.** A
  `response_model` silently filters undeclared fields, so each was derived from
  a captured response and test-locked against it rather than written from the
  handler. The remaining allowlist rows are permanent exceptions — four stream
  files, one returns four shapes by parameter — with no backlog left.
- **Storage setup is one function.** It was implemented three times and the
  copies had drifted: one created three prefixes rather than four, one
  restamped placeholders on every run, and two reported success on backends
  they had never reached. Setup now verifies with a real write/read round trip
  and fails loudly.
- **Encryption settings are `OHM_ENCRYPTION_*`.** The `LLM_` names still work.
- **A tag no longer deploys to production.** Pushing `vX.Y.Z` builds, publishes
  and releases; deploying is a deliberate dispatch.
- Authentication verifies by digest, keeping bcrypt only for legacy keys.

### Fixed

- **`POST /api/match` returned 500 for every nested request.** The handler is
  annotated `-> dict[str, Any]`, which FastAPI uses as the response model, and
  the nested branch returned a `SuccessResponse` object — so the whole payload
  was computed and thrown away. Nothing exercised that branch.
- **Six `/api/package` routes returned 500 for every caller**, three of them
  called by the UI, from the same defect. Two routes in the same file already
  carried the fix.
- **`POST /api/match/upload` returned 500**, found by the ratchet added for the
  two above on its first run.
- **`POST /api/match` with `max_depth > 0` now explores the BOM**, rather than
  failing before it starts.
- Private keys are written `0600` rather than world-readable.
- Paths derived from manifest content are contained.
- Proxy headers are trusted by decision rather than by default.
- 21 Dependabot alerts cleared; `npm audit` reports zero.

### Documentation

- New guides for joining a node and configuring storage.
- `get-a-write-key.md` said "There is no self-service signup". That became
  false with this release, and is corrected.

## [0.11.1] - 2026-08-29

Ships the 0.11.0 frontend, which 0.11.0 itself could not.

### Fixed

- **The frontend image is built natively instead of under emulation.** The build
  stage was unpinned, so Buildx ran the whole of it — `npm ci` and `next build` —
  once per target architecture, with the `linux/arm64` pass emulated through
  QEMU on an amd64 runner. Emulated `npm ci` is syscall-bound single-threaded
  work and does not finish in a useful time: the 0.11.0 release sat on it for 52
  minutes before it was cancelled, against 7 minutes for the Vite image it
  replaced. The API, worker and GitHub Release published; the frontend did not.

  The build stage is now pinned to `BUILDPLATFORM`. `next build` emits portable
  JavaScript, so one native build serves both architectures and only the runtime
  stage varies — and it does nothing but `COPY`. Measured locally: **2m33s for
  both architectures**, with the build stage running once. The cross-built
  `linux/amd64` image was verified to boot and serve, and `contract:proxy`
  passes 10/10 against the result.

### Changed

- Image optimisation is declared off (`images: { unoptimized: true }`). Next
  pulls `sharp` into the standalone output, and sharp ships a platform-specific
  binary that is now the *build* architecture's. Nothing loads it — `next/image`
  appears only in two comments explaining it has no meaning inside an
  `ImageResponse` — so this states the existing property rather than changing
  behaviour. A future change wanting `next/image` needs sharp for the target
  architecture, installed in the runtime stage.


## [0.11.0] - 2026-08-29

The web interface, rebuilt. Contributed as a 163-commit fork by
[@binaryLady](https://github.com/binaryLady) and integrated over #358, #360 and
#361. Also carries the cooking domain and three access-control fixes.

A minor rather than a patch: the frontend is a different framework, the match
surface has a second domain, and there is a new optional subsystem.

### Added

- **The cooking domain.** Recipes and kitchens are first-class alongside designs
  and facilities: a domain toggle in Settings reshapes the primary nav, `/okh`
  and `/facilities` browse the cooking catalog, recipe cards open a detail page
  with ingredients, instructions and equipment, and "Run Match" hands a
  preselected recipe to a cooking-aware match view. RFQ generation and coverage
  explanations follow for cooking results. The choice is browser-local, and a
  stored preference outranks the server default.
- **A design system rather than a set of pages.** Colour, type and surfaces live
  in one token layer, with guards asserting they stay there: no raw hex, no
  hardcoded palette utilities, headings drawn from the type scale, panels from
  named surface constants, one-of-N choices through a `SegmentedControl` that
  implements the WAI-ARIA pattern once. A 20-variant theme matrix checks
  contrast in every theme, and `--color-primary-ink` fixes the class of failure
  where an accent used as text on a tinted surface sits between 3.8:1 and 4.5:1
  — fine as a fill, failing as ink.
- **New surfaces**: an assets register, a saved-solutions browse, a network map
  with a mobile sheet, a demo mode with a deterministic world, an icon gallery,
  a help page carrying the sitemap and keyboard chords, and real error and
  loading states.
- **An optional site layer**, off by default and quarantined behind a build-time
  switch (`docs/architecture/site-layer.md`). With no Supabase configured the
  instance is not degraded: no gate, no telemetry, `/operator-tools` 404s, and
  the SDK is code-split out of the initial document. CI proves both postures.
- **Federation** can fetch a package from a peer, and a facility can be
  published to Maps of Making.

### Fixed

- **Federation routes authorized nothing.** Every route gated only on whether
  the feature was enabled, never on who was calling, so `POST /sync/run` would
  have auto-followed a supplied peer and ingested its manifests — an
  unauthenticated write path into the object store, bypassing the gate
  production security mode exists to apply. Write auth is now required.
- **Private records were readable anonymously.** Visibility was enforced on the
  federation plane and nowhere else, so a record the API itself reported as
  `private` was listed, searchable and fetchable without credentials, address
  included — contradicting our own published `who-can-see-your-data.md`. Read
  paths now take a viewer and filter on shareability.
- **Saved supply-tree solutions were listed to every caller.** The endpoint took
  no user dependency and no owner filter against one shared storage prefix, so
  any caller received every solution on the instance, each carrying a design
  title and primary facility. Solutions now carry an owner and the listing is
  scoped. This is the leak `df639dd` deferred rather than fixed.
- **A default near-miss tolerance hid every match** in both domains, rendering
  an empty state where the API had in fact returned results (#355, #356).
- **The storage bootstrap restamped tracked placeholders on every startup** — it
  probed a key the organizer never writes, so it re-seeded each time and left
  `make ready` with a dirty tree.
- Recipe manifests shaped like OKH are recognised by the discriminator; the
  low-volatility cache refresh covers recipes and kitchens.

### Changed

- **The frontend is a Next.js standalone server, not a Vite SPA behind nginx.**
  The container serves the same contract — `/v1` proxying with forwarding
  headers, `/docs` terminating in a 404 rather than the app shell, `/healthz`,
  `build-info.json` — through route handlers instead of an nginx config.
  `frontend/harness/proxy-contract.mjs` asserts all ten behaviours against the
  real image; the docs tree must be built (`make docs-site`) before the build.
- `make ready` grows from 11 gates to 13, adding a repository-map staleness gate
  and a demo-world drift gate.
- Make targets are pinned to the committed lock (`UV_FROZEN`), so a gate run no
  longer re-resolves a direct-URL dependency 13 times against the network.


### Added

- **A facility can be published to Maps of Making.** The bridge only ran
  inbound: OHM read ~3,200 spaces over SPARQL and had no way to be read back,
  so a workshop that enriched its record here had to describe itself again over
  there — and `docs-site/docs/guides/list-or-enrich-your-facility.md` said so,
  recommending people improve things at the source instead. `GET
  /v1/api/okw/{id}/spaceapi` now serves one facility as the SpaceAPI document
  MoM polls every ten minutes, with `ohm okw spaceapi <id> [--url]` to preview
  it and print the address to register. `to_spaceapi_json` existed but was
  unrouted and emitted capabilities only under `ext_fablab.capabilities`, which
  MoM does not read — a published facility would have arrived as an untagged
  pin, discarding the process detail that is the whole reason to send it. They
  now go in `knowsAbout`, kebab-cased through the same `canonical_processes`
  the network projection uses, promoted out of `okw_service` so a third
  projection of one facility cannot drift from the other two. Verified against
  MoM's own `SpaceAPISchema` and `classify_subset`: scores `mom:card`.

  Gated on `public` alone, deliberately not `is_shareable()`. That helper also
  admits `followers`, which means follow-gated federation sync where the
  receiving node still decides what to re-share; an open third-party map is
  broader. It is not theoretical — records predating Slice 4 resolve to
  `followers` through `LEGACY_VISIBILITY`, and the seeded dataset writes
  straight to storage, so the looser gate would have handed the entire seed to
  a live public map on behalf of people who never chose that. Anything else
  answers 404 rather than 403, and the endpoint takes no viewer dependency:
  what it publishes cannot vary by caller.

  The document carries coordinates, not the street, and no contact details.
  Publishing copies a record into a store we do not run, so it carries less
  than our own API does rather than more — and `location` is a single
  disclosure group, so a profile cannot yet keep coordinates while withholding
  the address. `api_compatibility` is not emitted: it declares conformance to a
  schema that also requires `logo` and `contact`, and consumers such as
  mapall.space are entitled to believe it. `facility_status` moved out of
  `state.open`, which means "is the door open right now" and is a signal OHM
  does not have, into `mom:operationalState` where MoM keeps lifecycle.

- **The site layer's visitor gate exists.** Mission Control told visitors to
  "sign in at the gate" and there was no gate — the sign-in RPC was wired but
  nothing ever called it, so the page's own instruction was unfollowable and
  the operator-marker step in the enable guide had no way to happen. Entering
  `/mission-control` without a visitor record on the device now raises a modal
  sign-in whose heading, body and fine print come from the `gate` key of
  `ohmgr_site_config` (empty strings fall back field-by-field; `enabled: false`
  turns it off), with client-side validation mirroring `ohmgr_gate_signin` so a
  typo lands under the field rather than as a swallowed failure. It gates that
  surface and nothing else: the dashboard, catalog and matching stay open in
  both postures, which `e2e/site-layer.spec.ts` now asserts in each. Dismissal
  (Esc, backdrop, "Not now") leaves a sign-in button rather than a dead end,
  and a signed-in visitor can sign out. The drawer's focus trap became
  `useDialogFocus` rather than being copied.

- **The look and the page state ride in the URL.** `?theme=` and `?mode=` were
  read on arrival but only ever written by the drawer's copy-link button, so
  copying the address — the obvious way to share a page — lost the look. They
  are now kept current on every route. The facilities surface joins the design
  catalog in carrying its view mode, name search and page number as parameters,
  and parameter writers merge rather than rebuild (`lib/urlState`) so no
  surface drops another's state.

- **Icons, and a gallery to pick them from.** Every one of the 51 processes in
  the taxonomy now draws a glyph from the purchased Noun Project sets, keyed by
  taxonomy id rather than by label so rewording a process cannot detach its
  icon; a unit test reads `processes.yaml` and fails on any process without
  one, and unknown ids from a federated peer fall back to their family. The
  navigation and the sharing surface moved to the same collection. `/icons` is
  an unlisted internal page rendering every glyph and every mapping — declared
  in the parity manifest rather than left as an undeclared route.

- **A tooltip component.** The app had none, so anything needing one used
  `title`: unstyleable, invisible to touch, inconsistently announced. Built on
  the same Base UI primitives as `button.tsx`, drawn in the shape the chart
  tooltips already use (label over a dot-and-value row), and layered above the
  map — Leaflet's panes reach z-index 800 and were painting over it.

### Changed

- **The map is usable on a phone.** Fitting every space at once puts a
  worldwide network at zoom 0 on a 360px screen — a 256px world in a grey box.
  The fit now falls back to the densest 30-degree neighbourhood when the full
  extent cannot be framed at a zoom that fills the container, and will not zoom
  out past that point. One-finger drags scroll the page and two fingers move
  the map, so an embedded map is no longer a scroll trap; zoom controls are
  44px on touch. Framing arithmetic is pure and tested in
  `features/network/mapFraming.ts`.

- **Charts drop axis furniture on narrow screens.** Value-axis ticks collided
  into an unreadable run under bars that already carry their own labels; the
  axis and its gridlines are hidden below `sm`, and category labels truncate
  narrower.

- **Headings carry the active world.** Every heading read `--foreground`, so
  ten themes produced two headings. They now use `--color-heading`, the world's
  text tinted 20% toward its accent, which the twenty-variant axe matrix holds
  to AA.

### Fixed

- **Seven of the taxonomy's eleven Wikidata QIDs named the wrong thing.**
  `welding` pointed at the Byzantine Empire, `laser_cutting` at a list of
  mayors of Hof van Twente, `pcb_fabrication` at an asteroid, `cnc_machining`
  at San Jose, `cnc_milling` at the Pink Panther; `cnc_turning`'s entity had no
  English label. These are the anchor OHM and Maps of Making join on, and a
  wrong one fails silently — the SPARQL join still runs and simply matches
  nothing, or matches a partner who copied the same value, so both sides look
  consistent while pointing at an asteroid. Corrected against the entities
  themselves (`Q131172`, `Q593053`, `Q173350`, `Q3689317`, `Q656950`,
  `Q258127`), and `vinyl_cutting` gained the QID a stale comment said it could
  not have. MoM's `mom-to-okw.ttl` carries the same three bad values for vinyl
  cutting, vacuum forming and metalworking; ours are the verified entities
  rather than copies, which is worth sending upstream.

  Nothing offline could catch this — the QID is only meaningful to a third
  party — so `tests/matching/test_wikidata_qids_live.py` (`WIKIDATA_LIVE=1`)
  now resolves every one and asserts its label shares a word with the process's
  own vocabulary. Confirmed it flags all six previous values. `pcb_fabrication`
  keeps a noted mismatch: `Q173350` is the board, not the making of it, and
  Wikidata has no entity for the process.

- **`mom_bridge` was invisible to the parity gate.** `inventory.py` globs
  `*_service.py`, so the module passed by omission rather than by decision and
  no layer contract was recorded for it. Declared as an internal area with its
  inbound and outbound surfaces named.

- **The theme picker's corrections went stale on a polarity switch.** The
  swatches resolved once on mount, on the reasoning that a world's accent is
  the same colour whichever world is applied — true of the accent, false of the
  ink, which is solved against the surface it lands on. Switching to light left
  all ten names between 1.05:1 and 3.18:1. They now re-resolve on theme and
  polarity, deferred past the commit: the polarity class lands in the
  provider's effect and React runs a child's effects first, so resolving
  in-effect read the surface the app was leaving.

- **Theme names and chart labels were unreadable in some worlds.** The theme
  picker corrected each world's accent by a fixed 80% blend, which is not a
  contrast guarantee — 80% of a pale accent is still pale, and Mono's grey
  failed in light mode. Chart axis labels had no correction at all and sat at
  2.4:1 in Synthwave. Both now solve for the ratio against the surface they are
  painted on (`lib/contrastInk`), keeping as much of the hue as AA allows. The
  axe matrix cannot see either case: one is inline style, the other is canvas.

- **Mounting the map blocked the main thread for ~390ms.** Every space was a
  React `<Marker>` wrapping an eagerly-rendered `<Popup>` — 3,200 popup bodies
  built for the one a visitor might open. The marker layer is now built
  directly on Leaflet with popup content deferred to open, halving the blocked
  time, and `react-leaflet-cluster` is no longer needed.

## [0.10.7] - 2026-08-04

### Added

- **Container App secrets can be backed by Key Vault.** Each shared value lives
  once in a vault; both apps hold a reference resolved through their
  system-assigned managed identity, so rotation is one edit rather than an edit
  plus a redeploy of everything downstream.
  `deploy/scripts/migrate_secrets_to_key_vault.py` performs the migration in the
  order that keeps apps startable — identities and access first, values second,
  repointing last — and is idempotent, dry-runnable, and rehearsed on staging
  before production. Two platform facts it encodes: a secret name carrying a
  Key Vault reference cannot exceed 20 characters (so
  `llm-encryption-password` becomes `llm-encrypt-password`, env var unchanged),
  and an RBAC-authorised vault grants subscription Owners **no** data-plane
  access, so the operator is granted Secrets Officer before any write.



- **Runs report whether the LLM actually contributed.** The quality report now
  carries `llm_used`, `llm_status` and the provider, and a degraded run adds a
  plain-language recommendation explaining why — rendered by the existing banner
  with no frontend change. Degradation was previously invisible outside the logs,
  so a reviewer could not tell a thin manifest from a missing provider. Status
  distinguishes the cases that need different fixes: `not_configured` (add a
  credential), `disabled` (the kill switch is on), `failed` (the provider could
  not be reached), `skipped` (confidence was met before it ran) and
  `not_requested`. To tell *failed* from *never reached* the engine now records
  per-layer failures — neither leaves a usage count otherwise. The production
  probe gained `expect_llm`, which fails a release if a node with a configured
  provider silently drops to heuristic-only.

### Changed

- **`make secrets-check` now checks what Key Vault made important.** It compared
  resolved secret *values*, which proves little once there is only one copy — and
  it read a separate list, so after the migration it verified a renamed-away
  secret while never inspecting the live one. It now derives its scope from the
  same mapping the deploys wire, and asserts both apps reference the **same vault
  secret**, flagging any value left inline. It reads no secret values at all.


- **One predicate decides whether a deployment is "real".** `ENVIRONMENT` was
  doing two unrelated jobs: selecting `config/environments/<env>.toml`, and
  gating how strictly the app behaves. Only the first legitimately uses the name.
  All six strictness checks — write-auth enforcement, CORS deny-by-default, the
  missing-API-keys warning, hard-fail startup validation, and the LLM encryption
  requirement — now ask `is_production_like()`, which is **derived**: anything
  outside `{development, test}` is a real deployment. It fails *closed*, so a new
  environment is strict by default rather than silently lax.
  This closes the hole behind the v0.10.6 incident: the production worker
  crash-looped on missing `LLM_ENCRYPTION_*` while the staging rehearsal built to
  catch it booted the same image clean, because the guard compared against
  `"production"` and staging's environment was `"staging"`. A regression test now
  reproduces that crash under a staging-like environment.

  The container entrypoint mirrors the same rule (it is shell and cannot import
  the predicate), with a test that **executes** the real decision block and fails
  if shell and Python ever disagree — so `staging` no longer runs
  `uvicorn --reload` while rehearsing a gunicorn deployment. A merge-gate ratchet
  now fails on any direct `== "production"` comparison in Python or Terraform,
  and the Terraform module mirrors the derived rule so a node named anything but
  `production` still provisions the encryption secrets the app demands of it.

### Fixed

- **Six defects in the Azure Terraform module, and the self-host path proven.**
  `LLM_ENABLED=false` was set on both apps — once a no-op, but since the kill
  switch became real it actively disabled the LLM even with a credential
  configured; `MATCHING_EAGER_INIT` was set on the worker, which never runs the
  lifespan that reads it; `rediss://` URLs carried no `ssl_cert_reqs`, so TLS
  verification was silently off; `CACHE_REDIS_URL` was never wired, so a node
  paid for Redis and cached in memory anyway; database 0 sat unused; and the
  Redis access key was interpolated **unencoded**, so a base64 key containing
  `/` truncated the URL. The module was then applied for real with jobs enabled,
  a generation job submitted against it and completed, and the environment
  destroyed — the `enable_jobs` path the public guide advertises had never
  actually been run.
- **One mechanism now decides which LLM provider is used.** Generation read the
  credential store then the environment; the `ohm llm` CLI read the environment
  only, probed ollama over the network against a hardcoded localhost address, and
  fell through to auto-detection when an explicit choice was unavailable. So a
  credential stored through **Settings** reached generation but was invisible to
  the CLI. Both now use the same resolver, so `--provider` is honoured or fails
  rather than silently running a different provider, the kill switch applies
  everywhere, and ollama is opt-in on both paths. Provider listing no longer
  touches the network.
- **`ohm llm --provider` and `--model` had no effect.** The service was
  constructed with its config passed as the service *name*, leaving the config
  `None` and falling back to defaults — so every invocation quietly ran Anthropic
  on the default model. Found by the tests written for the unification above.



- **Deploys no longer overwrite Key Vault references with inline values.** After
  the migration, both deploy scripts still minted Redis URLs and mirrored shared
  secrets as *values*, and setting a secret by name replaces a Key Vault
  reference — so the next release would have succeeded, kept working, and
  silently undone the migration on an inline copy. Where an environment declares
  `key_vault_name`, the deploys now write references only, mint the Redis URLs
  *into the vault*, and stop copying secrets between apps entirely. Environments
  without a vault are unchanged.



- **A stored LLM credential now actually reaches generation.** The gate deciding
  whether the LLM layer joins the stack read process environment variables only,
  while the service that would have run it reads the encrypted credential store
  first — so a key set through **Settings → LLM providers** caused the layer to
  be dropped *before* that service was ever constructed. The store worked;
  nothing reached it. Availability is now resolved **once**, asynchronously, at
  the generation entry point and carried as plain values the synchronous gate
  reads, so the gate, the progress stages and the layer stack cannot disagree.
  Environment keys keep working unchanged; the store simply wins when both exist.
- **The generation layer no longer hardcodes Anthropic.** It built its LLM
  service with a fixed provider and then looked for an *Anthropic* credential
  specifically, so a configured OpenAI key was ignored even once the gate let the
  layer run. It now uses the resolved provider.
- **`LLM_ENABLED` means something.** It previously gated only a startup log line.
  It is now a schema setting and a genuine **kill switch** — false disables the
  LLM regardless of stored credentials, so an operator can stop spend without
  deleting keys. Configuring a provider remains the enable action. Its duplicate
  hand-written entry in `env.template` is gone; a later assignment there would
  have silently overridden the schema-owned one.

### Security

- **LLM generation requires authentication once a provider is configured.**
  `GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM` gated on the request's *intent* — the
  `no_llm` flag — rather than on whether an LLM was actually available. Since the
  web UI always requests LLM-enabled generation, switching it on would have
  rejected every generation to guard a cost that could not occur, which is why it
  stayed off and the spend path stayed unguarded. It now fires only when a
  request would genuinely invoke an LLM, on both the synchronous and async
  endpoints, and is **armed in production** — inert while no provider is
  configured, protective the moment an admin adds a credential, with no step to
  remember at the moment it would be easiest to forget.



- **Closed four dependency CVEs**: `aiohttp` 3.14.1 → 3.14.3 (CVE-2026-59881,
  -69243, -69244) and `cryptography` 49.0.0 → 50.0.0 (CVE-2026-69247). The
  version floors were raised as well as the lockfile, so a fresh resolve cannot
  pick a vulnerable version again.

## [0.10.6] - 2026-08-03

### Added

- **The LLM provider is declared on the config surface, and ollama is usable.**
  `LLM_DEFAULT_PROVIDER` is now a schema setting, deployable per environment like
  everything else. An explicit choice is tried **alone** — falling back would
  silently serve a provider nobody asked for. Unset, a documented preference
  order applies and the winner is logged. Ollama needs no credential, so naming
  it (or setting `OLLAMA_BASE_URL`) is the opt-in; it joins auto-selection only
  when that URL is set, and is never inferred from its client's localhost
  default, which every node would otherwise appear to satisfy. Its hand-written
  duplicate in `env.template` is gone — a later assignment there would have
  silently overridden the schema-owned one.


- **`make secrets-check`** confirms the API and worker container apps agree on
  every secret they share — storage key, both git tokens, and all three Redis
  URLs — by comparing digests, never values. The deploys mirror these on every
  run, so this verifies that took effect and catches what mirroring cannot: a
  half-completed deploy, or a secret edited by hand afterwards. A `job-broker-url`
  mismatch is the one that matters: jobs are then accepted and never consumed,
  with nothing wrong-looking in either app. Kept out of `make ready`, which must
  stay runnable offline.
- **The Celery worker rolls with every release.** `release.yml` deploys the
  worker **before** the API — consumer before producer, both pinned to the same
  published digest — so the API never enqueues work a stale worker might
  mishandle, and the two can never run different code. The worker has no ingress,
  so its post-deploy check compares the active revision's image digest against
  what was just published. The end-to-end job probe runs as the release's final
  gate: the only check that proves the whole path rather than that containers
  rolled over. Pipeline ordering and gating are asserted by tests, since a
  mis-ordered rollout fails silently — jobs succeed and return wrong manifests.
- **Async generate-from-url enabled in production**, with an end-to-end health
  probe. `jobs_enabled = true` in the production config; the job endpoints leave
  their 503 branch once the worker is deployed. `probe_async_generation` submits
  a real job, polls to a terminal state, and fails if it does not complete —
  distinguishing *accepted but never consumed* (no worker on the queue) from
  *ran but did not finish*, because the fixes differ. This is the worker's health
  signal: platform probes are HTTP/TCP only, and a wedged worker still answers
  `celery inspect ping` while consuming nothing. Ops guide:
  `docs/ops/async-generation.md`.
- **`staging` environment.** `config/environments/staging.toml` describes a
  full-fidelity rehearsal of production — same image, same server, same Redis
  instance — isolated by blob container (`staging`) and Redis database index
  (3/4/5 vs production's 0/1/2) rather than by separate infrastructure. It pins
  `USE_GUNICORN=true` because the entrypoint's `auto` mode starts
  `uvicorn --reload` for any non-production environment, which would make the
  rehearsal meaningless. Async jobs are enabled there first.
  `deploy_azure.py --mirror-secrets-from <app>` stands up a new environment by
  copying the shared secrets from an established app, and `--target-port`
  (default 8001, the port the image actually binds) makes a created app
  reachable. Without the flag the production deploy is byte-for-byte unchanged.
- **Celery worker deploy for Azure Container Apps.**
  `deploy/scripts/deploy_azure_worker.py` deploys the worker as its own
  no-ingress container app running the same image in `worker` mode. Its env
  comes from the shared config surface — top-level settings plus `[worker.env]`
  — so the storage target is declared once and the API and worker cannot drift;
  `[worker]` holds the deploy shape (1 vCPU / 2Gi, one replica, concurrency 1).
  The storage key and git access tokens are **mirrored from the API app** on
  every deploy rather than set by hand, so the copies cannot diverge. Secrets
  ride inline on create (an app that does not exist yet cannot have secrets set
  on it) and are set ahead of the update otherwise; logged commands redact
  secret values. Deploying a worker does **not** enable async jobs.
- **Redis connection secrets minted by the deploy.** The backend deploy reads the
  Redis access key from Azure and mints `cache-redis-url`, `job-broker-url`, and
  `job-result-backend` as Container App secrets on every deploy, from the
  non-secret `[redis]` coordinates in `config/environments/<env>.toml` (cache
  db 0, broker db 1, results db 2). Azure is the single source of truth for the
  credential: rotating the key needs no repo change and apps sharing the
  instance cannot drift apart. URLs carry `?ssl_cert_reqs=required` (kombu
  silently parses a bare `rediss://` URL as `CERT_NONE`) and percent-encode the
  key (base64 keys contain `/` and `+`, which truncate an unencoded URL).
  Async jobs stay **off** — `JOBS_ENABLED` is unchanged.
- **Ingress-less Container Apps in the shared Azure deployer.** `ServiceConfig`
  gains `ingress_enabled`, `command`, and `args`, so one deploy path now covers
  background workers as well as web services: create omits the ingress flags and
  no FQDN lookup is attempted (an app without ingress has none, and querying for
  one failed deploys that had actually succeeded). `get_status` reads the FQDN
  from the response it already has instead of a second lookup. Web-service argv
  is pinned by regression tests — the API and frontend deploys are unchanged.

## [0.10.5] - 2026-08-02

### Added

- **Admin-managed LLM provider credentials.** Encrypted keys can be set,
  rotated, tested, and deleted via `PUT/GET/DELETE /api/llm/credentials/{provider}`
  (strict admin auth) and **Settings → LLM providers**. Keys hot-swap into the
  running `LLMService` without a restart; storage refuses default encryption
  salts/passwords. Env vars remain a fallback at startup.
- **Celery worker foundation for async jobs.** `celery[redis]` dependency,
  `src/core/jobs/` Celery app + `generate_from_url` task, Docker entrypoint
  `worker` mode, and `ohm-worker` + always-on Redis in `docker-compose.yml`.
  Config: `JOBS_ENABLED`, `JOB_BROKER_URL`, `JOB_RESULT_BACKEND`.
- **Async generate-from-url job API + CLI.** `POST/GET /api/okh/generate-from-url/jobs`
  accepts one or many URLs (one Celery job each), with per-IP rate limiting,
  concurrent/queued caps, and optional auth for LLM-enabled runs
  (`GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM`). CLI: `ohm okh generate-jobs
  submit|status|wait`.
- **Weighted progress for async generation.** `GenerationEngine` and
  `OKHService.generate_from_url` emit stage/fraction updates (clone → layers →
  BOM → quality); Celery tasks forward them via `update_state` so job polls
  can drive a real progress bar.
- **Generate UI uses async jobs.** `/okh/generate` accepts comma-separated URLs,
  submits Celery jobs, polls with real progress bars, and cancels via job
  revoke — no longer blocked by the 120s nginx proxy timeout.
- **Azure Terraform: optional Redis + Celery worker.** `ohm_node` can provision
  Azure Cache for Redis and a no-ingress worker Container App (`enable_jobs`).
  `environment=production` auto-provisions `LLM_ENCRYPTION_*` secrets so stored
  LLM credentials are not encrypted under default keys.

### Removed

- **Seven catalogue designs whose file references were exclusively Google Drive
  viewer pages.** No file type is recoverable from those URLs, so the designs
  could never be classified and matched nothing — noise in every result set.
  Their source URLs are recorded in the removing PR; all were generated from a
  URL and can be regenerated. Also removed four integration-test fixtures
  (`licensor: "Test Suite"`) that were live in the production catalogue.
### Added

- **`sewing` process** (Wikidata Q652122). The taxonomy had 48 processes and
  none could describe sewn work, so the COVID-response textile PPE in the
  catalogue — gowns, scrubs, masks — was *unclassifiable*, not merely
  unclassified. Deliberately top-level rather than a child of `assembly`: the
  hierarchy is consulted during matching, and a metal-fabrication shop
  advertising "assembly" cannot sew a surgical gown.

### Fixed

- **`ohm okh infer-processes --all` now scans everything.** It defaulted to
  `--limit 100` and the service capped an unlimited run at 500, so against 175
  designs it reported `scanned=100` and looked complete — a partial backfill
  presented as success. `--limit` is now an opt-in cap, and a capped run says
  how many manifests it left behind.

### Fixed

- **Process inference now reads TSDC codes**, the DIN SPEC 3105 codes a design's
  own manifest declares. It previously read only design-file extensions and the
  title, so **123 of 175 catalogue designs carried no manufacturing processes at
  all — and a design with no processes returns zero matches.** Inference was
  riding on a filename convention: designs *titled* `3DP-…` got `3D Printing`,
  while an identical `tsdc: ['3DP']` on `3D-Simple-Bias-Tape-Maker` got nothing.
  The taxonomy already resolved these codes; only inference never asked. A
  dry-run backfill over production fills 100 of the 123 (81%).

### Fixed

- **Match results contradicted themselves.** A fully successful match was
  presented as a total failure: a `coverage 0/3` headline and a warning-styled
  "Coverage gaps" banner naming the exact processes the design needs, sitting
  above ten facilities each reading "Meets every requirement". The summary read
  `tree.capabilities_used`, a field that is present on every tree and **always
  empty**, so nothing was ever counted as matched — every match reported zero
  coverage. It now reads the matcher's own per-requirement verdict, the same
  evidence the cards show.
- **Requirement counts were doubled.** A design declaring a process in both
  `manufacturing_processes` and `manufacturing_specs.process_requirements` — all
  19 of the 100 designs sampled that have both — had each requirement counted
  twice, so a three-requirement design reported six and the near-miss slider
  offered to relax to four. A duplicate counts as matched only if every copy
  did, so deduping cannot hide a gap.
- **One confidence figure per result.** Cards showed "confidence 100%" beside
  text reading "(confidence: 95%)". These are different fields: the former is
  coverage-derived and reads 1.0 whenever everything matched, the latter is the
  mean of the per-requirement confidences. The card now shows the figure with
  per-requirement evidence under it.

### Fixed

- **A configured but unusable Redis now falls back to the memory cache.** Every
  Redis operation reports a miss on failure, so a broken instance cached
  *nothing* while reporting `backend: redis` — strictly worse than the memory
  backend it replaced, which at least caches per replica. Production ran a full
  deployment in that state: the connection URL still contained the literal
  `<key>` placeholder, so every request paid full assembly (single-design fetch
  1.5s against a 0.23s warm path). The backend is now verified with a PING
  before it is committed to.
- **Redis provisioning docs no longer hand-substitute the access key.** The
  commands read and percent-encode it themselves, and the page says how to
  confirm the cache actually works — `backend: redis` alone is exactly what a
  completely non-functional cache reports.

### Changed

- **The catalogue cache is shared across replicas in production**
  (`cache_backend = "redis"`). Assembling every OKH manifest once is what made
  the Designs page fast, but the memory backend caches it *per replica*, so each
  instance pays a full assembly on its first request and scaling out returns
  whoever lands on a new replica to the slow path — visible in production as a
  4.19s outlier among otherwise sub-second fetches. Requires a Redis instance and
  the `CACHE_REDIS_URL` secret; see `docs/testing/cache-deployment.md`.

### Fixed

- **Every "View supply tree" link on the match page 404'd.** The card linked by
  *tree* id, but the route it lands on loads
  `/supply-tree/solution/{id}/visualization`, which only accepts a *solution* id.
  Confirmed against production: a tree id returns 404 where the solution id
  returns 200. Cards now link by solution id.
- **A match saved only the best result's tree**, discarding the other nine, so
  even a corrected link could not have shown most facilities' trees. The saved
  solution now carries every returned tree; each becomes a node in the
  visualization bundle.
- **An unreachable Maps of Making could produce 504s on unrelated matches.** A
  failed refresh left the cache empty, so every later request re-attempted the
  fetch and, serialized on the cache lock, queued behind the one in flight —
  callers crossed nginx's 120s `proxy_read_timeout`. A failure now suppresses
  retries for 60s, a caller holding stale data no longer waits for an in-flight
  refresh, and the fetch ceiling drops from 30s to 15s (production measures ~2s
  for 3,193 spaces).
- **The prefilter's no-overlap fallback ignored its candidate cap**, the one path
  by which an entire network could reach heavy matching unbounded. It is taken
  by every electronics design, since MoM advertises zero facilities for
  soldering, assembly and drilling.

- `CACHE_BACKEND=redis` without `CACHE_REDIS_URL` now logs an error and falls
  back to the memory cache instead of raising. The two settings are applied by
  different mechanisms — one is checked-in config, the other a secretRef — so a
  deploy can legitimately land one before the other, and misconfiguring a
  performance optimisation should not fail every cached request.
- The Redis client's socket timeout is now sub-second rather than the library
  default of 5s. It is a synchronous client called from async handlers, so a
  blocked lookup stalls the event loop for its full duration — five seconds of
  that is far worse than the assembly the cache exists to avoid.

## [0.10.4] - 2026-07-27

### Added

- **The documentation site is actually served**, at `/docs` on the app's own
  origin, with a nav link and a route back to the app from every page. It had
  been built and gated but never deployed: `/docs` returned HTTP 200 only
  because the SPA catch-all answers every unknown path, so nothing looked wrong.
- **Search the network by name.** The site's primary call to action is "find your
  workshop", and among ~3,200 spaces there was no way to type a name. Matches on
  name, city, and country, ignoring accents, punctuation, and word order.
- **Near-miss tolerance on match results.** A slider measured in *missing
  requirements* rather than a percentage, bounded by the design's size
  (`max(r-2, 0)`, defaulting to one gap) — one gap means something different in
  a design with two requirements than in one with six.
- **Guided form for "New design".** It previously accepted only pasted JSON,
  which asks the author to already know the OKH format. It now opens the same
  tiered editor the URL import uses; pasting JSON remains one click away.
- **Contact page**, at contact@openhardwaremanager.org.
- **`vinyl_cutting`** process. Maps of Making publishes a `vinyl-cutting`
  activity OHM had no process for, so those spaces' capability was dropped on
  ingest.
- **Taxonomy drift gate.** `PROCESS_DEFINITIONS` is generated from
  `processes.yaml`, with `--check` as `make ready` step 8/11. The two were
  hand-synchronised across 49 processes with nothing asserting they agreed.
- **The frontend gate now runs in CI** — typecheck, lint, unit, build, and the
  Playwright/a11y suite. It had no CI coverage at all.

### Changed

- **Cloning is the default extraction path** for generate-from-URL, with
  automatic fallback to the platform API if a clone fails. A public clone needs
  no credential, so self-hosted instances work out of the box and the hosted
  instance no longer subsidises every user's extraction through one shared,
  rate-limited token. Measured on `RespiraWorks/Ventilator`: API path 504 after
  120s, repeatedly; clone path 200 in ~21s.
- **Match results lead with coverage, not a score.** "Missing 1 of 4
  requirements" or "Meets every requirement", with confidence demoted to a
  secondary line.
- **Deploys pin image digests** instead of a mutable tag, and assert build
  identity afterwards — images now carry `GIT_SHA`, reported at `/health` as
  `build` and served at `/build-info.json`.

### Fixed

- **Deploys were silently doing nothing.** Publishing 0.10.3 overwrote the
  release tag with a new digest, then the deploy set the same image reference
  already running — so Container Apps created no revision and the previous image
  kept serving, while both deploy jobs reported success. Every check tested
  liveness rather than identity, and the stale image reported the same version.
- **Full country names everywhere.** Filters mixed "France" with "BJ": name
  resolution used a hand-maintained table of ~46 countries against a network
  holding 140 distinct values, 96 of them codes. Now resolved via
  `Intl.DisplayNames` — verified against all 96 codes in production. A code and
  its full name also no longer appear as two separate filter options.
- **Generation timeouts no longer report themselves as user cancellations**,
  which left no clue whether to retry, wait, or give up.
- **Accessibility:** 19 serious contrast violations in the tiered editor, and a
  pre-existing one in the design picker's selected row. The a11y helper also
  scanned mid-animation, producing intermittent failures against colours that
  exist in no stylesheet; it now waits for animations to settle.

## [0.10.3] - 2026-07-26

### Added

- **Public documentation site (`docs-site/`):** a human-facing site for
  openhardwaremanager.org, separate from the developer corpus in `docs/`.
  Fourteen pages — narrative (`about/`), task guides (`guides/`), and reference
  including a "what's built" page generated from the codebase.
- **Docs status gate:** `tests/parity/test_docs_status.py` (R1–R9) as `make ready`
  step 7/10, plus `make docs-site` and `make docs-status`. Coupling is structural
  by directory, so a guide cannot claim a capability the frontend does not expose;
  `SiteDoc.requires_fe_call` checks that at capability granularity.
- **Generate a design from a repository URL (web UI):** point OHM at a public
  GitHub or GitLab repository, review the extraction through a guided tiered
  editor (required fields save-gated, matching drivers next, long tail collapsed),
  and download as **YAML or JSON** — or hand the reviewed manifest straight to
  matching without saving it. Wires up `POST /api/okh/generate-from-url`, which
  previously had no frontend caller.
- **Optional manual Azure deploy:** the release workflow takes a `deploy` input
  (default false), so a manual run can publish an image without shipping it, or
  deploy without waiting for a version tag.

### Changed

- **`LayerConfig.use_nlp` now governs all spaCy usage in generation**, not just
  the NLP layer. BOM collection reached for spaCy independently, so disabling NLP
  did not disable NLP. Note it is no longer a performance lever — with the misuse
  below fixed, the regex fallback costs about the same.
- **MkDocs pinned `<2`** with `mkdocs-material>=9.7,<10`; both were unpinned, so a
  routine sync could have pulled MkDocs 2.0 (no plugin system, TOML config, no
  stated licence). Removed the unused `mkdocs-mermaid2-plugin`.

### Fixed

- **Generation is ~7× faster.** Two misuses of spaCy in BOM collection: a
  full-document parse whose result was never read, and the full neural pipeline
  run 2,117 times to perform a word-membership test that needed only tokens.
  Measured on `RespiraWorks/Ventilator`: **120.5s → 17.0s wall, 112.4s → 16.3s
  CPU**, with byte-identical output. Repositories that previously exceeded the
  proxy timeout and failed now complete.
- **`git` installed in the runtime image**, so the generation clone path
  (`clone=true`) works. It failed instantly in production every time, silently
  forcing all generation onto the slower per-file API path.
- **The port check in `scripts/validate_docs.py` was dead code** — its regex only
  matched a form `src/config/settings.py` had not used for some time, so it
  silently validated nothing. Now live, and covering both documentation corpora.
- **Frontend unit test expectation** for `deriveFilterOptions`, which still
  expected ISO country codes after 0.10.2 changed them to display names.

### Security

- **`gitpython>=3.1.55`** (resolves to 3.1.57) for GHSA-fjr4-x663-mwxc,
  GHSA-6p8h-3wgx-97gf, GHSA-r9mr-m37c-5fr3, and GHSA-94p4-4cq8-9g67.

## [0.10.2] - 2026-07-23

### Added

- **Process inference service:** modular file-type + title/keyword →
  `manufacturing_processes` (`ProcessInferenceService`), wired into OKH
  generation and `ohm okh infer-processes` backfill (dry-run / `--apply`).
- **Remote file type resolution:** extensionless downloads (e.g. Thingiverse)
  resolve via redirect/Content-Disposition so the UI shows STL Mesh etc.
  instead of Unknown.

### Changed

- **Facility country display:** network spaces and UI normalize ISO codes to
  full names (`FR` → `France`); filters treat code and name as equivalent.

### Fixed

- Sparse Match UI when stored OKHs had empty `manufacturing_processes` despite
  design files / `3DP-…` titles — backfill path and generation safety net.

## [0.10.1] - 2026-07-21

### Fixed

- **OKH create/upload 500:** `POST /api/okh/create` and `/upload` persisted the
  manifest then failed building `OKHResponse` (missing SuccessResponse
  `message`/`status`). Responses now use the same construction as GET-by-id
  (201 with `success` + `okh`). Contract test:
  `tests/api/test_okh_create_response.py`.

## [0.10.0] - 2026-07-21

### Added

- **Federated identity (backend slices 0–8):** accounts and API keys with write enforcement; offline capability grants (`did:key`); custodial identity mint/rotate; record provenance store + federation propagation; per-record visibility; space claims and edge bootstrap; certification attestations (R3 bundle hash); domain/OAuth bindings and trust-on-follow directory; peacetime / crisis / shielded security-mode presets. CLI and API under `ohm identity` / `/v1/api/identity/*`.
- **Frontend Track F (F0–F6):** session auth (Bearer key in `sessionStorage`); admin Settings (Session, Keys & accounts, Identities, Grants, Spaces, Bindings, Directory, Federation, Reputation); Packages as first-class nav (list/search, server build, zip download); OKH/OKW create with provenance and visibility controls; attestations/certify on package detail.
- **Package batch zip:** `POST /api/package/download-zip` and CLI `ohm package download-zip` for multi-package download.
- **Authentication & IAM docs:** new MkDocs section (`docs/auth/`) covering bootstrap `API_KEYS`, accounts vs keys, DID minting, and the Settings UI; cross-links from API auth and identity-model docs.

### Changed

- **Version:** Application release `0.10.0`. Published Docker tags will include `0.10.0`, floating `0.10`, and `latest`.
- **Settings IA:** Session/Connect is reachable without admin so operators can paste the first env key; admin tabs appear after `whoami` reports `admin`.

### Fixed

- **Session chicken-and-egg:** Settings was admin-gated, which hid the only UI path to paste a bootstrap API key; Connect/Session is now always available.
- **Package build 500:** successful `POST /api/package/build/{manifest_id}` returned a `SuccessResponse` model where FastAPI expected a dict; response is now serialized correctly (201 with metadata).

## [0.9.0] - 2026-07-12

### Added

- **OKH Materials quality pipeline:** stronger Materials extraction and post-processing (`materials_filter`, confidence scoring, optional LLM triage, review helpers) so generated manifests drop prose/table noise and near-duplicate line items more reliably.
- **Materials quality harness + Azure regen tooling:** baseline metrics, fixture set, and batch canary hardening (progress heartbeats, per-repo timeouts, incremental reports); `okh_generation_materials_regen_compare.py` for before/after scoring; `okh_generation_azure_regen_batches.py` for resumable production-container re-generation with BOM sidecars and a JSONL process log.
- **OKH-LOSH v2.4 TOML import:** `OkhLoshConverter` converts OKH-LOSH v2.4 TOML manifests (github.com/iop-alliance/OpenKnowHow) to OHM's canonical OKH manifest, with kebab→snake field mapping and unmapped fields preserved under `metadata.*`; `ohm convert from-okh-losh`; `POST /v1/api/convert/from-okh-losh`; docs at `docs/conversion/okh-losh-toml.md`; bulk-import driver at `scripts/import_okh_losh_batch.py`.
- **Designs catalog browse UX:** catalog/list view toggle, alphabetical/category sort, group-by (category / process / license / none), friendlier display titles, richer cards (category, processes, author, version, license), and consolidated license facets (e.g. CERN-OHL / AGPL variants collapsed).
- **Match workflow UX:** searchable `DesignPicker` with filters; facility filters expanded with city / state-region / country; network (incl. Maps of Making) facilities available as match candidates; multi-select match solutions with per-solution supply-tree links and RFQ handoff; facility detail hands off to Match with the facility preselected.
- **Frontend query cache:** React Query persists low-volatility catalog/network data to `localStorage` (1-hour TTL), shares the `["network","baseline"]` key across Home / Network / Match, and exposes a NavBar **Refresh data** control.

### Changed

- **spaCy model:** NLP matcher / loader defaults to the medium (`md`) model instead of small (`sm`) for better matching quality.
- **Version:** Application release `0.9.0`. Published Docker tags will include `0.9.0`, floating `0.9`, and `latest`.

### Fixed

- **Test isolation from live Azure:** root and integration conftests force `STORAGE_PROVIDER=local` before app import (winning the race against import-time `load_dotenv()`), clear service singletons in the integration client fixture, and extend the outbound-network guard to the integration lane so `.env` azure_blob settings can no longer hang `make ready`.
- **Match a11y + e2e:** `DesignPicker` listbox markup satisfies ARIA required-children/parent rules; facility-detail e2e updated for the Match handoff CTA.

## [0.8.11] - 2026-07-10

### Added

- **File type taxonomy:** canonical YAML taxonomy (`src/config/taxonomy/file_types.yaml`) with technical type, OKH role, and render tier (`native_inline`, `text_viewer`, `wasm_3d`, `download_only`); `GET /v1/api/file-types` and `ohm file-types list|validate`; ADR at `docs/architecture/file-type-taxonomy-adr.md`.
- **OKH file browsing UX:** path-normalized `display_path` / directory grouping in a nested tree (root-first); inline preview panel for images, PDF, and markdown/text; full-page preview at `/okh/:id/files/*`; download for CAD/mesh and other non-previewable types. Detail responses enrich file refs with `display_path`, `directory`, `file_type`, `render_tier`, and `mime_type`.
- **Local Build Package:** OKH detail (and RFQ) **Build Package** writes a package folder on the user's machine via the directory picker (Chrome/Edge), with write-access probe and per-file graceful failures; Firefox/Safari fall back to a browser-built `.zip`.

### Changed

- **OKH detail layout:** Intended Use section moved above Files & Documentation.

## [0.8.10] - 2026-07-08

### Added

- **OKH manifest file proxy (#272):** `GET /v1/api/okh/{id}/files/{path}` streams design and manufacturing files from blob storage or the manifest `repo` URL; OKH detail enriches file refs with `url`; frontend uses proxied links; `ohm okh download-file`; `probe_okh_files` prefers `url` / `download_url`.

### Fixed

- **ACA production stability:** Gunicorn defaults to 1 worker and 300s timeout in `production.toml` (prevents OOM crash loop on 1 vCPU with eager NLP init).
- **Frontend ACA deploy:** fractional CPU values (e.g. 0.5) accepted for the nginx sidecar.
- **Release workflow:** deploy verify retries with clearer logging against `/health/liveness`.

## [0.8.9] - 2026-07-08

### Added

- **Unified distributed cache (#271):** pluggable `CacheBackend` with `memory` (default) and `redis` backends; shared by `@cache_response` and `cached()`; cache stats on `GET /v1/api/utility/metrics`. Optional Redis service in `docker compose --profile redis`.
- **ACA triage harness and production probes:** `make harness` / `make harness-probes` with `probe_match`, `probe_cache`, `probe_okh_files`, and `probe_latency`; proposal workflow under `docs/testing/probe-workflow.md`.

### Fixed

- **Match 503 cold start on ACA (#270):** `MATCHING_EAGER_INIT` pre-loads `MatchingService` during app lifespan; `/health/readiness` reports `matching_service`; frontend surfaces API `request_id` on match errors.
- **Release workflow:** backend deploy verify tolerates ACA cold-start; frontend publish waits on backend tests; changelog gate for tagged releases.

## [0.8.8] - 2026-07-07

### Changed

- **`OKW_SOURCE` unset now defaults to `union` (storage ∪ Maps of Making), not storage.** A match with no configured source is no longer silently limited to blob storage — it draws candidates from both the configured storage backend and the MoM network. `OKW_SOURCE=storage` restricts to blob only and `OKW_SOURCE=mom` to MoM only; `MATCHING_LOCAL_OKW_JSON_DIR` still yields a storage-only local pool (never unioned). Precedence: the environment sets the candidate universe and a per-request override may narrow within it but never broaden it. `okw_source_resolved` now distinguishes unset (→ union) from an explicit `storage`.
- **One shared facility-pool resolver for API and CLI.** `POST /v1/api/match` and the `ohm match` CLI now resolve the candidate pool through a single `OKWService.resolve_match_facilities` (structural parity, not copy-paste), which routes every source through the network surface (`get_network_match_facilities`). MoM candidate loading degrades gracefully — when MoM is unavailable, `union` still returns the storage pool. Facilities without map coordinates are retained for matching (they are only dropped from the map/browse surface).

## [0.8.7] - 2026-07-06

### Added

- **Typed configuration schema + per-environment files (config Slice 1):** a `pydantic-settings` schema (`src/config/schema.py`) is now the single source of truth for the storage target (provider / account / container), the runtime `environment`, `OKW_SOURCE`, and CORS. Non-secret values are checked in per environment at `config/environments/{development,test,production}.toml` and layered under process env vars (env wins); secrets (`AZURE_STORAGE_KEY`, `API_KEYS`, `LLM_*`) stay env/`secretRef`-only. `settings.py` and `storage_config.py` consumers read the schema; the old inline env-read paths were removed. Behaviour-preserving — the `docker --env-file` quote-stripping quirk is consolidated into one normalizing env source, and characterization tests pin per-setting equivalence.
- **Generated `env.template` + staleness gate:** `scripts/generate_env_template.py` emits the schema-owned settings into a marked block of `env.template` (name, default, secret-vs-not). `make env-template` regenerates it (part of `make format`), and a CI step + unit test fail if the committed block drifts from the schema — the lockfile pattern already used for the repository map.
- **Config drift guards (startup posture + `/health` fingerprint + deploy gate):** the app now validates its config at startup — hard-failing in `production` on invalid/missing storage config, warning and degrading elsewhere. Public `/health` gains a best-effort, time-boxed `storage` fingerprint (resolved provider / account / container + `okh/`/`okw/` object counts) so config/data drift is visible. The release workflow's post-deploy step asserts the live container matches `config/environments/production.toml` and that counts are non-zero — an empty or mis-pointed prod container fails the deploy (this is exactly the drift that caused the live zero-match).

### Changed

- **Deploy pipeline now applies the non-secret storage target from the repo.** `deploy/scripts/deploy_azure.py` previously only set `ENVIRONMENT` + `CORS_ORIGINS` and left `STORAGE_*` configured directly on the container app (invisible to the repo — the drift that caused live zero-match). It now authoritatively applies every non-secret value from `config/environments/<environment>.toml` (incl. `AZURE_STORAGE_CONTAINER`) via additive `--set-env-vars`. Secrets are refused by `deploy_env_vars()` and existing `secretRef`s (e.g. `AZURE_STORAGE_KEY`) are left untouched.

## [0.8.6] - 2026-06-30

### Fixed

- **MoM `OKW_SOURCE=mom` silently overridden by `MATCHING_LOCAL_OKW_JSON_DIR`:** `POST /v1/api/match` checked the local-dev JSON directory override before `OKW_SOURCE`, so an explicit request to use the Maps of Making SPARQL bridge as the facility source was silently ignored whenever that dev-convenience env var was set — a divergence from the CLI's `--okw-source mom`, which always reached MoM. `OKW_SOURCE` is now checked first in `_get_filtered_facilities`.
- **CORS preflight 400 on deployed containers:** `CORS_ORIGINS` defaults to an empty list (deny all) in production when unset, which makes Starlette's `CORSMiddleware` reject every browser CORS preflight with 400 before the request reaches a route handler. None of the GCP/AWS/Azure deployment config paths (`deployment.yaml` via `from_dict()`, or the `deploy_gcp.py` CLI script via `with_defaults()`) ever set it. All deployment config construction paths now default `CORS_ORIGINS` to `"*"` (supply-graph-ai is a public API) unless explicitly overridden.

### Added

- **MoM integration documentation and test coverage:** `docs/runbooks/mom-integration-e2e-validation.md` — CLI/API demo runbook verified against the live MoM SPARQL endpoint, plus unit tests for `mom_bridge.py`, taxonomy `wikidata_qid` lookups, and `OKW_SOURCE` routing (none existed since the integration shipped in `#181`).

[0.10.1]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.11...v0.9.0
[0.8.11]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.10...v0.8.11
[0.8.10]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.9...v0.8.10
[0.8.9]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.8...v0.8.9
[0.8.8]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.7...v0.8.8
[0.8.7]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.6...v0.8.7
[0.8.6]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.5...v0.8.6

## [0.8.5] - 2026-06-29

### Fixed

- **`GET /v1/api/okh` timeout:** `SmartFileDiscovery.discover_files()` cascaded to full-bucket strategies (metadata scan, content-validation) when the `okh/` prefix listing returned an empty list, causing it to download every blob in the Azure container. The cascade now only advances when a strategy raises an exception (storage unavailable); an empty result is treated as authoritative and stops the search immediately. `_discover_by_directory_structure` re-raises storage exceptions so the caller can make the cascade decision correctly.

[0.8.5]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.4...v0.8.5

## [0.8.4] - 2026-06-25

### Added

- **Repair workflow epic (GAPs 1–8):** End-to-end API and CLI surface for field-device repair workflows — `AssetRecord` physical-state domain object, `AssetStatus` lifecycle field, repair document extraction pipeline, parts harvesting (`POST /v1/api/asset/harvest-parts`), triage checklist (`POST /v1/api/asset/triage-checklist`), triage report with per-component action recommendations, salvage matching (fleet query for harvestable components), sourcing resolution (`POST /v1/api/asset/resolve-sourcing`), repair-doc import with conservative merge semantics (GAP-4), cross-manifest compatibility via `compatible_manifest_ids` (GAP-8), and claim/reservation mechanism for harvestable components (GAP-7).
- **`make ready` gate:** Single command (`make ready`) that enforces format, lint, unit tests, service↔API↔CLI parity, docs validation, and live E2E as a pre-merge gate. Individual targets: `make parity`, `make validate-docs`, `make e2e`.

### Fixed

- **Azure Container Apps redirect scheme:** Gunicorn was not configured to trust `X-Forwarded-Proto` from ACA's TLS-terminating ingress, causing all trailing-slash redirects to generate `http://` URLs instead of `https://`. Added `forwarded_allow_ips = os.getenv("FORWARDED_ALLOW_IPS", "*")` to `gunicorn.conf.py`.
- **`make ready` / parity gate:** Wired `validate-docs`, `parity`, and `e2e` targets into the project Makefile; `make parity` runs `tests/parity` to catch service↔route↔CLI drift early.

[0.8.4]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.3...v0.8.4

## [0.8.3] - 2026-06-20

### Added

- **OKH field presence and completeness metadata** (`#171`): validation output now includes a per-field coverage report.
- **Geographic facility filtering** (`#172`): OKW search accepts `country`, `region`, and `city` query parameters.
- **`Component` data model** (`#173`): structured sub-component references inside OKH manifests.
- **User-driven version pinning** (`#174`): `POST /v1/api/package/pin` locks a package to a specific OKH version.
- **Cryptographic package signing** (`#175`): packages can be signed via federation identity; signature verified on import.
- **OKH bulk import/export** (`#176`): `POST /v1/api/okh/import-collection` and `GET /v1/api/okh/export-collection` for manual collection sync.
- **Setup skill:** `.claude/skills/setup/SKILL.md` — natural-language onboarding wizard for OHM configuration.

[0.8.3]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.2...v0.8.3

## [0.8.2] - 2026-06-04

### Fixed

- **Docker `--env-file` breaks remote storage (quoted env values):** `docker run --env-file` passes values verbatim including surrounding quotes, while `docker-compose` / `python-dotenv` strips them. The `_env()` helper in `storage_config.py` now defensively strips `"` and `'` from all credential and bucket-name variables, preventing DNS failures such as `Cannot connect to host '"myaccount"'.blob.core.windows.net`.
- **Azure Key Vault init noise on every command:** The secrets manager incorrectly detected an Azure Key Vault environment whenever `AZURE_STORAGE_ACCOUNT` was present in `.env`, triggering a noisy warning about missing optional packages on every CLI invocation. Detection now requires `AZURE_KEY_VAULT_URL` or `WEBSITE_INSTANCE_ID` to be set.
- **Blank `"Unexpected error: "` message:** `APIClient.request()`'s catch-all exception handler now always includes the exception type in the message (`Unexpected error (ExcType): detail`), so errors can never silently produce an empty description.

### Documentation

- `README.md` and `docs/development/container-guide.md` updated with explicit `docker run --env-file` guidance, per-provider env-var tables, and a troubleshooting section on the quoted-value DNS failure.

[0.8.2]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.1...v0.8.2

## [0.8.1] - 2026-06-04

### Fixed

- **OKH parser:** `OKHManifest.from_dict` now accepts plain strings in `making_instructions`, `design_files`, `manufacturing_files`, `operating_instructions`, `technical_specifications`, and `publications` — converting them to `DocumentRef` objects with a field-appropriate `DocumentationType`. Previously, string items crashed with `AttributeError: 'str' object has no attribute 'get'`, producing an opaque error in both `ohm okh validate` and `ohm okh fix`.
- **OKH parser:** `standards_used` now accepts plain strings (e.g. `"CC0-1.0"`) in addition to dicts, coercing them to `Standard(standard_title=<string>)`.
- **Codebase:** Removed ~100 redundant inline section comments (`# Required fields first`, `# Optional fields after`, etc.) from API model files; moved module-level imports that were deferred inside methods; simplified `validate_input` in `MatchRequest` from 9 repeated `if x is not None` branches to two list comprehensions; removed dead conditional in `cleanup_service._detect_broken_links` where both branches were identical; removed commented-out dead code from `settings.py`.

### Added

- **Characterization tests:** 138 new unit tests covering `CapabilityRule`, `CapabilityRuleSet`, `CapabilityRuleManager`, `CapabilityMatcher`, `BaseMatchingLayer` utilities, `DirectMatcher`, and `HeuristicMatcher` — raising coverage on those modules from 10–42% to 78–96%.

[0.8.1]: https://github.com/helpfulengineering/supply-graph-ai/compare/v0.8.0...v0.8.1

## [0.8.0] - 2026-06-04

### Added

- **Federation MVP (opt-in):** LAN peer catalog sync via HTTP (`/v1/api/federation/*`), mDNS discovery, follow allowlist, and anti-entropy Merkle sync. Disabled by default (`OHM_FEDERATION_ENABLED=false`). See [federation MVP ADR](docs/architecture/federation-mvp-adr.md).
- **Release automation:** GitHub Actions `Release` workflow validates git tags against `pyproject.toml`, runs pre-release tests, and publishes Docker images to Docker Hub.
- **Release tooling:** `scripts/bump_version.py`, `scripts/validate_release_version.py`.
- **Test harness:** Path-based pytest lane markers in `tests/conftest.py`; contract stability guardrail suite.

### Changed

- **Version:** Application release `0.8.0` (pre-1.0 stable). Single runtime version via `get_version()` / `pyproject.toml`.
- **Docker image:** Built from frozen `uv.lock` (aligned with CI). Published as `touchthesun/openhardwaremanager` with tags `0.8.0`, `0.8`, and `latest`. Multi-arch manifest (`linux/amd64`, `linux/arm64`) via `docker buildx`.
- **Dependencies:** Security-pinned transitive deps (FastAPI ≥0.120, Starlette, urllib3, idna, gitpython, aiohttp); `pip-audit` in CI and release workflows.
- **CI:** Docker build-test on `main` push; `develop` branch name fixed to `dev`; GitHub Actions upgraded to Node.js 24–compatible action majors.

### Fixed

- Contract test lane no longer runs live package-download integration tests (requires `RUN_LIVE_API_TESTS=1`).
- Package download route tests no longer stub `matching` in a way that breaks other unit tests.

[0.8.0]: https://github.com/helpfulengineering/supply-graph-ai/releases/tag/v0.8.0
