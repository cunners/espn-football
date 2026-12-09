"""Turning ESPN's JSON into the typed models. ESPN's feed is unofficial and changes without notice:
everything that reads its shape is here, so a change is fixed in one place.

The guarantee: the public `parse_*` functions return a model or raise `ESPNFootballParseError`,
whatever they're given. Anything required that's missing or of the wrong type raises it, naming
the field; anything optional that's missing or unreadable is read as None (or left out of a
list). An unforeseen shape is caught at the boundary (`_boundary`) and raised the same way."""

import functools
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, cast

from espn_football.exceptions import ESPNFootballParseError
from espn_football.models import (
    Card,
    CardColour,
    Competition,
    CompetitionKind,
    Finish,
    Fixture,
    Goal,
    GoalKind,
    Match,
    Minute,
    Score,
    Side,
    Status,
    Team,
    Venue,
)
from espn_football.parts import MatchPart

Json = Mapping[str, Any]

LOGO_URL = "https://a.espncdn.com/i/teamlogos/soccer/500/{id}.png"
"""Where ESPN keeps a club's badge, used when a payload names the club without one."""

MATCH_PARTS = (MatchPart.HEADER, MatchPart.KEY_EVENTS, MatchPart.INFO)
"""The parts of a match's details that `parse_match` reads: ask for these
(`get_match_parts(event, MATCH_PARTS)`) to keep only what a `Match` is made from."""

_SEASON = re.compile(r"^(\d{4}(?:[/-]\d{2,4})?)\s+(.+)$")
_MINUTE = re.compile(r"^(\d+)'?\s*(?:\+\s*(\d+)'?)?$")
_EXTRA_TIME_NOTE = re.compile(r"extra time|a\.?e\.?t\.?", re.IGNORECASE)
_PENALTIES_NOTE = re.compile(r"on penalties|penalty shoot", re.IGNORECASE)
_RED_CARD = re.compile(r"\bred[- ]card\b")
_YELLOW_CARD = re.compile(r"\byellow[- ]card\b")
_LEAGUE_SLUG = re.compile(r"^[a-z]{3}\.\d$")
_CUP_SLUGS = frozenset(
    {
        "eng.fa",
        "eng.league_cup",
        "eng.trophy",
        "eng.charity",
        "uefa.champions",
        "uefa.europa",
        "uefa.europa.conf",
    }
)


def _boundary[**P, R](what: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Keeps a public parser's promise: any error reading an unforeseen shape becomes an
    `ESPNFootballParseError` naming what was being read."""

    def wrap(parse: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(parse)
        def guarded(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return parse(*args, **kwargs)
            except ESPNFootballParseError:
                raise
            except (
                ArithmeticError,
                AttributeError,
                IndexError,
                KeyError,
                TypeError,
                ValueError,
            ) as error:
                raise ESPNFootballParseError(f"{what}: unexpected shape ({error})") from error

        return guarded

    return wrap


@_boundary("team")
def parse_team(data: Json) -> Team:
    """A club, from any of ESPN's team objects."""
    team_id = str(_need(data, "id", "team"))
    logos = {_rel(logo): str(logo["href"]) for logo in _items(data, "logos") if logo.get("href")}
    return Team(
        id=team_id,
        name=str(data.get("displayName") or data.get("name") or _need(data, "location", "team")),
        short_name=data.get("shortDisplayName"),
        abbreviation=data.get("abbreviation"),
        logo=logos.get("default") or data.get("logo") or LOGO_URL.format(id=team_id),
        logo_dark=logos.get("dark"),
    )


@_boundary("teams")
def parse_teams(payload: Json) -> list[Team]:
    """The clubs of a league, from `/{league}/teams`."""
    sport = _first(_need(payload, "sports", "teams"), "teams sports")
    league = _first(_need(sport, "leagues", "teams sport"), "teams leagues")
    entries = _list(league, "teams", "teams league")
    return [parse_team(_need(entry, "team", "teams entry")) for entry in entries]


@_boundary("schedule")
def parse_schedule(payload: Json) -> list[Fixture]:
    """A team's matches, from `/all/teams/{id}/schedule`, in ESPN's order."""
    return [parse_fixture(event) for event in _list(payload, "events", "schedule")]


@_boundary("fixture")
def parse_fixture(event: Json) -> Fixture:
    """One match as a schedule lists it."""
    competition = _first(_need(event, "competitions", "event"), "event competitions")
    season = _need(event, "season", "event")
    status, finish = _status(competition, _notes(competition))
    home, away = _sides(competition, status)
    return Fixture(
        id=str(_need(event, "id", "event")),
        kickoff=_time(_need(event, "date", "event")),
        competition=_competition(
            slug=str(_need(_need(event, "league", "event"), "slug", "event league")),
            season_name=str(_need(season, "displayName", "event season")),
            stage=_text(_map(event.get("seasonType")).get("name")),
        ),
        home=home,
        away=away,
        status=status,
        finish=finish if status == "final" else None,
        venue=_venue(competition.get("venue")),
        attendance=_attendance(competition.get("attendance")),
        notes=_notes(competition),
    )


@_boundary("match")
def parse_match(details: Json) -> Match:
    """One match, from its details (`get_match_details`) or just the parts in `MATCH_PARTS`."""
    header = _need(details, "header", "match details")
    competition = _first(_need(header, "competitions", "match header"), "header competitions")
    notes = _notes(competition)
    events = _key_events(details, competition)
    short = _short_names(competition)
    goals = tuple(_goal(e, short) for e in events if _scoring(e))
    cards = tuple(card for e in events if (card := _card(e, short)) is not None)
    status, finish = _status(competition, notes, goals)
    home, away = _sides(competition, status)
    season_name, stage = _season_and_stage(
        str(_need(_need(header, "season", "header"), "name", "header season"))
    )
    game_info = _map(details.get("gameInfo"))
    half_time, full_time, after_extra_time = _stage_scores(
        competition, status, home, away, goals, notes, events
    )
    return Match(
        id=str(_need(competition, "id", "header competition")),
        kickoff=_time(_need(competition, "date", "header competition")),
        competition=_competition(
            slug=str(_need(_need(header, "league", "header"), "slug", "header league")),
            season_name=season_name,
            stage=stage,
        ),
        home=home,
        away=away,
        status=status,
        finish=finish if status == "final" else None,
        venue=_venue(game_info.get("venue") or competition.get("venue")),
        attendance=_attendance(game_info.get("attendance") or competition.get("attendance")),
        notes=notes,
        goals=goals,
        cards=cards,
        half_time=half_time,
        full_time=full_time,
        after_extra_time=after_extra_time,
        penalties=(
            Score(home.penalties, away.penalties)
            if home.penalties is not None and away.penalties is not None
            else None
        ),
    )


# Competitions


def _competition(slug: str, season_name: str, stage: str | None) -> Competition:
    found = _SEASON.match(season_name.strip())
    season, name = (found.group(1), found.group(2).strip()) if found else ("", season_name.strip())
    return Competition(
        slug=slug, name=name, season=season, stage=_stage(stage, name), kind=_kind(slug)
    )


def _season_and_stage(text: str) -> tuple[str, str | None]:
    """ESPN names both in one: "2009/10 English Carling Cup, Round 2"."""
    season_name, comma, stage = text.rpartition(", ")
    return (season_name, stage) if comma else (text, None)


def _stage(raw: str | None, name: str) -> str | None:
    """The round, without ESPN's labels for a league's ordinary matches ("Regular Season",
    "2009/2010 English League Championship") or a prefix ("Football League Cup - Second Round")."""
    if not raw or raw.strip().lower() == "regular season" or name.lower() in raw.lower():
        return None
    return raw.rpartition(" - ")[2].strip() or None


def _kind(slug: str) -> CompetitionKind:
    if "friendly" in slug:
        return "friendly"
    if slug in _CUP_SLUGS or "cup" in slug:
        return "cup"
    if _LEAGUE_SLUG.match(slug):
        return "league"
    return "other"


# Status and score


def _status(
    competition: Json, notes: Sequence[str], goals: Sequence[Goal] = ()
) -> tuple[Status, Finish]:
    kind = _need(_need(competition, "status", "competition"), "type", "status")
    if not isinstance(kind, Mapping):
        raise ESPNFootballParseError(f"status: 'type' isn't an object: {kind!r}")
    name, state = str(kind.get("name", "")), str(kind.get("state", ""))
    status: Status
    if "POSTPONED" in name:
        status = "postponed"
    elif "CANCEL" in name:
        status = "cancelled"
    elif "ABANDON" in name:
        status = "abandoned"
    else:
        status = cast(
            Status, {"pre": "scheduled", "in": "in_progress", "post": "final"}.get(state, "unknown")
        )
    competitors = _items(competition, "competitors")
    shootout = any(c.get("shootoutScore") is not None for c in competitors)
    periods = max(  # up to the last period with a score: a null slot isn't one that was played
        (
            max((i + 1 for i, n in enumerate(_slots(c)) if n is not None), default=0)
            for c in competitors
        ),
        default=0,
    )
    finish: Finish
    if name.endswith("_PEN") or shootout or any(_PENALTIES_NOTE.search(n) for n in notes):
        finish = "penalties"
    elif (
        name.endswith("_AET")
        or periods >= 4
        or any(_EXTRA_TIME_NOTE.search(n) for n in notes)
        or any(g.minute.period > 2 for g in goals)
    ):
        finish = "extra_time"
    else:
        finish = "regular"
    return status, finish


def _sides(competition: Json, status: Status) -> tuple[Side, Side]:
    by_side: dict[str, Side] = {}
    for competitor in _list(competition, "competitors", "competition"):
        side = str(_need(competitor, "homeAway", "competitor"))
        by_side[side] = Side(
            team=parse_team(_need(competitor, "team", "competitor")),
            score=None if status == "scheduled" else _int(competitor.get("score")),
            penalties=whole_number(competitor.get("shootoutScore"), f"{side} shootoutScore"),
        )
    if set(by_side) != {"home", "away"}:
        raise ESPNFootballParseError(f"competition: sides {sorted(by_side)}, not home and away")
    return by_side["home"], by_side["away"]


def _stage_scores(
    competition: Json,
    status: Status,
    home: Side,
    away: Side,
    goals: Sequence[Goal],
    notes: Sequence[str],
    events: Sequence[Json] = (),
) -> tuple[Score | None, Score | None, Score | None]:
    """Half time, full time and after extra time, each None until that stage is over or when
    the data can't establish it. A stage's score comes from ESPN's per-period scores when they
    add up to the score, else from the goals when they account for every goal scored (ESPN has
    no per-period scores for older matches, and its goal list for some is incomplete). A finished
    match's reported score is its score after the last stage played."""
    if home.score is None or away.score is None:
        return None, None, None
    score = Score(home.score, away.score)
    shootout = home.penalties is not None or away.penalties is not None
    lines = _period_scores(competition, home, away, score)
    counted = _count(goals, home.team.id, away.team.id, last_period=None) == score

    def upto(periods: int) -> Score | None:
        if lines is not None and len(lines[0]) >= periods:
            homes, aways = lines[0][:periods], lines[1][:periods]
            if None not in homes and None not in aways:
                return Score(sum(cast(list[int], homes)), sum(cast(list[int], aways)))
        if counted:
            return _count(goals, home.team.id, away.team.id, last_period=periods)
        return None

    extra_time = _extra_time(competition, notes, goals, events, lines, shootout)
    done = _periods_over(competition, status, shootout)
    if status == "final" and extra_time is False:
        return (upto(1), score, None)
    half_time = upto(1) if done >= 1 else None
    full_time = upto(2) if done >= 2 else None
    after_extra_time = (
        (score if status == "final" else upto(4)) if extra_time and done >= 4 else None
    )
    return half_time, full_time, after_extra_time


def _period_scores(
    competition: Json, home: Side, away: Side, score: Score
) -> tuple[list[int | None], list[int | None]] | None:
    """Each side's goals per period (two halves, then two of extra time), without a shoot-out
    ESPN may list as a last period. A slot that's null or unreadable stays in its place as None,
    so the slots after it keep their periods. None when ESPN doesn't give them, or they don't
    add up to the score (when some are unknown: those known come to more than the score)."""
    found = {c.get("homeAway"): _slots(c) for c in _items(competition, "competitors")}
    home_lines, away_lines = found.get("home", []), found.get("away", [])
    if len(home_lines) != len(away_lines) or len(home_lines) < 1:
        return None
    if (
        len(home_lines) % 2
        and len(home_lines) > 2
        and (home_lines[-1], away_lines[-1]) == (home.penalties, away.penalties)
    ):
        home_lines, away_lines = home_lines[:-1], away_lines[:-1]
    if all(n is None for n in (*home_lines, *away_lines)):
        return None
    known = Score(sum(n or 0 for n in home_lines), sum(n or 0 for n in away_lines))
    complete = None not in home_lines and None not in away_lines
    if known != score if complete else known.home > score.home or known.away > score.away:
        return None
    return home_lines, away_lines


def _slots(competitor: Json) -> list[int | None]:
    """A side's per-period scores, in place: a slot that isn't an object or has no readable
    score is None, not left out (`_items` would shift the slots after it a period earlier)."""
    found = competitor.get("linescores")
    if not isinstance(found, list):
        return []
    return [
        _int(_first_present(line, "displayValue", "value")) if isinstance(line, Mapping) else None
        for line in found
    ]


def _first_present(data: Json, *keys: str) -> Any:
    return next((data[key] for key in keys if data.get(key) is not None), None)


def _extra_time(
    competition: Json,
    notes: Sequence[str],
    goals: Sequence[Goal],
    events: Sequence[Json],
    lines: tuple[list[int | None], list[int | None]] | None,
    shootout: bool,
) -> bool | None:
    """Whether extra time was played, apart from any shoot-out: some competitions (the Copa
    América before its final) go straight from 90 minutes to penalties. None when unknown.

    Only something that happened in periods 3 or 4 shows it was played: for a match decided on
    penalties ESPN sends a score for both periods of extra time whether or not they were played
    (zeros for Argentina–Ecuador, Copa América 2024, which had none), and the same status and
    notes. A scoreless extra time (Chelsea–Liverpool, FA Cup final 2022) shows in its key
    events: its start, half time, substitutions and end."""
    name = str(_map(_map(competition.get("status")).get("type")).get("name", ""))
    if (
        name.endswith("_AET")
        or any(_EXTRA_TIME_NOTE.search(n) for n in notes)
        or any(g.minute.period in (3, 4) for g in goals)
        or any(_event_period(e) in (3, 4) for e in events)
        or (lines is not None and any(lines[0][2:4] + lines[1][2:4]))
    ):
        return True
    if (
        not shootout
        and not name.endswith("_PEN")
        and not any(_PENALTIES_NOTE.search(n) for n in notes)
    ):
        return False
    if lines is not None and len(lines[0]) == 2:
        return False
    return None


def _event_period(event: Json) -> int | None:
    """The period a key event happened in (5 is the shoot-out); None when it can't be told."""
    number = _map(event.get("period")).get("number")
    if isinstance(number, int) and not isinstance(number, bool):
        return number
    try:
        return _minute(event).period
    except ESPNFootballParseError:
        return None


def _periods_over(competition: Json, status: Status, shootout: bool) -> int:
    """How many periods (two halves, then two of extra time) are over: all of them once the
    match is final, else as far as ESPN's live status says."""
    if status == "final":
        return 4
    state = _map(competition.get("status"))
    name = str(_map(state.get("type")).get("name", "")).upper()
    if "SHOOTOUT" in name or (status == "in_progress" and shootout):
        return 4
    if "HALFTIME" in name or "HALF_TIME" in name:
        return 3 if "_ET" in name or "EXTRA" in name else 1
    if "END_OF_REGULATION" in name or "END_REGULATION" in name:
        return 2
    if "END_OF_EXTRA" in name:
        return 4
    period = _int(state.get("period"))
    return 0 if period is None else max(0, min(period - 1, 4))


def _count(goals: Sequence[Goal], home_id: str, away_id: str, last_period: int | None) -> Score:
    upto = [g for g in goals if last_period is None or g.minute.period <= last_period]
    return Score(sum(g.team_id == home_id for g in upto), sum(g.team_id == away_id for g in upto))


# Goals and cards


def _key_events(details: Json, competition: Json) -> list[Json]:
    """ESPN's key events (goals, cards…), or for older matches the competition's details."""
    events = _items(details, "keyEvents") or _items(competition, "details")
    return [e for e in events if not e.get("shootout")]


def _scoring(event: Json) -> bool:
    return bool(event.get("scoringPlay"))


def _goal(event: Json, short: Mapping[str, str]) -> Goal:
    slug = _slug(event)
    kind: GoalKind
    if "own" in slug or event.get("ownGoal"):
        kind = "own_goal"
    elif "penalty" in slug or event.get("penaltyKick"):
        kind = "penalty"
    else:
        kind = "goal"
    return Goal(
        team_id=str(_need(_need(event, "team", "goal"), "id", "goal team")),
        player=_player(event),
        minute=_minute(event),
        kind=kind,
        player_short=short.get(_athlete_id(event) or ""),
    )


def _card(event: Json, short: Mapping[str, str]) -> Card | None:
    slug = _slug(event)
    colour: CardColour
    if _RED_CARD.search(slug) or event.get("redCard"):
        colour = "red"
    elif _YELLOW_CARD.search(slug) or event.get("yellowCard"):
        colour = "yellow"
    else:
        return None
    return Card(
        team_id=str(_need(_need(event, "team", "card"), "id", "card team")),
        player=_player(event),
        minute=_minute(event),
        colour=colour,
        player_short=short.get(_athlete_id(event) or ""),
    )


def _slug(event: Json) -> str:
    kind = _map(event.get("type"))
    return f"{kind.get('type') or ''} {kind.get('text') or ''}".lower()


def _player(event: Json) -> str | None:
    for participant in _items(event, "participants"):
        athlete = _map(participant.get("athlete"))
        if athlete.get("displayName"):
            return str(athlete["displayName"])
    return None


def _athlete_id(event: Json) -> str | None:
    for participant in _items(event, "participants"):
        athlete_id = _map(participant.get("athlete")).get("id")
        if athlete_id is not None:
            return str(athlete_id)
    return None


def _short_names(competition: Json) -> dict[str, str]:
    """Players' short names ("J. Ayew") by id: only the competition's details carry them."""
    found: dict[str, str] = {}
    for detail in _items(competition, "details"):
        for participant in _items(detail, "participants"):
            athlete = _map(participant.get("athlete"))
            if athlete.get("id") is not None and athlete.get("shortName"):
                found[str(athlete["id"])] = str(athlete["shortName"])
    return found


def _minute(event: Json) -> Minute:
    clock = _map(event.get("clock"))
    found = _MINUTE.match(str(clock.get("displayValue", "")).strip())
    if found:
        minute, added = int(found.group(1)), int(found.group(2)) if found.group(2) else None
    elif isinstance(clock.get("value"), int | float) and math.isfinite(clock["value"]):
        minute, added = int(clock["value"] // 60) + 1, None
    else:
        raise ESPNFootballParseError(f"event: no readable clock in {clock!r}")
    period = _map(event.get("period")).get("number")
    if not isinstance(period, int):
        period = 1 if minute <= 45 else 2 if minute <= 90 else 3 if minute <= 105 else 4
    return Minute(minute=minute, added=added, period=period)


# Small readers


def _need(data: Any, key: str, where: str) -> Any:
    if not isinstance(data, Mapping) or data.get(key) is None:
        raise ESPNFootballParseError(f"{where}: no {key!r}")
    return data[key]


def _list(data: Any, key: str, where: str) -> list[Any]:
    """A required list."""
    found = _need(data, key, where)
    if not isinstance(found, list):
        raise ESPNFootballParseError(f"{where}: {key!r} isn't a list")
    return found


def _items(data: Json, key: str) -> list[Json]:
    """An optional list of objects: missing or not a list is empty, and anything in it that
    isn't an object is left out."""
    found = data.get(key)
    return [item for item in found if isinstance(item, Mapping)] if isinstance(found, list) else []


def _map(value: Any) -> Json:
    """An optional object: anything else reads as empty."""
    return cast(Json, value) if isinstance(value, Mapping) else {}


def _text(value: Any) -> str | None:
    return str(value) if isinstance(value, str | int | float) and value != "" else None


def whole_number(value: Any, where: str) -> int | None:
    """A count ESPN may leave out (None), but that must be readable when it's there: a whole
    number, 0 or more, finite ("4", 4.0 and 4 are all 4)."""
    if value is None:
        return None
    number = _whole(value)
    if number is None or number < 0:
        raise ESPNFootballParseError(f"{where}: unreadable {value!r:.60}")
    return number


def _whole(value: Any) -> int | None:
    """A whole number from an int, a float or text, read exactly: integers (however large) stay
    integers, never passing through a float, which can't hold a large one. None if it isn't one
    (a fraction, infinity, NaN, a bool, anything else)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            pass  # not plain digits ("4.0", "1e3"), or more digits than Python reads
    if not isinstance(value, float | str):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return int(number) if math.isfinite(number) and number.is_integer() else None


def _first(items: Any, where: str) -> Json:
    if not isinstance(items, list) or not items or not isinstance(items[0], Mapping):
        raise ESPNFootballParseError(f"{where}: empty")
    return cast(Json, items[0])


def _rel(logo: Json) -> str:
    found = logo.get("rel")
    rels: Iterable[Any] = found if isinstance(found, list) else ()
    return "dark" if "dark" in rels else "default" if "default" in rels else "other"


def _time(text: str) -> datetime:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError as error:
        raise ESPNFootballParseError(f"unreadable date {text!r}") from error
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _int(value: Any) -> int | None:
    """A number ESPN may send as an int, a float or text (a score: 2, 2.0, "2", or an object
    holding one), read leniently: a fraction is cut to its whole part, and anything unreadable
    or infinite is None. Integers and plain digits are read exactly, never through a float."""
    if isinstance(value, Mapping):
        value = value.get("value", value.get("displayValue"))
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            pass  # not plain digits ("2.0", "1e3"), or more digits than Python reads
    try:
        number = None if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number is not None and math.isfinite(number) else None


def _attendance(value: Any) -> int | None:
    number = _int(value)
    return number if number else None  # ESPN writes 0 when it has no figure


def _venue(data: Any) -> Venue | None:
    if not isinstance(data, Mapping) or not data.get("fullName"):
        return None
    return Venue(name=str(data["fullName"]), city=_text(_map(data.get("address")).get("city")))


def _notes(competition: Json) -> tuple[str, ...]:
    found = []
    for note in _items(competition, "notes"):
        text = note.get("headline") or note.get("text")
        if text and text not in found:
            found.append(str(text))
    return tuple(found)
