"""The client: one method per kind of data.

Each `get_*` method returns ESPN's JSON as it is, for any use; the methods without the prefix
(`teams`, `team`, `schedule`, `match`) return it parsed into the typed models
(`espn_football.models`). ESPN's feed needs no key or account."""

import logging
import time
from collections.abc import Callable, Iterable
from datetime import date
from importlib.metadata import PackageNotFoundError, version
from types import TracebackType
from typing import Any, Self

import httpx

from espn_football.exceptions import ESPNFootballNotFoundError, ESPNFootballParseError
from espn_football.models import Fixture, Match, Team
from espn_football.parse import (
    MATCH_PARTS,
    parse_match,
    parse_schedule,
    parse_team,
    parse_teams,
    whole_number,
)
from espn_football.parts import MatchPart, pick
from espn_football.transport import Transport

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer"
"""ESPN's site API: clubs, schedules, scoreboards, news and each match's details."""
STANDINGS_URL = "https://site.api.espn.com/apis/v2/sports/soccer"
"""League tables live one level up from the rest of the site API."""
CORE_URL = "https://sports.core.api.espn.com/v2/sports/soccer/leagues"
"""ESPN's core API: a match's play-by-play."""

ALL = "all"
"""ESPN's league for "every competition": a club's schedule across league and cups, or a match
whichever competition it's in."""

PLAYS_PAGE = 1000
"""Plays asked for a page at a time; ESPN allows up to 1,000."""
PLAYS_MAX_PAGES = 10
"""The most pages of plays read for one match: 10,000 plays. The most found in 262 recent
matches was 1,805, so this is several times any real match, and a wrong page count from ESPN
can't make the client ask without end."""

SCOREBOARD_LIMIT = 1000
"""The most matches ESPN returns from one scoreboard request, and the default asked for. Without a
limit ESPN returns at most 100, which a busy day across every competition ("all") exceeds; above
1,000 it ignores the limit and returns 25."""

log = logging.getLogger(__name__)

try:
    __version__ = version("espn-football")
except PackageNotFoundError:  # running from a checkout
    __version__ = "0"


class ESPNFootball:
    """ESPN's public football data.

    >>> with ESPNFootball() as espn:
    ...     for fixture in espn.schedule("369"):  # Middlesbrough
    ...         print(fixture.kickoff, fixture.home.team.name, fixture.away.team.name)

    Leagues are ESPN's slugs: "eng.1" (Premier League), "eng.2" (Championship), "eng.fa"
    (FA Cup), "eng.league_cup" (League Cup)… or "all" for every competition. Clubs and matches
    are ESPN's ids, as strings.
    """

    def __init__(
        self,
        timeout: float = 30.0,
        retries: int = 2,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """`retries` is how many more times a request is tried after a network error, a rate
        limit or a server error (waiting 1 s, then 2 s… up to a minute). `timeout` is for the
        client's own `httpx.Client`. Pass `http` to share a client or to test with
        `httpx.MockTransport`: give it `base_url=BASE_URL`, and close it yourself (`close()` only
        closes the client's own)."""
        if retries < 0:
            raise ValueError(f"retries must be 0 or more, not {retries}")
        self._own_http = http is None
        self._http = http or httpx.Client(
            base_url=BASE_URL,
            timeout=timeout,
            headers={"User-Agent": f"espn-football/{__version__}"},
            follow_redirects=True,
        )
        self._transport = Transport(self._http, retries, sleep)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        if self._own_http:
            self._http.close()

    # Leagues

    def get_teams(self, league: str) -> dict[str, Any]:
        """The clubs in a league this season. `league` can't be "all"."""
        return self._get(f"/{league}/teams")

    def get_standings(self, league: str, season: int | None = None) -> dict[str, Any]:
        """A league's table. `season` is the year it starts (2026 for 2026-27); None for the
        current one. `league` can't be "all"."""
        return self._get(f"{STANDINGS_URL}/{league}/standings", _season(season))

    def get_scoreboard(
        self, league: str = ALL, day: date | None = None, limit: int = SCOREBOARD_LIMIT
    ) -> dict[str, Any]:
        """The matches on a day (None: today, as ESPN reckons it), with their scores, up to
        `limit` (1 to `SCOREBOARD_LIMIT`). ESPN gives no total, so a scoreboard holding exactly
        `limit` matches may have been cut short: that's logged as a warning."""
        if not 1 <= limit <= SCOREBOARD_LIMIT:
            raise ValueError(f"limit must be 1 to {SCOREBOARD_LIMIT}, not {limit}")
        if day is not None and not isinstance(day, date):
            raise TypeError(f"day must be a datetime.date, not {type(day).__name__}")
        params = {"limit": str(limit)}
        if day:
            params["dates"] = day.strftime("%Y%m%d")
        payload = self._get(f"/{league}/scoreboard", params)
        events = payload.get("events")
        if events is not None and not isinstance(events, list):
            raise ESPNFootballParseError(f"scoreboard: 'events' isn't a list: {events!r:.60}")
        if len(events or ()) >= limit:
            log.warning(
                "The %s scoreboard for %s holds %d matches, the limit: there may be more",
                league,
                day or "today",
                limit,
            )
        return payload

    def get_news(self, league: str = ALL) -> dict[str, Any]:
        """ESPN's latest news stories for a league."""
        return self._get(f"/{league}/news")

    # Clubs

    def get_team(self, team_id: str, league: str = ALL) -> dict[str, Any]:
        """One club: its names, badges, colours and current record. ESPN answers an unknown
        club with HTTP 200 and an empty object, returned here as `{}`."""
        return self._get(f"/{league}/teams/{team_id}")

    def get_squad(self, team_id: str, league: str) -> dict[str, Any]:
        """A club's players this season, in a league it plays in (ESPN has no squad for "all")."""
        return self._get(f"/{league}/teams/{team_id}/roster")

    def get_schedule(
        self, team_id: str, season: int | None = None, fixtures: bool = False, league: str = ALL
    ) -> dict[str, Any]:
        """A club's matches in a season: those played (`fixtures=False`) or those still to
        play (`fixtures=True`: always this season, as ESPN ignores `season` then). `season` is
        the year it starts (2026 for 2026-27); None for the current one."""
        params = _season(season)
        if fixtures:
            params["fixture"] = "true"
        return self._get(f"/{league}/teams/{team_id}/schedule", params)

    # A match. ESPN serves a match as one object: `get_match_details` returns all of it, and
    # the methods after it one part each (`MatchPart`). Each is one request; to have several
    # parts from one request, use `get_match_parts`. A part ESPN doesn't have is None.

    def get_match_details(self, event_id: str, league: str = ALL) -> dict[str, Any]:
        """Everything ESPN has on a match: every part below, and a few flags."""
        return self._get(f"/{league}/summary", {"event": str(event_id)})

    def get_match_parts(
        self, event_id: str, parts: Iterable[MatchPart | str], league: str = ALL
    ) -> dict[str, Any]:
        """Some parts of a match's details, from one request, under ESPN's keys."""
        return pick(self.get_match_details(event_id, league), parts)

    def get_match_header(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.HEADER, league)

    def get_key_events(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.KEY_EVENTS, league)

    def get_match_info(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.INFO, league)

    def get_line_ups(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.LINE_UPS, league)

    def get_commentary(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.COMMENTARY, league)

    def get_team_stats(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.TEAM_STATS, league)

    def get_match_leaders(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.LEADERS, league)

    def get_odds(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.ODDS, league)

    def get_pick_center(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.PICK_CENTER, league)

    def get_match_standings(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.STANDINGS, league)

    def get_last_five_games(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.LAST_FIVE_GAMES, league)

    def get_season_series(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.SEASON_SERIES, league)

    def get_match_news(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.NEWS, league)

    def get_match_article(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.ARTICLE, league)

    def get_broadcasts(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.BROADCASTS, league)

    def get_videos(self, event_id: str, league: str = ALL) -> Any:
        return self._part(event_id, MatchPart.VIDEOS, league)

    def get_plays(self, event_id: str, league: str = ALL) -> dict[str, Any]:
        """A match's play-by-play as ESPN supplies it, from its core API, all pages: plays such
        as passes, shots, tackles and fouls with their minute and players, where ESPN has them.
        `{"count": n, "items": [...]}`."""
        url = f"{CORE_URL}/{league}/events/{event_id}/competitions/{event_id}/plays"
        items: list[Any] = []
        page, pages = 1, 1
        while page <= pages:
            payload = self._get(url, {"limit": str(PLAYS_PAGE), "page": str(page)})
            found = payload.get("items")
            if found is not None and not isinstance(found, list):
                raise ESPNFootballParseError(f"plays: 'items' isn't a list: {found!r:.60}")
            if not found:
                break  # an empty page: nothing after it
            items.extend(found)
            pages = whole_number(payload.get("pageCount"), "plays pageCount") or 1
            if pages > PLAYS_MAX_PAGES:
                raise ESPNFootballParseError(
                    f"plays: pageCount {pages!r:.20} is more than {PLAYS_MAX_PAGES} pages"
                )
            page += 1
        return {"count": len(items), "items": items}

    # Parsed into the typed models

    def teams(self, league: str) -> list[Team]:
        return parse_teams(self.get_teams(league))

    def team(self, team_id: str, league: str = ALL) -> Team:
        """A club. ESPN answers an unknown club with an empty object, not a 404: that raises
        `ESPNFootballNotFoundError` here (`get_team` returns the `{}` as it is)."""
        payload = self.get_team(team_id, league)
        if not payload:
            raise ESPNFootballNotFoundError(f"ESPN has no team {team_id} (it answered {{}})")
        if not isinstance(payload.get("team"), dict):
            raise ESPNFootballParseError("team: no 'team'")
        return parse_team(payload["team"])

    def schedule(
        self, team_id: str, season: int | None = None, fixtures: bool = False, league: str = ALL
    ) -> list[Fixture]:
        """A club's matches in a season, oldest first."""
        found = parse_schedule(self.get_schedule(team_id, season, fixtures, league))
        return sorted(found, key=lambda fixture: fixture.kickoff)

    def match(self, event_id: str, league: str = ALL) -> Match:
        """One match: the score by stage, goals, cards, ground and attendance."""
        return parse_match(self.get_match_parts(event_id, MATCH_PARTS, league))

    # Helpers

    def _get(self, url: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        return self._transport.get(url, params)

    def _part(self, event_id: str, part: MatchPart, league: str) -> Any:
        return self.get_match_details(event_id, league).get(part)


def _season(season: int | None) -> dict[str, str]:
    return {} if season is None else {"season": str(season)}
