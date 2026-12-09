from datetime import UTC, datetime
from typing import Any

import pytest
from payloads import (
    AWAY_ID,
    HOME_ID,
    goal,
    key_event,
    match_details,
    schedule,
    schedule_event,
    team,
    teams_payload,
)

from espn_football import (
    ESPNFootballParseError,
    Score,
    parse_match,
    parse_schedule,
    parse_team,
    parse_teams,
)


def test_a_match_reads_its_teams_score_ground_and_goals() -> None:
    match = parse_match(match_details(home_lines=[1, 1], away_lines=[0, 1]))
    assert match.id == "9001"
    assert match.kickoff == datetime(2026, 10, 3, 14, tzinfo=UTC)
    assert (match.home.team.name, match.home.score, match.away.score) == ("Home Town", 2, 1)
    assert match.status == "final" and match.finish == "regular"
    assert match.venue is not None and match.venue.name == "Home Park"
    assert match.attendance == 20000
    assert [(g.player, str(g.minute), g.kind) for g in match.goals] == [
        ("Ann Striker", "12'", "goal"),
        ("Bea Forward", "50'", "goal"),
        ("Cal Winger", "90+3'", "goal"),
    ]
    assert (match.half_time, match.full_time) == (Score(1, 0), Score(2, 1))
    assert match.after_extra_time is None and match.penalties is None


def test_the_competition_names_its_season_and_round() -> None:
    match = parse_match(
        match_details(season_name="2009/10 English Carling Cup, Round 2", slug="eng.league_cup")
    )
    assert match.competition.name == "English Carling Cup"
    assert match.competition.season == "2009/10"
    assert match.competition.stage == "Round 2"
    assert match.competition.kind == "cup"


def test_a_leagues_regular_season_has_no_stage() -> None:
    assert parse_match(match_details()).competition.stage is None
    assert parse_match(match_details()).competition.kind == "league"


def test_extra_time_and_penalties_give_each_stages_score() -> None:
    match = parse_match(
        match_details(
            home_score="2",
            away_score="2",
            home_lines=[1, 0, 0, 1, 14],
            away_lines=[0, 1, 0, 1, 13],
            home_shootout=14.0,
            away_shootout=13.0,
            status_name="STATUS_FINAL_PEN",
            key_events=[
                goal(HOME_ID, "Ann Striker", "10'", 1),
                goal(AWAY_ID, "Bea Forward", "62'", 2),
                goal(HOME_ID, "Cal Winger", "109'", 4),
                key_event(
                    "penalty---scored",
                    "Penalty - Scored",
                    AWAY_ID,
                    "Dee Back",
                    "120'+3'",
                    4,
                    scoring=True,
                ),
            ],
        )
    )
    assert match.finish == "penalties"
    assert match.half_time == Score(1, 0)
    assert match.full_time == Score(1, 1)
    assert match.after_extra_time == Score(2, 2)
    assert match.penalties == Score(14, 13)
    assert match.goals[-1].kind == "penalty"


def test_older_matches_count_half_and_full_time_from_the_goals() -> None:
    # ESPN has no per-period scores for older matches, and marks extra time only in a note.
    match = parse_match(
        match_details(
            home_score="2",
            away_score="1",
            notes=[{"type": "event-ingest-note", "text": "After Extra Time"}],
            key_events=[
                goal(AWAY_ID, "Bea Forward", "43'", None),
                goal(HOME_ID, "Ann Striker", "60'", None),
                goal(HOME_ID, "Cal Winger", "103'", None),
            ],
        )
    )
    assert match.finish == "extra_time"
    assert match.half_time == Score(0, 1)
    assert match.full_time == Score(1, 1)
    assert match.after_extra_time == Score(2, 1)
    assert [g.minute.period for g in match.goals] == [1, 2, 3]


def test_a_finished_match_without_its_goals_takes_full_time_from_the_score() -> None:
    # Event 268198 finished 2-2, but ESPN's feed has none of its goals.
    match = parse_match(match_details(home_score="2", away_score="2", key_events=[]))
    assert match.full_time == Score(2, 2)
    assert match.half_time is None, "no goals or per-half scores to tell it from"
    assert match.after_extra_time is None


def test_goals_that_dont_account_for_the_score_dont_give_a_stage_score() -> None:
    match = parse_match(
        match_details(home_score="2", away_score="1", key_events=[goal(HOME_ID, "Ann", "12'", 1)])
    )
    assert (match.half_time, match.full_time) == (None, Score(2, 1))


def test_per_half_scores_that_dont_add_up_are_not_used() -> None:
    match = parse_match(match_details(home_lines=[3, 0], away_lines=[0, 0]))
    assert match.half_time == Score(1, 0), "counted from the goals instead"
    assert match.full_time == Score(2, 1)


def marker(kind: str, minute: str, period: int) -> dict[str, Any]:
    """A key event that isn't a goal or card, such as "end-regular-time" or "start-shootout"."""
    return key_event(kind, kind, HOME_ID, "", minute, period)


def test_penalties_straight_after_90_minutes_have_no_extra_time_score() -> None:
    # Argentina 1-1 Ecuador (event 703946), Copa América 2024 quarter-final: no extra time.
    # As ESPN sends it: five score slots a side, the extra-time ones zero-filled though extra time
    # wasn't played, then the shoot-out; the key events skip from period 2 to the shoot-out (5).
    details = match_details(
        home_score="1",
        away_score="1",
        home_lines=[1, 0, 0, 0, 4],
        away_lines=[0, 1, 0, 0, 2],
        home_shootout=4.0,
        away_shootout=2.0,
        status_name="STATUS_FINAL_PEN",
        notes=[{"type": "event-ingest-note", "text": "Argentina advance 4-2 on penalties."}],
        key_events=[
            goal(HOME_ID, "Ann Striker", "35'", 1),
            marker("halftime", "45'+3'", 1),
            goal(AWAY_ID, "Bea Forward", "90'+1'", 2),
            marker("end-regular-time", "90'+8'", 2),
            marker("start-shootout", "90'", 5),
            marker("end-match", "98'", 5),
        ],
    )
    match = parse_match(details)
    assert match.finish == "penalties"
    assert (match.half_time, match.full_time) == (Score(1, 0), Score(1, 1))
    assert match.after_extra_time is None
    assert match.penalties == Score(4, 2)


def test_a_scoreless_extra_time_is_known_from_its_key_events() -> None:
    # Chelsea 0-0 Liverpool (event 634288), FA Cup final 2022: 120 goalless minutes, then
    # penalties. Its score slots look like the Copa quarter-final's; its key events don't.
    details = match_details(
        home_score="0",
        away_score="0",
        home_lines=[0, 0, 0, 0, 5],
        away_lines=[0, 0, 0, 0, 6],
        home_shootout=5.0,
        away_shootout=6.0,
        status_name="STATUS_FINAL_PEN",
        notes=[{"type": "event-ingest-note", "text": "Liverpool win 6-5 on penalties."}],
        key_events=[
            marker("end-regular-time", "90'+4'", 2),
            marker("start-extra-time", "90'", 3),
            marker("halftime-extra-time", "105'+1'", 3),
            marker("start-2nd-half-extra-time", "105'", 4),
            marker("end-extra-time", "120'+2'", 4),
            marker("start-shootout", "120'", 5),
        ],
    )
    match = parse_match(details)
    assert match.finish == "penalties"
    assert (match.half_time, match.full_time) == (Score(0, 0), Score(0, 0))
    assert match.after_extra_time == Score(0, 0)
    assert match.penalties == Score(5, 6)


def test_without_score_slots_or_extra_time_events_extra_time_is_unknown() -> None:
    match = parse_match(
        match_details(
            home_score="1",
            away_score="1",
            home_shootout=4.0,
            away_shootout=2.0,
            status_name="STATUS_FINAL_PEN",
            key_events=[goal(HOME_ID, "Ann", "35'", 1), goal(AWAY_ID, "Bea", "90'+1'", 2)],
        )
    )
    assert (match.full_time, match.after_extra_time) == (Score(1, 1), None)


def test_a_match_at_half_time_has_no_full_time_score() -> None:
    match = parse_match(
        match_details(
            home_score="1",
            away_score="0",
            home_lines=[1, 0],
            away_lines=[0, 0],
            state="in",
            status_name="STATUS_HALFTIME",
            period=2,
            key_events=[goal(HOME_ID, "Ann Striker", "12'", 1)],
        )
    )
    assert match.status == "in_progress"
    assert (match.half_time, match.full_time, match.after_extra_time) == (Score(1, 0), None, None)


@pytest.mark.parametrize(
    ("status_name", "period", "stages"),
    [
        ("STATUS_FIRST_HALF", 1, (None, None)),
        ("STATUS_SECOND_HALF", 2, (Score(1, 0), None)),
        ("STATUS_FIRST_HALF_EXTRA_TIME", 3, (Score(1, 0), Score(1, 1))),
        ("STATUS_SECOND_HALF", None, (None, None)),
    ],
)
def test_a_live_match_has_the_score_of_each_stage_thats_over(
    status_name: str, period: int | None, stages: tuple[Score | None, Score | None]
) -> None:
    match = parse_match(
        match_details(
            home_score="1",
            away_score="1",
            state="in",
            status_name=status_name,
            period=period,
            key_events=[goal(HOME_ID, "Ann", "12'", 1), goal(AWAY_ID, "Bea", "50'", 2)],
        )
    )
    assert (match.half_time, match.full_time) == stages
    assert match.after_extra_time is None


def test_own_goals_count_for_the_other_side_and_cards_are_read() -> None:
    match = parse_match(
        match_details(
            home_score="1",
            away_score="0",
            key_events=[
                key_event("own-goal", "Own Goal", HOME_ID, "Eve Defender", "30'", 1, scoring=True),
                key_event("yellow-card", "Yellow Card", AWAY_ID, "Eve Defender", "31'", 1),
                key_event("red-card", "Red Card", AWAY_ID, "Fay Keeper", "88'", 2),
                key_event(
                    "penalty---scored",
                    "Penalty - Scored",
                    HOME_ID,
                    "Gil Nine",
                    "45'+4'",
                    1,
                    scoring=True,
                ),
            ],
        )
    )
    own_goal, penalty = match.goals
    assert (own_goal.team_id, own_goal.player, own_goal.kind) == (
        HOME_ID,
        "Eve Defender",
        "own_goal",
    )
    assert penalty.kind == "penalty"
    assert [(c.player, c.colour) for c in match.cards] == [
        ("Eve Defender", "yellow"),
        ("Fay Keeper", "red"),
    ], "a penalty 'scored' is not a red card"


def test_shootout_kicks_arent_goals() -> None:
    kick = goal(HOME_ID, "Ann Striker", "120'", 4)
    kick["shootout"] = True
    match = parse_match(match_details(home_score="0", away_score="0", key_events=[kick]))
    assert match.goals == ()


def test_a_match_not_yet_played_has_no_score() -> None:
    match = parse_match(match_details(state="pre", status_name="STATUS_SCHEDULED", key_events=[]))
    assert match.status == "scheduled"
    assert match.home.score is None and match.away.score is None
    assert match.half_time is None and match.finish is None


def test_a_postponed_match_says_so() -> None:
    match = parse_match(match_details(state="post", status_name="STATUS_POSTPONED", key_events=[]))
    assert match.status == "postponed"


def test_no_attendance_figure_is_none_not_zero() -> None:
    assert parse_match(match_details(attendance=0)).attendance is None


def test_a_schedule_lists_fixtures_with_competition_and_score() -> None:
    fixtures = parse_schedule(
        schedule(
            schedule_event("1"),
            schedule_event(
                "2", slug="eng.fa", season="2026-27 English FA Cup", stage="Third Round"
            ),
            schedule_event(
                "3", slug="club.friendly", season="2026  Club Friendly", stage="Club Friendly"
            ),
            schedule_event("4", state="pre", status_name="STATUS_SCHEDULED"),
        )
    )
    league, cup, friendly, upcoming = fixtures
    assert (league.home.score, league.away.score, league.competition.stage) == (2, 1, None)
    assert (cup.competition.kind, cup.competition.stage) == ("cup", "Third Round")
    assert friendly.competition.kind == "friendly" and friendly.competition.stage is None
    assert upcoming.status == "scheduled" and upcoming.home.score is None
    assert league.attendance is None
    assert league.side_of(HOME_ID) == "home" and league.side_of(AWAY_ID) == "away"
    assert league.side_of("999") is None


def test_a_round_drops_espns_prefix() -> None:
    (fixture,) = parse_schedule(
        schedule(
            schedule_event(
                slug="eng.league_cup",
                season="2016-17 English Football League Cup",
                stage="Football League Cup - Second Round",
            )
        )
    )
    assert fixture.competition.stage == "Second Round"


def test_a_schedule_knows_extra_time_from_its_note() -> None:
    (fixture,) = parse_schedule(
        schedule(schedule_event(notes=[{"type": "event-ingest-note", "text": "After Extra Time"}]))
    )
    assert fixture.finish == "extra_time"


def test_teams_and_their_badges() -> None:
    (club,) = parse_teams(teams_payload(team("7", "Seven Rovers")))
    assert club.logo == "https://img.test/500/7.png"
    assert club.logo_dark == "https://img.test/500-dark/7.png"
    bare = parse_team(team("8", "Eight Athletic", logos=False))
    assert bare.logo == "https://a.espncdn.com/i/teamlogos/soccer/500/8.png"
    assert bare.logo_dark is None


@pytest.mark.parametrize(
    "broken",
    [
        {},
        {"header": {"league": {"slug": "eng.2"}, "season": {"name": "x"}, "competitions": []}},
    ],
)
def test_a_changed_shape_is_a_parse_error(broken: dict[str, object]) -> None:
    with pytest.raises(ESPNFootballParseError):
        parse_match(broken)


def test_a_schedule_without_events_is_a_parse_error() -> None:
    with pytest.raises(ESPNFootballParseError, match="events"):
        parse_schedule({"team": {}})


def test_short_names_come_from_the_details() -> None:
    payload = match_details(
        home_score="1", away_score="0", key_events=[goal(HOME_ID, "Ann Striker", "12'", 1)]
    )
    payload["keyEvents"][0]["participants"][0]["athlete"]["id"] = "55"
    payload["header"]["competitions"][0]["details"] = [
        {"participants": [{"athlete": {"id": "55", "shortName": "A. Striker"}}]}
    ]
    assert parse_match(payload).goals[0].player_short == "A. Striker"
