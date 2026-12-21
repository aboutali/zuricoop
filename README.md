# zuricoop

zuricoop watches the vacancy pages of cooperatives, foundations and the city in and around Zürich.
It reports every new affordable flat to Telegram and to a web dashboard within minutes.
It reads each organisation's own website and newsletter only; it never queries portals such as Flatfox or Homegate.

## How it works

| Step | What happens |
|---|---|
| Registry | `registry/orgs.yaml` (Stadt Zürich) and `registry/orgs_agglo.yaml` (agglomeration) list each organisation with its vacancy page, project page, waitlist and membership terms. |
| Fetch | A polite HTTP client fetches each page once per run. It respects robots.txt, waits between requests per host and sends conditional requests. |
| Detect change | The page's main text gets a hash. An unchanged hash ends the work for that page. |
| Extract | Claude Haiku turns a changed page into structured listings: rooms, rent, subsidy, deadline, lottery, apply link. Fixed selectors (`html_list`) or WordPress JSON feeds (`wp_json`) skip the model. |
| Rules | `rules.py` drops flats you cannot get: subsidised flats, the occupancy rule, the city's income ceiling, age or children limits, your rent and room limits. |
| Alert | Telegram sends each eligible new flat with the buttons Open, Apply and Skip. |
| Store | Public listing data lives as JSON Lines on the `data` branch. The dashboard on GitHub Pages reads it. |

Lanes set the rhythm:

| Workflow | Schedule | Scope |
|---|---|---|
| `hot.yml` | every 10 min | organisations with `hot: true`, newsletters, Telegram buttons |
| `normal.yml` | hourly | all other vacancy pages |
| `daily.yml` | daily 04:23 UTC | new-build project pages, health report, dashboard |
| `discover.yml` | weekly and on registry changes | live check of every registry URL, search for missing organisations |
| `test.yml` | every push | lint, tests, registry check |

## Setup

1. Make the repository public. Public repositories get unlimited GitHub Actions minutes.
2. Create a Telegram bot.
   - Message @BotFather and send `/newbot`.
   - Copy the token.
   - Send any message to your new bot.
   - Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
3. Create an Anthropic API key at console.anthropic.com. Expect about CHF 2–5 per month.
4. Create a mailbox for newsletters, for example a new Gmail account with an app password.
   Subscribe it to the newsletters listed in `registry/waitlists.md`.
5. Add these repository secrets under Settings → Secrets and variables → Actions:

   | Secret | Content |
   |---|---|
   | `ANTHROPIC_API_KEY` | API key |
   | `TELEGRAM_BOT_TOKEN` | bot token |
   | `TELEGRAM_CHAT_ID` | your chat id |
   | `ZURICOOP_PROFILE` | content of your `profile.yaml` (see `profile.example.yaml`) |
   | `IMAP_HOST` | e.g. `imap.gmail.com` (optional) |
   | `IMAP_USER` | mailbox address (optional) |
   | `IMAP_PASSWORD` | app password (optional) |

6. Set Settings → Pages → Source to "GitHub Actions". Until then `daily` skips the dashboard deploy.
7. Run the workflow `normal` once by hand (Actions → normal → Run workflow). It creates the `data` branch.

Without `ANTHROPIC_API_KEY` the bot still runs. It then reports changed pages without parsing them.

## Local use

```sh
uv sync
cp profile.example.yaml profile.yaml        # edit your household data
uv run zuricoop validate                    # load the registry, list gaps
uv run zuricoop probe --org pwg             # check registry URLs live
uv run zuricoop run --lane hot --dry-run    # print alerts, save nothing
uv run zuricoop health                      # last success and failures per organisation
uv run zuricoop site --out site-build       # build the dashboard
uv run zuricoop discover --limit 20         # find organisations missing from the registry
uv run pytest
```

## Registry maintenance

- Add or fix an organisation in `registry/*.yaml`. The schema is `Org` in `src/zuricoop/models.py`.
- Set `verified` to the date of your last check.
- Set `portal_only_risk: true` when the organisation's page only links to a portal. Such flats can stay invisible.
- Set `render: true` for pages that need JavaScript. Then install the extra: `uv sync --extra render && uv run playwright install chromium`.
- Regenerate the overviews with `uv run python scripts/registry_docs.py`.

## Known limits

- **City of Zürich:** `www.stadt-zuerich.ch` drops connections from GitHub's data centres (checked 2026-12-17).
  The city entry therefore fails on GitHub Actions. Two ways around it:
  - Register a self-hosted runner on a machine with a home connection, and run the `hot` lane there.
  - Subscribe the newsletter mailbox to the city's e-mails about free flats and new builds.
- **Members only:** many cooperatives fill flats internally. `registry/memberships.md` lists where membership helps.
- **No public channel:** about half of the registry has no vacancy page yet. `zuricoop probe` and the weekly
  `discover` workflow list them; most publish nothing and fill flats by waitlist.
- **Portals:** some organisations only link to Flatfox, Homegate or newhome. They carry `portal_only_risk: true`;
  flats that appear only on a portal stay invisible by design.

## Privacy

- The repository and the `data` branch hold public information only: organisations, listings and page states.
- Your profile lives in the `ZURICOOP_PROFILE` secret. Eligibility results never leave the run.
- Telegram button presses (skip, apply) stay in the GitHub Actions cache. Pull requests from forks can read that cache after you approve their workflows, so approve only people you trust.
- A later phase moves application data to a separate private repository.

## Roadmap

1. Core scraper, Telegram alerts, dashboard. Done.
2. Full coverage: run `discover`, verify each organisation, fill vacancy pages for the remaining entries.
3. New builds: alerts when a letting window opens.
4. Applications: the bot prepares each application; you confirm every submission in Telegram.
