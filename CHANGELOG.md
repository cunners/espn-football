# Changelog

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
