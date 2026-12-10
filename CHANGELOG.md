# Changelog

## 0.4.0 (2026-12-10)

- `get_plays` checks that ESPN's pages agree, and its `count` is ESPN's. A page repeated by ESPN was added again (duplicate plays), an empty page before the advertised last ended the list early (a partial list), and `count` was the number read whatever ESPN counted, all without an error. Now a page must be the one asked for (`pageIndex`), no play may come twice (by `id`), no page before `pageCount` may be empty, a page without `pageCount` or `count` (or with null) keeps the last ones known instead of ending the list early, a later page may not lower them, and the plays must number ESPN's `count`; if not, the plays are read once more, then `ESPNFootballParseError` is raised. ESPN's plays carry these fields (checked on 671401: `count` 207, `pageIndex` 1–3 in pages of 100, 207 distinct ids).

## 0.3.1 (2026-12-09)

- Retries honour the response's `Retry-After` header (seconds or an HTTP date): a 429 with `Retry-After: 30` was retried after 1 s. Without the header, or with one that can't be read, the wait is 1 s, 2 s, 4 s… up to `MAX_RETRY_WAIT` (60 s) as before. Leading zeros are allowed (`000030` is 30 s). A `Retry-After` longer than `MAX_RETRY_WAIT` raises the response's error at once (`ESPNFootballTooManyRequestsError` for a 429) instead of retrying sooner than asked.

## 0.3.0 (2026-12-09)

- Stage scores are only given when ESPN's data establishes them and the stage is over. A finished match without extra time has its final score as `full_time` even when ESPN's goal list is incomplete; goals that don't account for the score, and per-period scores that don't add up to it, are no longer used. A shoot-out straight after 90 minutes no longer gives an `after_extra_time` score (Copa América 2024: Argentina–Ecuador): ESPN sends zero scores for both periods of extra time in any match decided on penalties, so extra time now counts as played only when something happened in it (a key event in period 3 or 4, such as the start of the goalless extra time in the 2022 FA Cup final, a score in it, or an after-extra-time status or note), and a live match has no `full_time` until the second half is over (one at half time had one).
- A per-period score sent as `null` keeps its place: it was left out, moving the periods after it one earlier, so a match with both first-half scores `null` and a 1–0 second half reported `half_time` 1–0. Such a half is now None unless the goals account for it, and `null` slots no longer count towards extra time.
- `get_plays` and the package description no longer claim every play or every touch: they describe the play-by-play as ESPN supplies it.
- README: the example now fetches a match's details once and reads the typed match (`parse_match`), line-ups and commentary from them; it fetched the same details three times (`match`, `get_line_ups`, `get_commentary`).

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
