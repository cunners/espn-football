# espn-football

Python wrapper for ESPN's public football (soccer) data, for any club or league ESPN covers:
clubs and squads, fixtures and results across league and cups, league tables, scoreboards and
news, and each match in full: the score by stage, goals and cards, line-ups, commentary, team
stats, odds and every play.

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
from espn_football import ESPNFootball

with ESPNFootball() as espn:
    # A club's results this season (any competition), oldest first. 369 is Middlesbrough.
    for fixture in espn.schedule("369"):
        print(
            fixture.kickoff,
            fixture.competition.name,
            fixture.competition.stage,
            fixture.home.team.name,
            fixture.home.score,
            "-",
            fixture.away.score,
            fixture.away.team.name,
        )

    # Fixtures still to play, and an earlier season (the year it starts).
    upcoming = espn.schedule("369", fixtures=True)
    old = espn.schedule("369", season=2009)

    # One match in full.
    match = espn.match(old[0].id)
    print(match.half_time, match.full_time, match.after_extra_time, match.penalties)
    for goal in match.goals:
        print(goal.minute, goal.player, goal.kind)  # 45+4' Jordan Ayew penalty
    reds = [card for card in match.cards if card.colour == "red"]

    # A league's clubs, e.g. to find a club's id.
    clubs = espn.teams("eng.2")

    # Anything else, as ESPN sends it: the table, a match's line-ups and commentary…
    table = espn.get_standings("eng.2")
    line_ups = espn.get_line_ups(old[0].id)
    commentary = espn.get_commentary(old[0].id)
```

## Methods

Every `get_*` method returns ESPN's JSON as it is. `league` is an ESPN slug (below); most methods
default to `"all"`, every competition. Ids are ESPN's, as strings.

### Leagues

| Method | Returns |
|---|---|
| `get_teams(league)` | the league's clubs this season |
| `get_standings(league, season=None)` | the league table |
| `get_scoreboard(league="all", day=None, limit=1000)` | the matches on a day, with their scores (see below) |
| `get_news(league="all")` | ESPN's latest stories |

ESPN caps a scoreboard at `limit` matches, 1,000 at most (`SCOREBOARD_LIMIT`, the default). Left
to itself ESPN returns 100, which a busy Saturday across every competition passes (213 matches on
24 August 2024), and above 1,000 it ignores the limit and returns 25, so a larger limit raises
`ValueError`. ESPN gives no total: a scoreboard that comes back full may have been cut short, and
is logged as a warning (logger `espn_football.client`). Ask per league to be sure of every match.

### Clubs

| Method | Returns |
|---|---|
| `get_team(team_id)` | names, badges, colours, current record |
| `get_squad(team_id, league)` | this season's players (needs a real league, not `"all"`) |
| `get_schedule(team_id, season=None, fixtures=False)` | a season's results, or (`fixtures=True`) the matches still to play |

### A match

ESPN serves a match as one object. `get_match_details` returns all of it; the others return one
part each, or None when ESPN has no such part for the match (older matches have no commentary,
say). Each method is one request: to have several parts from one request, use
`get_match_parts(event_id, [MatchPart.LINE_UPS, MatchPart.COMMENTARY])`, which returns them under
ESPN's keys.

| Method | `MatchPart` | Returns |
|---|---|---|
| `get_match_details(event_id)` | (all) | everything below, and a few flags |
| `get_match_parts(event_id, parts)` | (any) | the parts asked for, from one request |
| `get_match_header(event_id)` | `HEADER` | the clubs, the score by period, competition and round, kick-off, status |
| `get_key_events(event_id)` | `KEY_EVENTS` | goals, cards and substitutions, with their minute |
| `get_match_info(event_id)` | `INFO` | the ground and the attendance |
| `get_line_ups(event_id)` | `LINE_UPS` | each side's eleven and substitutes, formation, player stats |
| `get_commentary(event_id)` | `COMMENTARY` | text commentary |
| `get_team_stats(event_id)` | `TEAM_STATS` | possession, shots, corners, fouls… |
| `get_match_leaders(event_id)` | `LEADERS` | each side's leading players |
| `get_odds(event_id)` | `ODDS` | betting odds |
| `get_pick_center(event_id)` | `PICK_CENTER` | odds providers' lines |
| `get_match_standings(event_id)` | `STANDINGS` | the league table shown with the match |
| `get_last_five_games(event_id)` | `LAST_FIVE_GAMES` | each side's five matches before |
| `get_season_series(event_id)` | `SEASON_SERIES` | the clubs' other meetings this season |
| `get_match_news(event_id)` | `NEWS` | stories linked to the match |
| `get_match_article(event_id)` | `ARTICLE` | ESPN's match report |
| `get_broadcasts(event_id)` | `BROADCASTS` | where it was shown |
| `get_videos(event_id)` | `VIDEOS` | highlight videos |
| `get_plays(event_id)` | | every play (each pass, shot, tackle…), from ESPN's core API: `{"count", "items"}` |

### Parsed

| Method | Returns |
|---|---|
| `teams(league)` | `list[Team]` |
| `team(team_id)` | `Team` |
| `schedule(team_id, season=None, fixtures=False)` | `list[Fixture]`, oldest first |
| `match(event_id)` | `Match` |

`match` reads only the parts in `MATCH_PARTS` (the header, key events and info). To store
matches compactly and parse them later, keep `get_match_parts(event_id, MATCH_PARTS)` and pass
it to `parse_match`.

### Competitions

`Competition.slug` is ESPN's id: `eng.1` Premier League, `eng.2` Championship, `eng.3` League
One, `eng.fa` FA Cup, `eng.league_cup` League Cup, `club.friendly` friendlies. `name` is what it
was called that season ("English Carling Cup" in 2009/10), `stage` the round ("Second Round",
"Promotion Semifinals"; None in a league's regular season) and `kind` one of `league`, `cup`,
`friendly` or `other`.

### Scores

`Match.full_time` is after 90 minutes, `after_extra_time` after 120 (None without extra time) and
`penalties` the shoot-out (None without one); `finish` says which (`regular`, `extra_time`,
`penalties`). For older matches ESPN has no score per period: half and full time are then counted
from the goals.

### Errors

Everything raised is an `ESPNFootballError`:

| Error | When |
|---|---|
| `ESPNFootballConnectionError` | ESPN unreachable, or an HTTP error (`.response` holds it) |
| `ESPNFootballNotFoundError` | no such match or team (404) |
| `ESPNFootballTooManyRequestsError` | rate limited (429) |
| `ESPNFootballParseError` | ESPN's data changed shape: update this package |

Network errors, rate limits and server errors are retried (`retries=2` by default).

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
git tag v0.1.2 && git push origin v0.1.2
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
