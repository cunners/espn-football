"""Typed football data, as read from ESPN. All frozen dataclasses; times are timezone-aware UTC."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

CompetitionKind = Literal["league", "cup", "friendly", "other"]
Status = Literal[
    "scheduled", "in_progress", "final", "postponed", "cancelled", "abandoned", "unknown"
]
Finish = Literal["regular", "extra_time", "penalties"]
"""How a finished match ended: after 90 minutes, after extra time, or on penalties."""
GoalKind = Literal["goal", "penalty", "own_goal"]
CardColour = Literal["yellow", "red"]
SideName = Literal["home", "away"]


@dataclass(frozen=True)
class Team:
    id: str
    """ESPN's id for the club, e.g. "369" (Middlesbrough)."""
    name: str
    """e.g. "Middlesbrough"."""
    short_name: str | None = None
    """ESPN's shorter name, e.g. "Man Utd"."""
    abbreviation: str | None = None
    """e.g. "MID"."""
    logo: str | None = None
    """The badge's URL (a 500×500 PNG), for light backgrounds."""
    logo_dark: str | None = None
    """The badge's URL for dark backgrounds, when ESPN has one."""


@dataclass(frozen=True)
class Competition:
    slug: str
    """ESPN's id for it: "eng.2" (the Championship), "eng.fa" (FA Cup), "eng.league_cup",
    "club.friendly"…"""
    name: str
    """Its name that season, e.g. "English Carling Cup" in 2009/10, "English Carabao Cup" now."""
    season: str
    """The season as ESPN writes it: "2009/10", "2026-27", or a year for friendlies."""
    stage: str | None
    """The round or stage: "Second Round", "Promotion Semifinals"…; None in a league's regular
    season."""
    kind: CompetitionKind


@dataclass(frozen=True)
class Venue:
    name: str
    city: str | None = None


@dataclass(frozen=True)
class Score:
    home: int
    away: int


@dataclass(frozen=True)
class Side:
    """One team in a match."""

    team: Team
    score: int | None
    """Goals, including extra time; None before kick-off."""
    penalties: int | None = None
    """Penalties scored in a shoot-out; None without one."""


@dataclass(frozen=True)
class Minute:
    """When something happened, as football writes it: 45'+4' is minute 45, 4 added."""

    minute: int
    added: int | None
    period: int
    """1 and 2 are the halves, 3 and 4 extra time."""

    def __str__(self) -> str:
        return f"{self.minute}'" if self.added is None else f"{self.minute}+{self.added}'"


@dataclass(frozen=True)
class Goal:
    team_id: str
    """The team the goal counts for (for an own goal, the other team to the player's)."""
    player: str | None
    minute: Minute
    kind: GoalKind
    player_short: str | None = None
    """ESPN's short name for the player, e.g. "J. Ayew"."""


@dataclass(frozen=True)
class Card:
    team_id: str
    player: str | None
    minute: Minute
    colour: CardColour
    player_short: str | None = None
    """ESPN's short name for the player, e.g. "A. Jones"."""


@dataclass(frozen=True, kw_only=True)
class Fixture:
    """A match as a team's schedule lists it: who, when, where and the score."""

    id: str
    kickoff: datetime
    competition: Competition
    home: Side
    away: Side
    status: Status
    finish: Finish | None
    """How it ended, once final."""
    venue: Venue | None = None
    attendance: int | None = None
    notes: tuple[str, ...] = ()
    """ESPN's notes, e.g. "2nd Leg - Middlesbrough advance 5-1 on aggregate"."""

    def side_of(self, team_id: str) -> SideName | None:
        """Whether the team is at home or away in this match; None if it isn't playing."""
        if self.home.team.id == team_id:
            return "home"
        if self.away.team.id == team_id:
            return "away"
        return None


@dataclass(frozen=True, kw_only=True)
class Match(Fixture):
    """A match in full: its goals, cards and the score at each stage."""

    goals: tuple[Goal, ...] = field(default=())
    """In the order scored. Shoot-out penalties aren't goals."""
    cards: tuple[Card, ...] = field(default=())
    """In the order shown."""
    half_time: Score | None = None
    """None until half time, or when ESPN's data can't establish it."""
    full_time: Score | None = None
    """After 90 minutes (and added time); None until then, or when ESPN's data can't say."""
    after_extra_time: Score | None = None
    """After 120 minutes; None when there was no extra time (some matches go straight to
    penalties) or ESPN's data can't say whether there was, and until it's over."""
    penalties: Score | None = None
    """The shoot-out; None when there wasn't one."""
