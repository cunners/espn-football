"""Synthetic ESPN payloads, shaped like ESPN's own (made-up clubs and players, never recorded
data). When ESPN changes shape, change it here too, then fix `parse.py`."""

from typing import Any

HOME_ID = "101"
AWAY_ID = "202"


def team(team_id: str, name: str, logos: bool = True) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": team_id,
        "location": name,
        "name": name,
        "displayName": name,
        "shortDisplayName": name.split()[0],
        "abbreviation": name[:3].upper(),
    }
    if logos:
        data["logos"] = [
            {"href": f"https://img.test/500/{team_id}.png", "rel": ["full", "default"]},
            {"href": f"https://img.test/500-dark/{team_id}.png", "rel": ["full", "dark"]},
        ]
    return data


def status(
    name: str = "STATUS_FULL_TIME", state: str = "post", period: int | None = None
) -> dict[str, Any]:
    found: dict[str, Any] = {"type": {"name": name, "state": state, "completed": state == "post"}}
    if period is not None:
        found["period"] = period
    return found


def competitor(
    side: str,
    data: dict[str, Any],
    score: str | None,
    lines: list[int] | None = None,
    shootout: float | None = None,
) -> dict[str, Any]:
    found: dict[str, Any] = {"id": data["id"], "homeAway": side, "team": data}
    if score is not None:
        found["score"] = score
    if lines is not None:
        found["linescores"] = [{"displayValue": str(n)} for n in lines]
    if shootout is not None:
        found["shootoutScore"] = shootout
    return found


def key_event(
    kind: str,
    text: str,
    team_id: str,
    player: str,
    minute: str,
    period: int | None,
    scoring: bool = False,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "type": {"type": kind, "text": text},
        "clock": {"displayValue": minute},
        "team": {"id": team_id},
        "participants": [{"athlete": {"displayName": player}}],
        "scoringPlay": scoring,
        "shootout": False,
    }
    if period is not None:
        event["period"] = {"number": period}
    return event


def goal(team_id: str, player: str, minute: str, period: int | None = 1) -> dict[str, Any]:
    return key_event("goal", "Goal", team_id, player, minute, period, scoring=True)


def match_details(
    *,
    home_score: str = "2",
    away_score: str = "1",
    home_lines: list[int] | None = None,
    away_lines: list[int] | None = None,
    home_shootout: float | None = None,
    away_shootout: float | None = None,
    state: str = "post",
    status_name: str = "STATUS_FULL_TIME",
    period: int | None = None,
    season_name: str = "2026-27 English League Championship, Regular Season",
    slug: str = "eng.2",
    key_events: list[dict[str, Any]] | None = None,
    notes: list[dict[str, Any]] | None = None,
    attendance: int = 20000,
) -> dict[str, Any]:
    """A match's details (`/all/summary?event=`). By default a 2–1 home league win, with line-ups
    and commentary alongside the parts `parse_match` reads."""
    scored = state != "pre"
    return {
        "header": {
            "league": {"slug": slug, "name": "English League Championship"},
            "season": {"year": 2026, "name": season_name},
            "competitions": [
                {
                    "id": "9001",
                    "date": "2026-10-03T14:00Z",
                    "status": status(status_name, state, period),
                    "notes": notes or [],
                    "competitors": [
                        competitor(
                            "home",
                            team(HOME_ID, "Home Town"),
                            home_score if scored else None,
                            home_lines,
                            home_shootout,
                        ),
                        competitor(
                            "away",
                            team(AWAY_ID, "Away United"),
                            away_score if scored else None,
                            away_lines,
                            away_shootout,
                        ),
                    ],
                }
            ],
        },
        "gameInfo": {
            "venue": {"fullName": "Home Park", "address": {"city": "Hometown"}},
            "attendance": attendance,
        },
        "keyEvents": key_events
        if key_events is not None
        else [
            goal(HOME_ID, "Ann Striker", "12'", 1),
            goal(AWAY_ID, "Bea Forward", "50'", 2),
            goal(HOME_ID, "Cal Winger", "90'+3'", 2),
        ],
        "rosters": [
            {"homeAway": "home", "formation": "4-4-2", "roster": [{"jersey": "9"}]},
            {"homeAway": "away", "formation": "4-3-3", "roster": [{"jersey": "10"}]},
        ],
        "commentary": [{"sequence": 1, "text": "First Half begins."}],
        "wallclockAvailable": True,
    }


def schedule_event(
    event_id: str = "9001",
    *,
    date: str = "2026-10-03T14:00Z",
    slug: str = "eng.2",
    season: str = "2026-27 English League Championship",
    stage: str = "Regular Season",
    state: str = "post",
    status_name: str = "STATUS_FULL_TIME",
    home_score: float = 2.0,
    away_score: float = 1.0,
    notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """One entry of a team's schedule (`/all/teams/{id}/schedule`)."""
    scored = state != "pre"
    return {
        "id": event_id,
        "date": date,
        "league": {"slug": slug},
        "season": {"year": 2026, "displayName": season},
        "seasonType": {"name": stage},
        "competitions": [
            {
                "id": event_id,
                "date": date,
                "attendance": 0,
                "venue": {"fullName": "Home Park", "address": {"city": "Hometown"}},
                "status": status(status_name, state),
                "notes": notes or [],
                "competitors": [
                    {
                        **competitor("home", team(HOME_ID, "Home Town"), None),
                        **(
                            {"score": {"value": home_score, "displayValue": str(int(home_score))}}
                            if scored
                            else {}
                        ),
                    },
                    {
                        **competitor("away", team(AWAY_ID, "Away United"), None),
                        **(
                            {"score": {"value": away_score, "displayValue": str(int(away_score))}}
                            if scored
                            else {}
                        ),
                    },
                ],
            }
        ],
    }


def schedule(*events: dict[str, Any]) -> dict[str, Any]:
    return {"team": team(HOME_ID, "Home Town"), "events": list(events)}


def teams_payload(*teams: dict[str, Any]) -> dict[str, Any]:
    return {"sports": [{"leagues": [{"teams": [{"team": t} for t in teams]}]}]}
