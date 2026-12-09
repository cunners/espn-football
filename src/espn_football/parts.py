"""The parts of a match's details: ESPN serves a match as one large object (`get_match_details`),
and each part of it can be asked for on its own (`get_line_ups`, `get_commentary`…) or several at
once (`get_match_parts`)."""

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Any


class MatchPart(StrEnum):
    """A part of a match's details, named here; the value is ESPN's key for it."""

    HEADER = "header"
    """The clubs, the score by period, the competition and round, kick-off and status."""
    KEY_EVENTS = "keyEvents"
    """Goals, cards and substitutions, with their minute."""
    INFO = "gameInfo"
    """The ground and the attendance."""
    LINE_UPS = "rosters"
    """Each side's starting eleven and substitutes, with formation and player stats."""
    COMMENTARY = "commentary"
    """Text commentary, minute by minute."""
    TEAM_STATS = "boxscore"
    """Each side's statistics: possession, shots, corners, fouls…"""
    LEADERS = "leaders"
    """Each side's leading players in the match."""
    ODDS = "odds"
    """Betting odds, where ESPN has them."""
    PICK_CENTER = "pickcenter"
    """ESPN's pick centre: odds providers' lines."""
    STANDINGS = "standings"
    """The league table, as ESPN shows it with the match."""
    LAST_FIVE_GAMES = "lastFiveGames"
    """Each side's five matches before this one."""
    SEASON_SERIES = "seasonseries"
    """The two clubs' other meetings this season."""
    NEWS = "news"
    """News stories linked to the match."""
    ARTICLE = "article"
    """ESPN's match report, where there is one."""
    BROADCASTS = "broadcasts"
    """Where it was shown."""
    VIDEOS = "videos"
    """Highlight videos."""


def pick(details: Mapping[str, Any], parts: Iterable[str]) -> dict[str, Any]:
    """The asked-for parts of a match's details, under ESPN's keys; a part ESPN doesn't have for
    the match (older matches have no commentary, say) is left out."""
    return {str(part): details[part] for part in parts if part in details}
