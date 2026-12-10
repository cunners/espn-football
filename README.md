# espn-football

Python wrapper for ESPN's public football (soccer) data, for any club or league ESPN covers:
clubs and squads, fixtures and results across league and cups, league tables, scoreboards and
news, and each match in full: the score by stage, goals and cards, line-ups, commentary, team
stats, odds and the play-by-play ESPN supplies.

It has one method per kind of data, returning ESPN's JSON as it is, so you take what you need.
For the commonest uses there are typed models too: a club's schedule and a match's result.

ESPN's feed needs no key or account. It is **unofficial**: ESPN can change it without notice.
Everything that reads its shape is in one module (`espn_football/parse.py`), and a change shows as
an `ESPNFootballParseError` naming what's missing, so a fix is usually a small release.

## Install

```sh
uv add espn-football
# or
pip install espn-football
```

Needs Python 3.12+ and [httpx](https://www.python-httpx.org/).

## Use

```python
from espn_football import ESPNFootball, MatchPart, parse_match

with ESPNFootball() as espn:
    # A club's results this season (any competition), oldest first. 369 is Middlesbrough.
    for fixture in espn.schedule("369"):
        print(
            fixture.kickoff,
            fixture.competition.name,
            fixture.competition.stage,
            fixture.home.team.name,
            fixture.home.score,  # None before kick-off
            "-",
            fixture.away.score,
            fixture.away.team.name,
        )

    # Fixtures still to play (always this season), and an earlier season (the year it starts).
    upcoming = espn.schedule("369", fixtures=True)
    played = [f for f in espn.schedule("369", season=2009) if f.status == "final"]

    if played:  # a season can be empty: a club ESPN doesn't cover then, or one not yet started
        # One match in full, fetched once: the typed match and the rest of ESPN's data are read
        # from the same response. (`espn.match(id)` fetches and parses it in one call, when the
        # typed match is all you need.)
        details = espn.get_match_details(played[0].id)
        match = parse_match(details)
        print(match.half_time, match.full_time, match.after_extra_time, match.penalties)
        for goal in match.goals:
            print(goal.minute, goal.player, goal.kind)  # 45+4' Jordan Ayew penalty
        reds = [card for card in match.cards if card.colour == "red"]

        # Anything else about it, as ESPN sends it: line-ups, commentary… (None if it has none)
        line_ups = details.get(MatchPart.LINE_UPS)
        commentary = details.get(MatchPart.COMMENTARY)

    # A league's clubs, e.g. to find a club's id, and its table.
    clubs = espn.teams("eng.2")
    table = espn.get_standings("eng.2")
```

## The client

```python
ESPNFootball(timeout=30.0, retries=2, http=None, sleep=time.sleep)
```

| Argument | Meaning |
|---|---|
| `timeout` | Seconds before a request gives up, for the client's own `httpx.Client`. |
| `retries` | How many more times a request is tried after a network error, a rate limit (429) or a server error (5xx): `retries=2` means up to 3 tries. Between tries it waits as long as the response's `Retry-After` header says (seconds or a date), when the server sends one; otherwise 1 s, 2 s, 4 s…, at most `MAX_RETRY_WAIT` (60 s). A `Retry-After` longer than `MAX_RETRY_WAIT` raises the error at once (`ESPNFootballTooManyRequestsError` for a 429), with the response on its `response`. Other errors (404 and other 4xx) are raised at once. |
| `http` | An `httpx.Client` to use instead of the client's own (see below). |
| `sleep` | What waits between retries; pass a no-op in tests. |

Use it as a context manager (`with ESPNFootball() as espn:`) or call `espn.close()` when done:
either closes the client's own `httpx.Client`.

**Bringing your own `httpx.Client`** (to share a connection pool, set proxies or headers, or
test with `httpx.MockTransport`):

- Give it ESPN's site API as its base URL, `base_url=espn_football.BASE_URL`: most methods ask
  for paths relative to it. Standings and plays use absolute URLs (`STANDINGS_URL`, `CORE_URL`).
- `timeout` and the `User-Agent` header are then yours to set; the client sets
  `follow_redirects=True` on its own.
- You own its lifecycle: `close()` and leaving the `with` block don't close a client you passed in.

```python
import httpx
from espn_football import BASE_URL, ESPNFootball

with httpx.Client(base_url=BASE_URL, timeout=10, follow_redirects=True) as http:
    espn = ESPNFootball(http=http, retries=0)
    print(espn.team("369").name)
```

## Methods

Every `get_*` method returns ESPN's JSON as it is (a `dict`, or for a match part whatever ESPN
has there). Ids are ESPN's, as strings. `league` is an ESPN slug (see Competitions); `"all"`
(`ALL`) means every competition, and only some of ESPN's endpoints accept it: the column below
says which. `season` is the year a season starts (2009 for 2009-10); None is the current one.
`day` is a `datetime.date`.

### Leagues

| Method | `"all"`? | Returns |
|---|---|---|
| `get_teams(league)` | no (404) | the league's clubs this season |
| `get_standings(league, season=None)` | no (400) | the league table |
| `get_scoreboard(league="all", day=None, limit=1000)` | yes | the matches on `day` (None: today, as ESPN reckons it), with their scores |
| `get_news(league="all")` | yes | ESPN's latest stories |

ESPN caps a scoreboard at `limit` matches, 1,000 at most (`SCOREBOARD_LIMIT`, the default). Left
to itself ESPN returns 100, which a busy Saturday across every competition passes (213 matches on
24 August 2024), and above 1,000 it ignores the limit and returns 25, so a larger limit raises
`ValueError`. ESPN gives no total: a scoreboard that comes back full may have been cut short, and
is logged as a warning (logger `espn_football.client`). Ask per league to be sure of every match.

### Clubs

| Method | `"all"`? | Returns |
|---|---|---|
| `get_team(team_id, league="all")` | yes | names, badges, colours, current record |
| `get_squad(team_id, league)` | no (400) | this season's players, in a league the club plays in |
| `get_schedule(team_id, season=None, fixtures=False, league="all")` | yes | a season's results, or with `fixtures=True` the matches still to play |

With `fixtures=True` ESPN ignores `season`: it always returns the current season's fixtures.

### A match

Every match method takes `(event_id, league="all")`, and `"all"` finds a match whichever
competition it's in.

ESPN serves a match as one object. `get_match_details` returns all of it; the others return one
part each. Each method is one request: to have several parts from one request, use
`get_match_parts(event_id, parts)` (e.g. `[MatchPart.LINE_UPS, MatchPart.COMMENTARY]`).

| Method | `MatchPart` | Returns |
|---|---|---|
| `get_match_details(event_id, league="all")` | (all) | everything below, and a few flags |
| `get_match_parts(event_id, parts, league="all")` | (any) | the parts asked for, from one request |
| `get_match_header(event_id, league="all")` | `HEADER` | the clubs, the score by period, competition and round, kick-off, status |
| `get_key_events(event_id, league="all")` | `KEY_EVENTS` | goals, cards and substitutions, with their minute |
| `get_match_info(event_id, league="all")` | `INFO` | the ground and the attendance |
| `get_line_ups(event_id, league="all")` | `LINE_UPS` | each side's eleven and substitutes, formation, player stats |
| `get_commentary(event_id, league="all")` | `COMMENTARY` | text commentary |
| `get_team_stats(event_id, league="all")` | `TEAM_STATS` | possession, shots, corners, fouls… |
| `get_match_leaders(event_id, league="all")` | `LEADERS` | each side's leading players |
| `get_odds(event_id, league="all")` | `ODDS` | betting odds |
| `get_pick_center(event_id, league="all")` | `PICK_CENTER` | odds providers' lines |
| `get_match_standings(event_id, league="all")` | `STANDINGS` | the league table shown with the match |
| `get_last_five_games(event_id, league="all")` | `LAST_FIVE_GAMES` | each side's five matches before |
| `get_season_series(event_id, league="all")` | `SEASON_SERIES` | the clubs' other meetings this season |
| `get_match_news(event_id, league="all")` | `NEWS` | stories linked to the match |
| `get_match_article(event_id, league="all")` | `ARTICLE` | ESPN's match report |
| `get_broadcasts(event_id, league="all")` | `BROADCASTS` | where it was shown |
| `get_videos(event_id, league="all")` | `VIDEOS` | highlight videos |
| `get_plays(event_id, league="all")` | | the play-by-play ESPN supplies, from its core API, all pages: plays such as passes, shots, tackles and fouls with their minute and players, where ESPN has them. `{"count": n, "items": [...]}`, `count` being ESPN's, checked against the plays read |

### Parsed

| Method | Returns |
|---|---|
| `teams(league)` | `list[Team]` (`league` can't be `"all"`) |
| `team(team_id, league="all")` | `Team` |
| `schedule(team_id, season=None, fixtures=False, league="all")` | `list[Fixture]`, oldest first |
| `match(event_id, league="all")` | `Match` |

`match` reads only the parts in `MATCH_PARTS` (the header, key events and info). To store
matches compactly and parse them later, keep `get_match_parts(event_id, MATCH_PARTS)` and pass
it to `parse_match`.

## What you can rely on

### A part ESPN doesn't have

ESPN leaves parts out of a match it has nothing for (no odds for older matches, no report for
most). The two ways of asking say so differently:

- `get_match_parts` **omits the key**: `"odds" in parts` is False. A part ESPN sends as `null`
  is kept, as None.
- The single-part methods (`get_odds`…) **return None** either way: absent and `null` look the
  same.
- A part being there doesn't mean it has anything in it: older matches often have an empty
  commentary list.

### Older matches

ESPN's history goes back a long way, but it thins out, unevenly from match to match. What
sampling English league matches found (coverage differs by league and club, so check before
relying on a part):

| | Found from |
|---|---|
| Schedules (results by season) | 2001-02 |
| Goals, cards, ground, attendance, line-ups | 2001-02 |
| Score per half (`linescores`) | 2011-12; before then half and full time are counted from the goals |
| Text commentary | 2008-09 (the list is there but empty before), not for every match |
| Odds | some matches from 2016-17 |
| Match report (`ARTICLE`) | some matches only |

### Scores in the typed models

- `Side.score` is None before kick-off (`status == "scheduled"`). While a match is
  `in_progress` it is ESPN's live score. For `postponed`, `cancelled`, `abandoned` and `unknown`
  it is whatever ESPN sends: don't rely on it.
- `Match.half_time`, `full_time` and `after_extra_time` are None until that stage is over, and
  when ESPN's data can't establish them. They come from ESPN's per-period scores when those add
  up to the score, else from the goals when they account for every goal (ESPN has no per-period
  scores for older matches, and some goal lists are incomplete). A finished match's `full_time`
  is its final score when there was no extra time, even without its goals.
- `full_time` is after 90 minutes, `after_extra_time` after 120 and `penalties` the shoot-out
  (None without one). Extra time and a shoot-out are independent: a match can go straight from
  90 minutes to penalties, and `after_extra_time` is None when there was no extra time or ESPN
  can't say whether there was. `finish` says how a match ended (`regular`, `extra_time`,
  `penalties`), and is None until it is `final`.
- `Fixture.attendance` and `venue` are None when ESPN doesn't give them.

### Competitions

`Competition.slug` is ESPN's id: `eng.1` Premier League, `eng.2` Championship, `eng.3` League
One, `eng.fa` FA Cup, `eng.league_cup` League Cup, `club.friendly` friendlies. `name` is what it
was called that season ("English Carling Cup" in 2009/10), `stage` the round ("Second Round",
"Promotion Semifinals"; None in a league's regular season) and `kind` one of `league`, `cup`,
`friendly` or `other`.

### Errors

Whatever ESPN sends (or fails to send), the package raises only an `ESPNFootballError`. Arguments
the caller got wrong raise Python's own errors, before any request: `ValueError` for a value out
of range (`retries` below 0, a scoreboard `limit` outside 1 to 1,000) and `TypeError` for the
wrong type (a `day` that isn't a `datetime.date`).

| Error | When |
|---|---|
| `ESPNFootballNotFoundError` | no such match, club or squad (see below) |
| `ESPNFootballTooManyRequestsError` | rate limited (429) |
| `ESPNFootballConnectionError` | ESPN unreachable, or any other HTTP error (`.response` holds it) |
| `ESPNFootballParseError` | ESPN's data isn't shaped as expected: ESPN has probably changed it, and the message names the field |

The not-found and rate-limit errors are connection errors too, so `except
ESPNFootballConnectionError` catches all three. Network errors, rate limits and server errors are
retried first (`retries`, above); not found is never retried.

**How ESPN says "no such thing"** varies by endpoint, and the client handles each:

| Asked for | ESPN answers | `get_*` method | Typed method |
|---|---|---|---|
| an unknown club (`get_team`, `team`) | 200 with `{}` | returns `{}` | raises `ESPNFootballNotFoundError` |
| an unknown club's schedule | 500 with `{"code": 2404}` | raises `ESPNFootballNotFoundError` | the same |
| an unknown match, or squad | 404 | raises `ESPNFootballNotFoundError` | the same |
| an unknown league (`teams`, scoreboard, standings) | 404 or 400 | raises `ESPNFootballNotFoundError` (404) or `ESPNFootballConnectionError` (400) | the same |

So with a raw `get_team`, check for an empty answer (`if not espn.get_team(team_id): ...`); the
typed methods never return a model built from an empty answer.

**Parsing:** `parse_team`, `parse_teams`, `parse_schedule`, `parse_fixture` and `parse_match`
return a model or raise `ESPNFootballParseError`, for any input. A required field that's missing
or of the wrong type (a club's id, a match's competitors, a shoot-out score that isn't a whole
number) raises it, naming the field. An optional one that's missing, `null` or unreadable is
read as None, and an optional list that's `null` or holds things other than objects (notes,
logos, key events, per-half scores) is read without them. Numbers must be finite: a score or
attendance of infinity (`1e309` in ESPN's JSON decodes to it) is unreadable, so None. Integers
are read exactly, however large.

The client methods that read ESPN's JSON themselves keep the same promise: a scoreboard whose
`events` isn't a list, or plays whose `items` isn't a list or whose `pageCount`, `pageIndex` or
`count` isn't a whole number, raise `ESPNFootballParseError`. `get_plays` reads at most
`PLAYS_MAX_PAGES` (10) pages, 10,000 plays: the most found in 262 recent matches was 1,805. A
wrong page count can't make it ask without end.

`get_plays` checks that the pages agree: each is the page asked for (`pageIndex`), no play comes
twice (by `id`), no page before the last (`pageCount`) is empty, and there are as many plays as
ESPN counts (`count`). A page that leaves out `pageCount` or `count`, or sends null, keeps the
last ones known; a later page may raise them (a live match gains plays) but not lower them. If the
pages don't agree, which can happen while plays are added to a live match, it reads them all once
more; if they still don't, it raises `ESPNFootballParseError` rather than return a partial or
doubled list.

## Develop

```sh
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Tests use synthetic ESPN payloads (`tests/payloads.py`), never recorded ones. When ESPN changes
shape, add the new shape to the payload builders, fix `parse.py`, and release.

### Release

Bump `version` in `pyproject.toml`, add a line to `CHANGELOG.md`, then tag:

```sh
git tag v0.3.1 && git push origin v0.3.1
```

The release workflow checks and builds it, publishes it to
[PyPI](https://pypi.org/project/espn-football/) (trusted publishing from the `pypi` environment:
no token is stored) and creates a GitHub release.

## Licence

MIT. Not affiliated with, endorsed by or connected to ESPN; the data and badges are ESPN's and
the clubs'.

This package is for personal, non-commercial use. It reads ESPN's public but undocumented feed,
and you are responsible for using it in line with ESPN's terms of use. Keep requests modest:
the client identifies itself and backs off when ESPN limits it.
