# Sign-up and sign-in: plan for steps 1 and 2

Status: **approved 2026-12-28**, with the language model setting and the fixes in
slices 1, 3 and 4 added afterwards. **All six slices have merged (2026-12-30).** Step 3,
the account model, is [decided](#decided) and has its own
[build plan](account-model-build-plan.md).

A new visitor should be able to join, get back in, and return to what they were
doing without learning what an API key is. When that fails, the visitor should
know what to do next, and the operator should be able to see that it happened.

## What is wrong today

Found by walking a throwaway 0.18.0 node as a first-time visitor, and by reading
the code.

- Signed-out visitors who try to create something are sent to
  `/settings/session` to paste an API key. **New design** gives no link to
  register or sign in.
- The header offers **Register** but not **Sign in**.
- No page in the web app links to `/recover`.
- Username and password rules appear only after the form is rejected.
- After registering, people land on an account page about keys and permissions.
- The language-model notice has a **Sign in** link that opens the key page.
- On a closed node, the app says to ask an operator to create an account. An
  account made that way has no username or password, so it cannot sign in.
- A failed sign-up is logged as a status code with no reason, and is not counted.
- A sign-up refused because the username is taken leaves an account with no
  username behind.
- The browser tests that use a real server run weekly, not on pull requests.
- Generation can look as if the language model is off when it is on. A signed-out
  visitor is told they need an account, chooses **Generate without the language
  model**, and gets a thinner result that does not say why.
- The language model's off switch is an environment variable. An admin cannot
  change it in the web app. The two repair-document routes do not check it.
- The sign-up setting is a file on the server's disk. On a node whose disk does
  not survive a deploy, a node set to `closed` goes back to `open` without
  notice, and members lose the identity behind coordinator and organisation
  rights. Members keep their own facilities. Reproduced on a throwaway node.
- `GET /api/utility/metrics` needs no sign-in, and lists request paths that
  include account and job IDs.

## The intended path

| Situation | What the app does |
|---|---|
| Signed out, tries to create something | Offers **Create an account** and **Sign in**, then returns them to that page |
| Has an account | **Sign in** is in the header on every page |
| Forgot the password | **Forgot your password?** on the sign-in page opens `/recover` |
| Signed in, but not allowed to do this | Says so. Does not suggest signing in or pasting a key |
| Sign-up needs an invite | Says so, and names the node and its operator |
| Sign-up is closed | Says so. Does not promise an account the operator cannot provide |
| Runs the node or writes a script | A separate, secondary link: **Use an admin or script key** |

Pasting a key keeps working exactly as it does now. Only its place in the
interface changes.

## Slices

One pull request each, in order, into `main`. Each slice carries its own helper
text, docs, tests and changelog fragment. It is done when `make ready` and
`npm run frontend-ready` pass.

### 1. Send people to the right place

- Add one shared "you need an account" prompt and one shared rule for where it
  leads. Use them everywhere that now sends people to `/settings/session`: the
  design list, the design and facility forms, the network page, assets, the
  JSON create page, the language-model notice and the sign-in banner.
  The notice's **Sign in** link must open sign-in.
- Closed node: replace "Ask an operator to create an account" in the web app, the
  API message and the docs. Say that sign-up is closed and name the operator.
  Invites do not work on a closed node either, so tell operators in
  `manage-people.md` to use `invite` when they want to admit particular people.
  Step 3 adds a way to set up an account for someone on a closed node.
- Tell three cases apart: signed out, signed in without permission, and session
  expired. Today they share one message about API keys.
- Return people to the page they came from. Accept only a path on this site, so
  the link cannot be used to send someone elsewhere.
- Show the prompt **before** someone fills in a form, not when they save.
- Header: **Sign in** and **Create account** when signed out. Both must fit at
  360 px.
- Rewrite the general 401 and 403 messages in `userMessage.ts` and
  `AuthContext.tsx`, which currently say an API key is needed.
- Add a check that fails when a page outside Settings and Account links to
  `/settings/session` or tells people to connect an API key. The secondary link
  on the sign-in page is the one exception.

**Docs:** correct the web instructions in `get-a-write-key.md`, and state in
`list-or-enrich-your-facility.md` and `add-a-design.md` that saving needs an
account.

**Done when** a signed-out visitor who clicks **New design** or **New facility**
can register and arrive at that form without seeing the words "API key".

### 2. Make the forms explain themselves

- **Create account:** show the username and password rules under the fields
  before typing. Say that a username is not an email address. Add show/hide
  password, and explain that the display name is what others see.
- Say plainly that the account belongs to this node and will not work on others.
- Put each error beside its field, keep what was typed, and announce it to
  screen readers. Errors about the whole form go above the button.
- **Sign in:** add **Forgot your password?** and the secondary key link. After a
  failed sign-in, point to recovery.
- **Recover:** say where the code came from (the page shown at sign-up, or
  `ohm-recovery-code.txt`) and what to do without one. Today that means starting
  a new account, so say that the old records stay with the old account.
- **After sign-up:** keep the recovery code step, then **Continue** to where they
  were going. With no destination, offer **Add a design**, **List a facility**
  and **Browse**. Move the DID to the account page.
- Use the same words everywhere: *account*, *sign in*, *create account*. Keep
  *identity*, *DID* and *bearer token* out of these pages.
- Give the slowed-down case (too many attempts) its own message with the wait.
- Reuse the same fields in the sign-up box on Generate, so they cannot drift.

**Docs:** rewrite `join-a-node.md` around four tasks: create an account, sign in,
forgot your password, lost your recovery code. Move keys to the end.

**Done when** every refusal the server can give on these three forms has a
message that says what to do next, and a test for it.

### 3. Language model access, and settings that last

One admin setting, **Who can use the language model**:

| Setting | Signed out | Signed in |
|---|---|---|
| **Off** | No | No |
| **Signed-in members** (default) | No | Yes |
| **Everyone** | Yes, up to a daily limit | Yes |

- Put it at the top of **Settings → LLM**, with `ohm llm access` and an admin-only
  endpoint. The page also says whether a provider is connected, since the setting
  does nothing without one.
- Check it in one place that every language model call goes through, including
  the two repair-document routes and the background worker. Add a test that fails
  when a new caller skips it.
- **Everyone** lets strangers spend the operator's money. Require a confirmation
  that says so. Apply a node-wide daily limit to signed-out runs, 20 by default.
  At the limit, offer sign-in or generation without the model.
- `LLM_ENABLED=false` stays a hard off switch. When it is set, the page shows the
  setting as locked and says why. `GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM` keeps
  working: `true` rules out **Everyone**, and `false` is the starting value for
  nodes that already use it. An unset variable leaves the choice to the setting.
- On Generate, say **before** the run whether the model will be used, and why not:
  switched off, needs an account, no provider connected, or skipped by choice.
  Say it again on the result, with **Run again with the language model** when
  that is possible. Today a run without the model says nothing.

Settings that last:

- Store this setting and the sign-up setting with the node's data, not on the
  server's disk. Move an existing `registration.json` across on first start.
- If the stored sign-up setting cannot be read, refuse sign-up and log an error.
  Do not fall back to open.
- Identity keys stay out of the data store on purpose (#530). Give the Azure
  setup lasting storage for them, and warn at startup when a node has members but
  their identities are missing. **Replaced in 0.18.2:** production had no lasting
  storage and lost them, so members' keys are now in the data store, encrypted.

**Docs:** `configure-an-llm.md` leads with the setting and lists the reasons a
run had no model. Update `import-from-a-url.md`, `roles-and-permissions.md`,
`deploy-a-node-on-azure.md` and `upgrades-and-backups.md`.

**Done when** each setting behaves as the table says for a signed-out visitor, a
member and an admin, in both the API and the worker, and both settings survive
replacing the server.

### 4. Record why it failed

- Give each refusal a short, fixed reason, such as `username_taken`,
  `password_too_short`, `invite_expired`, `registration_closed`, `rate_limited`,
  `wrong_credentials` or `recovery_code_unknown`. Return it beside the existing
  message, so the web app no longer has to interpret wording. Existing API
  clients keep working.
- `wrong_credentials` never says whether the username exists.
- Fix the log format first. It drops most fields attached to a line, including
  status code, client address and duration. Keep a fixed list of allowed fields,
  so a new field is added on purpose. In `shielded` mode, leave out the client
  address. Test the text that comes out, not only the logging call.
- Log one line for every sign-up, sign-in and recovery attempt: action, outcome,
  reason and request ID.
- Never log a password, recovery code, invite, username or display name. The
  current "Registered member" line includes the username, so change it.
- Server faults in these paths log as errors, so they stand out from mistyped
  passwords.
- Check the username is free before creating the account. If a later step fails,
  leave no partial account behind. Two people claiming one name at once must
  still give exactly one winner.
- List existing leftover accounts for the operator. Delete none automatically:
  they look the same as accounts an admin created on purpose.

**Docs:** `troubleshooting.md` gains a table of reasons, what each means, and how
to find them in the log. Update the refusal table in `roles-and-permissions.md`.

**Done when** a test produces each reason through the real API and finds it in
the response and in the formatted log line.

### 5. Show operators the numbers

- Count per day: sign-up page opened, form submitted, account created, and
  failures by reason. Do the same for sign-in and recovery.
- Counts only. No usernames, addresses, browser details or per-person trail.
- Counts must survive a restart and add up across server processes. The existing
  metrics live in one process's memory, so they cannot be used for this.
- Show the last 30 days under **People → Members**, for admins and coordinators.
  Highlight a day when people tried to join and nobody succeeded, or when a
  server fault occurred.
- Add the endpoint and the command `ohm identity signup-stats` in the same change.
- Group request paths in `/api/utility/metrics` by route, so it stops listing
  account and job IDs.

**Docs:** `manage-people.md` explains the numbers and what to do about each
reason. `who-can-see-your-data.md` says what is counted and what is not.

**Done when** an operator can answer "did anyone fail to join this week, and
why?" from the web app, without reading logs.

### 6. Keep it working

- Add a new-visitor test on every pull request, in a real browser against a real
  throwaway server. It starts at the home page and only clicks, so it fails if a
  link disappears:
  - choose **New facility**, create an account, save the facility
  - sign out, sign in from the header
  - sign out, recover from the sign-in page, and find the facility still there
- Run it at desktop and 360 px widths.
- Keep it to a few minutes, so it can be a required check. Also run the existing
  membership tests on pull requests that change sign-in, accounts or their pages.
  The full weekly run stays.
- After each release, run a check of the live site that opens the home, sign-up,
  sign-in and recovery pages and confirms the forms load. It creates no account.
- Add one page, **Signing in, accounts and keys**, as the first link under
  *Accounts & access*. It covers which one you need, and how each is obtained.
  Other guides link to it instead of repeating it.

**Done when** removing the recovery link, or sending **New facility** back to the
key page, makes the pull request fail.

## Check on production first

1. **Shared limits.** Sign-in allows 5 attempts a minute per network address, and
   sign-up allows 10. **Checked 2026-12-29, after 0.19.0: visitors shared them.** The
   API logged Azure's own ingress address for everyone, whether they came through
   the website or straight to the API. The fix trusts that range. **Checked
   again after 0.19.1:** fixed for callers who reach the API directly, but the
   website calls it from changing public addresses, so its visitors still shared.
   0.19.2 has the website prove itself with `OHM_PROXY_SECRET`
   ([#746](https://github.com/helpfulengineering/supply-graph-ai/issues/746)).
   **Checked 2026-12-30 on 0.19.2, with the secret set: fixed.** Requests through
   the website are logged with the visitor's own address.
2. **Lasting storage.** Check whether the API's `OHM_FEDERATION_DATA_DIR` folder
   is on mounted storage. **Checked 2026-12-29: it is not.** Since slice 3 the
   sign-up setting no longer depends on it, and since 0.18.2 neither do members'
   identity keys. The node's own federation identity still does, so give it lasting
   storage before turning federation on in production.

## Not in this plan

These depend on the account decisions in step 3:

- how an admin signs in, and how a node gets its first admin
- setup links and password reset links issued by an admin
- the **Create account** and **Create key** forms in Settings
- password length and checking against common passwords
- passkeys (#586)

Until those are settled, someone who loses both the password and the recovery
code cannot get back in. Slice 2 says so plainly.

## Decided

| Question | Decision |
|---|---|
| Count how often the sign-up page is opened? | Yes, as a daily total only |
| Who sees the numbers? | Admins and coordinators |
| How to release? | Slices 1 to 3 as 0.18.1. Slices 4 to 6 in 0.19.0 |
| Who can use the language model? | An admin setting: off, signed-in members, or everyone |
| Its default, and the limit under **Everyone** | Signed-in members. 20 signed-out runs a day across the node |
| What makes someone an admin? (step 3) | A role on their account. They sign in as usual and re-enter their password for admin work. The master key is for setup and emergencies |
| How does a node get its first admin? (step 3) | A one-time setup link, printed by the installer or created with the master key. On an existing node the master key can also make a member an admin |
| Who can create setup and password reset links? (step 3) | Admins only. Coordinators keep invites |
| How long does admin access stay unlocked? (step 3) | 30 minutes since the last admin action, 4 hours at most. The password is asked for again before creating a setup or reset link or changing a role |
| What are the password rules? (step 3) | Members: at least 10 characters. Admins: at least 15, set when they become an admin. Both are checked against a list of common passwords that ships with OHM. No required symbols or digits, and no forced changes. Existing passwords keep working until they are next set |
| What replaces **Create account** in Settings? (step 3) | **Add a person**: an admin enters a display name and gets a one-time setup link. Accounts already made without a sign-in are marked "Cannot sign in yet" and can be sent a link. Their records and keys stay |
| What replaces **Create key** in Settings? (step 3) | **Add a script**: a service account of its own, with no password and no website sign-in, read or write access, never admin, and a key that expires. Its records carry its name and the key can be replaced without losing them. Keys made before this keep working and are listed as "Older keys" |
| Do the API and command line change for these? (step 3) | Existing calls keep working |
| Can a grant make someone an admin? (step 3) | No. The role on the account is the only way for a person. Issuing an admin grant is refused, existing ones stop working on upgrade, and the people affected are listed in the log and under **People → Members**. Admin keys, the master key and all other grants are unchanged |

## Try it with real people

After slice 2, ask three to five people who have never used OHM to list a
facility, then come back the next day and sign in. Watch without helping. Write
down where they hesitate, and fix that before building step 3.
