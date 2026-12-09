"""The parsers' guarantee: whatever shape ESPN sends, a public `parse_*` function returns a model
or raises `ESPNFootballParseError`, never a bare Python error. Specific shapes seen from ESPN
first, then a sweep that breaks every field of each payload in turn."""

import copy
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from payloads import HOME_ID, goal, match_details, schedule, schedule_event, team, teams_payload

from espn_football import (
    ESPNFootballParseError,
    Score,
    parse_match,
    parse_schedule,
    parse_team,
    parse_teams,
)


def test_an_unreadable_shootout_score_is_a_parse_error_naming_it() -> None:
    details = match_details()
    details["header"]["competitions"][0]["competitors"][0]["shootoutScore"] = "x"
    with pytest.raises(ESPNFootballParseError, match="home shootoutScore: unreadable 'x'"):
        parse_match(details)


def test_a_whole_number_shootout_score_written_as_a_float_or_text_is_read() -> None:
    details = match_details(home_shootout=5.0)
    details["header"]["competitions"][0]["competitors"][1]["shootoutScore"] = "4"
    match = parse_match(details)
    assert (match.home.penalties, match.away.penalties) == (5, 4)


def test_a_null_teams_list_is_a_parse_error() -> None:
    with pytest.raises(ESPNFootballParseError, match="'teams'"):
        parse_teams({"sports": [{"leagues": [{"teams": None}]}]})


def test_null_or_odd_optional_lists_are_read_as_empty() -> None:
    details = match_details()
    competition = details["header"]["competitions"][0]
    competition["notes"] = ["After Extra Time"]  # strings, not objects: left out
    competition["details"] = None
    competition["competitors"][0]["linescores"] = [1, 0]  # not objects: no score per half
    competition["competitors"][0]["team"]["logos"] = [None]
    details["keyEvents"] = [None, *details["keyEvents"]]
    match = parse_match(details)
    assert match.notes == ()
    assert len(match.goals) == 3
    assert match.half_time is not None, "counted from the goals instead"
    assert match.home.team.logo is not None, "ESPN's badge address, from the club's id"


@pytest.mark.parametrize("slot", [None, {"displayValue": None}], ids=["null", "null-value"])
def test_a_null_score_slot_keeps_the_slots_after_it_in_their_periods(slot: Any) -> None:
    details = match_details(home_score="1", away_score="0", key_events=[])
    home, away = details["header"]["competitions"][0]["competitors"]
    home["linescores"] = [slot, {"displayValue": "1"}]
    away["linescores"] = [slot, {"displayValue": "0"}]
    match = parse_match(details)
    assert match.half_time is None, "the second half's 1-0 is not the first half's"
    assert match.full_time == Score(1, 0)


def test_a_null_first_half_is_counted_from_the_goals_when_they_account_for_the_score() -> None:
    details = match_details(
        home_score="1", away_score="0", key_events=[goal(HOME_ID, "Ann", "50'", 2)]
    )
    home, away = details["header"]["competitions"][0]["competitors"]
    home["linescores"] = [None, {"displayValue": "1"}]
    away["linescores"] = [None, {"displayValue": "0"}]
    assert parse_match(details).half_time == Score(0, 0)


def test_null_extra_time_slots_are_not_extra_time() -> None:
    details = match_details()
    for competitor, lines in zip(
        details["header"]["competitions"][0]["competitors"], ([1, 1], [0, 1]), strict=True
    ):
        competitor["linescores"] = [{"displayValue": str(n)} for n in lines] + [None, None]
    match = parse_match(details)
    assert match.finish == "regular" and match.after_extra_time is None
    assert (match.half_time, match.full_time) == (Score(1, 0), Score(2, 1))


def test_a_null_competitors_list_is_a_parse_error() -> None:
    details = match_details()
    details["header"]["competitions"][0]["competitors"] = None
    with pytest.raises(ESPNFootballParseError, match="'competitors'"):
        parse_match(details)


def test_an_infinite_score_is_unreadable_not_an_overflow() -> None:
    """1e309 in ESPN's JSON decodes to infinity, which can't be a whole number."""
    details = match_details()
    details["header"]["competitions"][0]["competitors"][0]["score"] = float("inf")
    details["gameInfo"]["attendance"] = "1e309"
    match = parse_match(details)
    assert match.home.score is None, "an unreadable score is unknown"
    assert match.attendance is None


def test_an_infinite_shootout_score_is_a_parse_error() -> None:
    details = match_details(home_shootout=float("inf"))
    with pytest.raises(ESPNFootballParseError, match="shootoutScore"):
        parse_match(details)


def test_integers_too_large_for_a_float_are_read_exactly() -> None:
    details = match_details(home_shootout=4)
    competitor = details["header"]["competitions"][0]["competitors"][0]
    competitor["score"] = 10**400
    competitor["shootoutScore"] = 10**400
    match = parse_match(details)
    assert match.home.score == 10**400
    assert match.home.penalties == 10**400


def test_scores_sent_as_text_are_read_exactly() -> None:
    """2**53 + 1 is the first integer a float can't hold: as text it must not pass through one."""
    details = match_details(away_lines=[0, 1])
    competitor = details["header"]["competitions"][0]["competitors"][0]
    competitor["score"] = "9007199254740993"
    competitor["linescores"] = [{"displayValue": "9007199254740993"}, {"displayValue": "0"}]
    details["gameInfo"]["attendance"] = "9007199254740993"
    match = parse_match(details)
    assert match.home.score == 9007199254740993
    assert match.attendance == 9007199254740993
    assert match.half_time is not None
    assert match.half_time.home == 9007199254740993


def test_scores_written_as_fractions_are_still_read() -> None:
    details = match_details()
    details["header"]["competitions"][0]["competitors"][0]["score"] = "2.0"
    assert parse_match(details).home.score == 2


def test_a_payload_that_isnt_an_object_is_a_parse_error() -> None:
    for parse in (parse_match, parse_schedule, parse_teams, parse_team):
        with pytest.raises(ESPNFootballParseError):
            parse([])  # type: ignore[arg-type]


# The sweep

BREAKAGES: tuple[Any, ...] = (
    None,
    [],
    {},
    "x",
    7,
    -1.5,
    True,
    float("inf"),  # JSON's 1e309 decodes to infinity
    float("nan"),
    "1e309",
    10**400,  # a JSON integer too large for a float
    "9" * 400,
    [None],
    [7],
    ["x"],
    {"x": None},
)


def paths(data: Any, prefix: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    """Every key and index in a payload, outermost first."""
    items = (
        data.items()
        if isinstance(data, dict)
        else enumerate(data)
        if isinstance(data, list)
        else ()
    )
    for key, value in items:
        yield (*prefix, key)
        yield from paths(value, (*prefix, key))


def broken(payload: Any, path: tuple[Any, ...], value: Any) -> Any:
    copied = copy.deepcopy(payload)
    target = copied
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return copied


PAYLOADS: list[tuple[str, Callable[[Any], object], Any]] = [
    ("match", parse_match, match_details(home_lines=[1, 1], away_lines=[0, 1], home_shootout=4)),
    ("schedule", parse_schedule, schedule(schedule_event("1"), schedule_event("2"))),
    ("teams", parse_teams, teams_payload(team("1", "Home Town"), team("2", "Away United"))),
]


@pytest.mark.parametrize(("name", "parse", "payload"), PAYLOADS, ids=[p[0] for p in PAYLOADS])
def test_breaking_any_field_gives_a_model_or_a_parse_error(
    name: str, parse: Callable[[Any], object], payload: Any
) -> None:
    tried = 0
    for path in paths(payload):
        for value in BREAKAGES:
            tried += 1
            try:
                parse(broken(payload, path, value))
            except ESPNFootballParseError:
                pass
            except Exception as error:
                pytest.fail(f"{name}{list(path)} = {value!r}: {type(error).__name__}: {error}")
    assert tried > 100, "the sweep reached the payload's fields"
