# Haricot

Personal, self-hosted dashboards under `*.haricot.dev`, running on a Raspberry Pi with Docker
Compose:

- **Diabetes** (`diabetes.haricot.dev`): live CGM glucose from GlucoDataHandler, insulin and
  carbs from Glooko exports, statistics, AGP, infusion set changes and notes.
- **Fitness** (`fitness.haricot.dev`, planned): Strava activities with glucose and insulin
  overlaid.
- **Cheese** (`cheese.haricot.dev`): our cheese advent calendar, one door per December day
  with both grades and a comment, and a page to browse, filter and sort every cheese since 2024.

Single user. The source of truth for design and decisions is
[docs/architecture.md](docs/architecture.md); development notes are in [CLAUDE.md](CLAUDE.md).

## Connect an LLM (MCP server)

The diabetes data is available to AI agents through a remote MCP server at:

```
https://diabetes.haricot.dev/mcp
```

It is **read-only**: the agent can query and analyse, never change anything. Glucose comes in
mmol/L, times in Europe/Zurich local time. Strava data is never exposed (Strava API terms).

### How login works

The server sits behind Cloudflare Access with **Managed OAuth**: Access acts as the OAuth
server. When you add the server to a client, it registers itself and opens the Access login in
your browser; log in with the usual One-time PIN. After that the client gets tokens on its own
(access token 15 min, refreshed for up to 2 weeks), then asks you to log in again.

### Claude (claude.ai web, Desktop and mobile apps)

1. On claude.ai, open **Settings → Connectors → Add custom connector**.
2. Name: `Haricot diabetes`; URL: `https://diabetes.haricot.dev/mcp`. Leave the advanced OAuth
   fields empty.
3. Click **Connect** and log in with the One-time PIN.
4. In a chat, enable the connector in the tools menu (the sliders icon).

The connector is tied to your account, so it also appears in the Desktop and mobile apps.

### Claude Code

```
claude mcp add --transport http --scope user haricot https://diabetes.haricot.dev/mcp
```

Then run `/mcp` in Claude Code, select `haricot` and authenticate; the browser opens the Access
login. `--scope user` makes it available in every project.

### Other MCP clients

Any client that supports remote MCP servers over Streamable HTTP with OAuth (dynamic client
registration, RFC 8707 resource indicators) should work with the same URL. Clients that
redirect to `localhost` or `127.0.0.1` are allowed; for a client with another redirect URI, add
it to the allowed redirect URIs of the `/mcp` Access application (Managed OAuth settings).

### Tools

| Tool | What it gives the agent |
| --- | --- |
| `get_current` | Latest glucose and trend, infusion set status, how far each data source reaches |
| `get_statistics` | All dashboard statistics for a window (TIR, GMI, CV, GRI, insulin, set wear) with targets |
| `compare_periods` | Two windows side by side with difference and better/worse |
| `get_daily_summary` | One row per day: time in ranges, mean, episodes, insulin, carbs |
| `get_glucose` | Readings, raw or bucketed (mean/min/max) for long windows |
| `get_daily_pattern` | AGP: percentiles per 15 min of the day |
| `get_insulin` | Boluses with carbs, daily totals, pump alarms, basal rate (short windows) |
| `find_episodes` | Lows/highs with context: boluses and carbs before, notes, set age, alarms |
| `get_window_context` | Everything for a window of up to 3 days, e.g. a workout or a night |
| `list_notes`, `list_set_changes` | Manual entries |

The server also sends the agent instructions about the data (sources, units, caveats), so you
don't need to explain them in your prompt.

### Example prompts

- "How were my last 14 days compared with the 14 before? What changed most?"
- "Find my lows in the last month and look for a common cause."
- "Do I have a recurring pattern at night or after breakfast?"
- "My ride yesterday was 17:30–19:10. What did my glucose do during and after it?"
  (With Strava's own MCP server connected too, the agent can look up the ride itself.)

### Things to know

- **Insulin data lags.** It only arrives with a manual Glooko export (Data page), so recent days
  may have glucose but no insulin yet. The agent sees this in `get_current`.
- **Privacy.** Every tool call sends health data to the AI provider of the client you use.
- **Medical.** Answers are informational; therapy changes go through the care team.
- **Logging.** Every tool call is logged on the Pi (`docker compose logs app | grep mcp`).
- **Revoking access.** In Zero Trust, revoke your sessions (Users), or turn Managed OAuth off on
  the `/mcp` Access application.

### Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Client says it can't connect or authorize | Check that the `/mcp` Access application has Managed OAuth on and the client's redirect URI is allowed |
| `403` after a successful login | The `/mcp` application's AUD tag is missing from `CF_ACCESS_AUD` in `~/haricot/.env` on the Pi; add it (comma-separated) and run `docker compose up -d`. The app log shows `Audience doesn't match` |
| Agent asked to log in again | The 2-week grant session expired; log in again |

After any change to Access, check that GDH uploads still work: a `POST` to `/api/v1/entries`
without a secret must answer `401`, not `302` (see CLAUDE.md).
