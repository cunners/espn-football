# Changelog

## 0.2.0 (2026-12-09)

- Every error raised is an `ESPNFootballError`. A shoot-out score that isn't a whole number raised `ValueError`, and a `null` list (a league's teams, a match's competitors) or a wrongly-typed field raised `TypeError` or `AttributeError`: required fields now raise `ESPNFootballParseError` naming the field, optional ones are read as None or left out, and the public parsers turn any other shape error into an `ESPNFootballParseError`.
- `team()` raises `ESPNFootballNotFoundError` for an unknown club: ESPN answers it with HTTP 200 and `{}` (which `get_team` returns as it is).
- ESPN's not-found code in a server error (`500` with `{"code": 2404}`, for an unknown club's schedule) raises `ESPNFootballNotFoundError` at once instead of being retried and raised as a connection error.
- `get_scoreboard` and `get_plays` check the JSON they read themselves: `events` or `items` that isn't a list, or a `pageCount` that isn't a whole number, raise `ESPNFootballParseError` (they raised `TypeError` and `ValueError`). `get_plays` stops at an empty page and reads at most 10 pages (10,000 plays).
- Numbers must be finite: a score or attendance of `1e309` (infinity) is read as unknown, and a shoot-out score of infinity raises `ESPNFootballParseError` (both raised `OverflowError`). Integers are read exactly, never through a float, so one too large for a float (a 400-digit `pageCount`) meets the page cap instead of raising `OverflowError`.
- Scores, per-half scores and attendances sent as text are read exactly: `"9007199254740993"` was read as 9007199254740992, through a float.
- JSON nested too deep to decode raises `ESPNFootballParseError` (it raised `RecursionError`).
- The wait between retries doubles up to `MAX_RETRY_WAIT` (60 s) and stays there: a large `retries` (1,025) raised `OverflowError` working out the wait.
- Wrong arguments are refused before any request: `retries` below 0 raises `ValueError` (it raised `AssertionError`), and a `day` that isn't a `datetime.date` raises `TypeError` (it raised `AttributeError`).
- README: what's raised when, and how ESPN answers for things that don't exist.

## 0.1.2 (2026-12-09)

- Published to PyPI: `pip install espn-football`.
- README: personal, non-commercial use, in line with ESPN's terms.
- README: every method's full signature and which accept `"all"`; that `day` is a `datetime.date` and `season` is ignored with `fixtures=True`; what callers can rely on (a part left out by `get_match_parts` against None from a single-part method, how far back ESPN's data goes, when typed scores are None); and the client's settings (`timeout`, `retries`, `close()`, bringing your own `httpx.Client`). The example copes with an empty season.

## 0.1.1 (2026-12-09)

- `get_scoreboard` no longer cuts off at 100 matches: it asks ESPN for up to 1,000 (`SCOREBOARD_LIMIT`), takes a smaller `limit`, refuses a larger one (ESPN only returns 25 matches if the limit > 1000), and logs a warning when a scoreboard comes back full and may be incomplete.

## 0.1.0 (2026-12-09)

- First release. One method per kind of ESPN data, returning ESPN's JSON as it is: a league's clubs, table, scoreboard and news; a club, its squad and its schedule (results and fixtures across league and cups); a match's details in full, each part of them on its own (`MatchPart`: header, key events, info, line-ups, commentary, team stats, leaders, odds, pick centre, standings, last five games, season series, news, article, broadcasts, videos) or several from one request (`get_match_parts`); and every play of a match (ESPN's core API).
- Typed models for clubs, a club's schedule and a match: competition with season and round, score at half time, full time, after extra time and on penalties, goals with minute, kind and the player's full and short names, cards, ground and attendance.
- `MATCH_PARTS`: the parts `parse_match` reads, so a match can be kept compactly and parsed later.
- Errors as `ESPNFootballError` subclasses; network errors, rate limits and server errors retried.
