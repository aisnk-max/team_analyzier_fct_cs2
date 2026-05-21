# FACEIT CS2 Analyzer

FastAPI service for looking up FACEIT CS2 player profiles, recent match history, and a basic summary of recent results.

## Setup

1. Create and activate a virtual environment. Python 3.10+ is recommended.

```bash
python -m venv .venv
.venv\Scripts\activate
```

If your terminal still points `python` to an older installation, use your Python 3.14 executable directly:

```bash
C:\Users\Anton\AppData\Local\Programs\Python\Python314\python.exe -m venv .venv
.venv\Scripts\activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Create a `.env` file:

```bash
copy .env.example .env
```

4. Add your FACEIT API key to `.env`:

```env
FACEIT_API_KEY=your_real_key_here
```

## Run

```bash
uvicorn app.main:app --reload
```

The API will be available at:

- `http://127.0.0.1:8000`
- Swagger docs: `http://127.0.0.1:8000/docs`

## Frontend

The React dashboard lives in `frontend/` and calls only the local FastAPI backend at `http://127.0.0.1:8000`.

```bash
cd frontend
npm install
npm run dev
```

If PowerShell blocks the `npm` script shim on Windows, use:

```powershell
npm.cmd install
npm.cmd run dev
```

The Vite app will be available at the URL printed by Vite, usually `http://127.0.0.1:5173`.

## Endpoints

### Health check

```http
GET /health
```

### Player profile

```http
GET /player/{nickname}
```

Returns the FACEIT player profile for the provided nickname.

### Recent CS2 matches

```http
GET /player/{nickname}/matches?limit=50&force_refresh=false
```

Returns recent FACEIT CS2 match history for the player.

### Recent match summary

```http
GET /player/{nickname}/summary?limit=50&force_refresh=false
```

Returns one-player, dashboard-friendly personal analytics:

- nickname
- player ID
- FACEIT ELO
- FACEIT skill level when available
- region
- matches analyzed
- wins and losses
- winrate
- current streak
- average kills, deaths, assists
- average KD
- average HS%
- average K/R ratio when FACEIT provides it
- average ADR when FACEIT provides it
- map statistics
- recent matches

Set `force_refresh=true` on the matches or summary endpoint to bypass cached FACEIT responses and refresh the stored data.

Unavailable FACEIT stats are returned as `null` instead of failing the request.

FACEIT match history does not provide reliable historical ELO deltas, so this API only returns current `faceit_elo` and `skill_level` from the player profile. It does not estimate or return per-match ELO changes.

### Player analytics bundle

```http
GET /player/{nickname}/analytics?limit=50&force_refresh=false
```

Returns the dashboard bundle in one backend pass:

- summary
- advancedSummary
- insights
- mapInsights
- actionPlan

The React dashboard uses this endpoint to avoid calling five player analytics endpoints for the same nickname and match window.

### Advanced summary

```http
GET /player/{nickname}/advanced-summary?limit=50&force_refresh=false
```

Extends the personal summary with advanced FACEIT match stats when available:

- average entry rate
- average entry success rate
- average first kills
- average flash success rate
- average utility damage
- average utility damage per round
- average enemies flashed
- average clutch kills
- average sniper kills
- average MVP count
- average pistol kills
- average 1v1 win rate
- average 1v2 win rate
- estimated role
- role scores
- strengths
- weaknesses

Advanced stats are read from FACEIT `match_stats`; missing fields return `null`.

### Gameplay insights

```http
GET /player/{nickname}/insights?limit=50&force_refresh=false
```

Returns AI-style rule-based gameplay insights generated from the player's actual stats:

- strengths
- weaknesses
- recommendations
- best maps
- avoid maps
- detected playstyle
- consistency score
- confidence score

Insights use map performance, recent form, streaks, ADR trends, entry success, utility impact, clutch stats, role scores, and win/loss patterns. No external AI service is called.

### Map insights

```http
GET /player/{nickname}/map-insights?limit=50&force_refresh=false
```

Returns one block per valid CS2 map with:

- map label
- matches, wins, losses, winrate
- average KD, ADR, HS%
- map-specific entry, flash, utility, enemy-flashed, and clutch averages
- strengths
- weaknesses
- recommendations
- badges
- confidence score

Map insights compare each map against the player's overall averages and skip invalid map names.

### Action plan

```http
GET /player/{nickname}/action-plan?limit=50&force_refresh=false
```

Returns short pre-game recommendations:

- summary
- recommended maps
- avoid maps
- role recommendation
- session advice
- utility focus
- consistency advice
- risk level
- priority actions
- quick tips

The action plan is generated from map insights, recent form, ADR trend, streaks, utility impact, entry success, clutch stats, role detection, and consistency score.

### Team / stack summary

```http
POST /team/summary
```

Request body:

```json
{
  "team_name": "My Stack",
  "players": ["Kapooya_", "Player2", "Player3", "Player4", "Player5"],
  "per_player_limit": 100,
  "max_matches_to_analyze": 100,
  "stack_detection_mode": "relaxed_stack",
  "minimum_players_together": 4,
  "strict_full_stack": false,
  "force_refresh": false,
  "force_refresh_match": false,
  "max_faceit_requests_per_analysis": 75
}
```

Discovers stack matches by fetching recent CS2 history for all 5 players, collecting candidate match IDs, inspecting match rosters, and including matches where enough requested players are together on the same faction.

Stack detection modes:

- `strict_full_stack`: requires all 5 players
- `relaxed_stack`: requires 4 of 5 players and is the default
- `core_stack`: requires 3 of 5 players

`minimum_players_together` can be `5`, `4`, or `3`. Match details and stats are fetched once per unique candidate match ID. Matches are skipped when not enough requested players are on the same team or match stats are unavailable.

If no stack matches are found in the selected roster window, the response includes:

```text
No stack matches found in selected history window.
```

Increase `per_player_limit` to search a wider history window.

Returns:

- team name and resolved players
- detected stack games from match rosters
- fully analyzed games where FACEIT match stats are available
- missing FACEIT stats count
- wins, losses, winrate, current streak
- best and worst maps
- map stats
- team averages for kills, deaths, assists, KD, ADR, HS%, entry success, flash success, utility damage, and enemies flashed
- per-player contribution stats and estimated role
- recent full-stack matches
- full-stack, 4-stack, and core-stack detected counts
- core lineup analysis with common teammates, 4-man groups, 5-man groups, and stack frequency
- debug metadata with roster detection counts, missing stats count, candidate match count, per-player history counts, and analyzed count

Important count fields:

- `detected_stack_matches`: stack games detected by roster inspection before FACEIT stats filtering
- `analyzed_matches_with_stats`: games that could be fully analyzed from FACEIT `match_stats`
- `matches_analyzed`: backward-compatible alias of `analyzed_matches_with_stats`
- `excluded_due_to_missing_stats`: detected stack games skipped because public FACEIT stats were unavailable
- `full_stack_detected`, `four_stack_detected`, `core_stack_detected`: roster-based detected counts

### Team / stack insights

```http
POST /team/insights
```

Uses the same request body as `/team/summary` and returns:

- strengths
- weaknesses
- recommendations
- suggested maps
- avoid maps
- role balance
- utility balance
- entry balance
- advanced entry analysis
- clutch risk
- team playstyle and identity summary
- stack stability score
- suggested team adjustments
- confidence score

Map suggestions and avoid-map calls require at least 3 full-stack matches on that map. Smaller samples are treated as caution only.

### Team / stack veto assistant

```http
POST /team/veto-assistant
```

Uses the same request body as `/team/summary` and returns:

- recommended bans
- recommended picks
- comfort maps
- risky maps
- veto summary
- per-map confidence

The veto assistant trusts only maps with at least 3 full-stack matches. It scores picks and bans using team winrate, team KD, team ADR, team entry success, and sample quality.

### Team Analysis Result Cache

Team analytics responses are cached for 30 minutes in `data/cache.db` in the `team_analysis_cache` table.

Cached endpoints:

- `POST /team/summary`
- `POST /team/insights`
- `POST /team/veto-assistant`

The cache key is built from resolved FACEIT player IDs, stack detection mode, minimum players together, per-player history limit, and max matches to analyze. Player order does not affect the cache key. `team_name` is not part of cache identity.

If `force_refresh=false`, a cached team result is returned before fetching match histories, match details, or match stats. If `force_refresh=true`, the final team cache is bypassed and refreshed.

Team responses include:

- `served_from_team_cache`
- `team_cache_age_seconds`
- `faceit_requests_used`
- `match_cache_hits`
- `match_cache_misses`
- `match_details_cache_hits`
- `match_stats_cache_hits`
- `match_stats_missing_count`
- `requests_saved_by_match_cache`
- `partial_data_warning`

### Aggressive Match-Level Cache

Immutable FACEIT match data is cached in `data/cache.db` in the `match_cache` table.

Cached fields include:

- match details JSON
- match stats JSON
- parsed summary placeholder
- fetch timestamps
- availability flags
- missing-stats marker
- last error

Match details and match stats are treated as immutable. Once `details_available=true` or `stats_available=true`, the backend does not re-fetch them from FACEIT during normal analysis. `force_refresh=true` bypasses only the final team analysis cache; it does not refetch immutable match details or stats. To refetch match-level data, send `force_refresh_match=true`.

When FACEIT stats are missing, the backend stores `stats_missing=true` and avoids retrying that match for 24 hours. This prevents repeated requests for matches where the public API does not expose player stats.

Each team analysis has a FACEIT request budget:

- default `max_faceit_requests_per_analysis`: `75`
- if the budget is exceeded, the backend stops new FACEIT requests, continues with cached or partial data, and returns:

```text
FACEIT request budget exceeded. Results may be partial.
```

### API usage

```http
GET /api-usage
GET /api-usage/recent
```

Tracks FACEIT API cache hits and real outgoing requests in SQLite.

`/api-usage` returns:

- requests in the last 5 minutes, 15 minutes, 1 hour, and 24 hours
- real FACEIT requests in the last hour
- cache hits and cache hit rate in the last hour
- 429 rate limit count and last 429 timestamp
- top endpoints in the last hour

`/api-usage/recent` returns the last 100 request log rows.

## Manual Test

With the server running, open Swagger UI:

```text
http://127.0.0.1:8000/docs
```

Or test from PowerShell:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/player/s1mple/analytics?limit=50&force_refresh=true"
Invoke-RestMethod "http://127.0.0.1:8000/player/s1mple/summary?limit=50&force_refresh=true"
Invoke-RestMethod "http://127.0.0.1:8000/player/s1mple/advanced-summary?limit=50&force_refresh=true"
Invoke-RestMethod "http://127.0.0.1:8000/player/s1mple/insights?limit=50&force_refresh=true"
Invoke-RestMethod "http://127.0.0.1:8000/player/s1mple/map-insights?limit=50&force_refresh=true"
Invoke-RestMethod "http://127.0.0.1:8000/player/s1mple/action-plan?limit=50&force_refresh=true"
Invoke-RestMethod "http://127.0.0.1:8000/api-usage"
Invoke-RestMethod "http://127.0.0.1:8000/api-usage/recent"
```

Team analytics example:

```powershell
$body = @{
  team_name = "My Stack"
  players = @("Kapooya_", "Player2", "Player3", "Player4", "Player5")
  per_player_limit = 100
  max_matches_to_analyze = 100
  strict_full_stack = $true
  force_refresh = $false
} | ConvertTo-Json

Invoke-RestMethod "http://127.0.0.1:8000/team/summary" -Method Post -ContentType "application/json" -Body $body
Invoke-RestMethod "http://127.0.0.1:8000/team/insights" -Method Post -ContentType "application/json" -Body $body
Invoke-RestMethod "http://127.0.0.1:8000/team/veto-assistant" -Method Post -ContentType "application/json" -Body $body
```

Expected response shape:

```json
{
  "nickname": "s1mple",
  "player_id": "...",
  "faceit_elo": 3000,
  "skill_level": 10,
  "region": "EU",
  "matches_analyzed": 50,
  "wins": 3,
  "losses": 2,
  "winrate": 60.0,
  "current_streak": { "type": "win", "count": 2 },
  "avg_kills": 20.4,
  "avg_deaths": 16.2,
  "avg_assists": 4.8,
  "avg_kd": 1.26,
  "avg_hs_percent": 48.5,
  "avg_kr_ratio": 0.82,
  "avg_adr": 86.1,
  "map_stats": [],
  "recent_matches": []
}
```

## SQLite Cache

FACEIT API responses are cached in `data/cache.db`, which is created automatically on first use. Failed FACEIT API responses are not cached.

Cache TTLs:

- player profile: 24 hours
- match history: 30 minutes
- match stats: 7 days

Responses are cached by request key, including the request path and query parameters.

## API Usage Tracking And Safety

Every FACEIT API lookup is logged in `data/cache.db` in the `api_request_log` table. The log records:

- endpoint and method
- status code
- whether the response came from cache
- whether `force_refresh=true` was requested
- response time
- error message when available

The backend prints lightweight logs for cache hits, cache misses, real FACEIT requests, 429 rate limits, and cooldown mode.

Safety guards:

- More than 8000 real FACEIT requests in the last hour blocks `force_refresh` requests.
- More than 9000 real FACEIT requests in the last hour blocks all new FACEIT requests and serves cached data when available.
- A FACEIT `429 Too Many Requests` response enables a 10-minute cooldown. During cooldown the backend avoids new FACEIT requests and serves cached data when available.

When safety mode blocks a request and no cached data is available, the API returns:

```text
FACEIT API usage is too high. Serving cached data only.
```

## Error Handling

The API maps common FACEIT failures to clear HTTP responses:

- `401`: FACEIT API authentication failed
- `404`: FACEIT resource not found
- `502`: FACEIT API returned an error or could not be reached
- `504`: FACEIT API request timed out

The FACEIT API key is loaded from `.env` and is never returned in API responses.
