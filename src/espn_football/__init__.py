"""Python wrapper for ESPN's public football (soccer) data: clubs, squads, fixtures and results,
league tables, scoreboards, news, and each match in full (line-ups, commentary, stats,
play-by-play), for any club or league ESPN covers."""

from espn_football.client import (
    ALL,
    BASE_URL,
    CORE_URL,
    PLAYS_MAX_PAGES,
    SCOREBOARD_LIMIT,
    STANDINGS_URL,
    ESPNFootball,
    __version__,
)
from espn_football.exceptions import (
    ESPNFootballConnectionError,
    ESPNFootballError,
    ESPNFootballNotFoundError,
    ESPNFootballParseError,
    ESPNFootballTooManyRequestsError,
)
from espn_football.models import (
    Card,
    Competition,
    Fixture,
    Goal,
    Match,
    Minute,
    Score,
    Side,
    Team,
    Venue,
)
from espn_football.parse import (
    MATCH_PARTS,
    parse_fixture,
    parse_match,
    parse_schedule,
    parse_team,
    parse_teams,
)
from espn_football.parts import MatchPart
from espn_football.transport import MAX_RETRY_WAIT

__all__ = [
    "ALL",
    "BASE_URL",
    "CORE_URL",
    "MATCH_PARTS",
    "MAX_RETRY_WAIT",
    "PLAYS_MAX_PAGES",
    "SCOREBOARD_LIMIT",
    "STANDINGS_URL",
    "Card",
    "Competition",
    "ESPNFootball",
    "ESPNFootballConnectionError",
    "ESPNFootballError",
    "ESPNFootballNotFoundError",
    "ESPNFootballParseError",
    "ESPNFootballTooManyRequestsError",
    "Fixture",
    "Goal",
    "Match",
    "MatchPart",
    "Minute",
    "Score",
    "Side",
    "Team",
    "Venue",
    "__version__",
    "parse_fixture",
    "parse_match",
    "parse_schedule",
    "parse_team",
    "parse_teams",
]
