"""Print a club's results this season, then its next fixtures.

uv run python example.py            # Middlesbrough (ESPN id 369)
uv run python example.py 359        # another club, by ESPN id
"""

import sys

from espn_football import ESPNFootball


def main(team_id: str = "369") -> None:
    with ESPNFootball() as espn:
        for fixture in espn.schedule(team_id):
            stage = f" · {fixture.competition.stage}" if fixture.competition.stage else ""
            print(
                f"{fixture.kickoff:%d %b %Y}  {fixture.competition.name}{stage}: "
                f"{fixture.home.team.name} {fixture.home.score}–{fixture.away.score} "
                f"{fixture.away.team.name}"
            )
        for fixture in espn.schedule(team_id, fixtures=True)[:3]:
            print(
                f"next: {fixture.kickoff:%d %b %H:%M} UTC  {fixture.home.team.name} v "
                f"{fixture.away.team.name}"
            )


if __name__ == "__main__":
    main(*sys.argv[1:2])
