import contextlib
import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
from payloads import match_details, schedule, schedule_event, team

from espn_football import (
    BASE_URL,
    MATCH_PARTS,
    MAX_RETRY_WAIT,
    SCOREBOARD_LIMIT,
    ESPNFootball,
    ESPNFootballConnectionError,
    ESPNFootballError,
    ESPNFootballNotFoundError,
    ESPNFootballParseError,
    ESPNFootballTooManyRequestsError,
    MatchPart,
)
from espn_football.transport import Transport


def client(handler: Callable[[httpx.Request], httpx.Response], retries: int = 2) -> ESPNFootball:
    waits: list[float] = []
    espn = ESPNFootball(
        retries=retries,
        http=httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(handler)),
        sleep=waits.append,
    )
    return espn


def test_schedule_asks_for_the_team_season_and_fixtures() -> None:
    seen: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(
            200, json=schedule(schedule_event("2", date="2026-10-10T14:00Z"), schedule_event("1"))
        )

    fixtures = client(handler).schedule("369", season=2009, fixtures=True)
    assert [f.id for f in fixtures] == ["1", "2"], "oldest first"
    assert seen[0].path.endswith("/soccer/all/teams/369/schedule")
    assert dict(seen[0].params) == {"season": "2009", "fixture": "true"}


def test_match_reads_its_details() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/soccer/all/summary")
        assert request.url.params["event"] == "9001"
        return httpx.Response(200, json=match_details())

    assert client(handler).match("9001").home.score == 2


def recording(seen: list[httpx.URL], payload: dict[str, Any]) -> ESPNFootball:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(200, json=payload)

    return client(handler)


@pytest.mark.parametrize(
    ("call", "url", "params"),
    [
        (lambda e: e.get_teams("eng.2"), f"{BASE_URL}/eng.2/teams", {}),
        (lambda e: e.get_team("369"), f"{BASE_URL}/all/teams/369", {}),
        (lambda e: e.get_squad("369", "eng.2"), f"{BASE_URL}/eng.2/teams/369/roster", {}),
        (lambda e: e.get_news(), f"{BASE_URL}/all/news", {}),
        (
            lambda e: e.get_scoreboard("eng.2", date(2026, 12, 8)),
            f"{BASE_URL}/eng.2/scoreboard",
            {"dates": "20261208", "limit": "1000"},
        ),
        (
            lambda e: e.get_standings("eng.2", season=2010),
            "https://site.api.espn.com/apis/v2/sports/soccer/eng.2/standings",
            {"season": "2010"},
        ),
        (lambda e: e.get_match_details("9001"), f"{BASE_URL}/all/summary", {"event": "9001"}),
    ],
)
def test_each_method_asks_espn_for_its_data(
    call: Callable[[ESPNFootball], Any], url: str, params: dict[str, str]
) -> None:
    seen: list[httpx.URL] = []
    assert call(recording(seen, {"ok": True})) == {"ok": True}, "ESPN's JSON as it is"
    assert str(seen[0].copy_with(query=None)) == url
    assert dict(seen[0].params) == params


def test_a_scoreboard_asks_for_espn_s_most_matches_by_default() -> None:
    seen: list[httpx.URL] = []
    recording(seen, {"events": []}).get_scoreboard()
    assert dict(seen[0].params) == {"limit": str(SCOREBOARD_LIMIT)}, "ESPN's own default is 100"


def test_a_scoreboard_takes_a_smaller_limit() -> None:
    seen: list[httpx.URL] = []
    recording(seen, {"events": []}).get_scoreboard(limit=50)
    assert seen[0].params["limit"] == "50"


@pytest.mark.parametrize("limit", [0, SCOREBOARD_LIMIT + 1])
def test_a_limit_espn_would_ignore_is_refused(limit: int) -> None:
    with pytest.raises(ValueError, match="limit must be 1 to 1000"):
        recording([], {"events": []}).get_scoreboard(limit=limit)


def test_a_full_scoreboard_warns_it_may_be_cut_short(caplog: pytest.LogCaptureFixture) -> None:
    full = {"events": [{"id": str(n)} for n in range(3)]}
    assert len(recording([], full).get_scoreboard(day=date(2024, 8, 24), limit=3)["events"]) == 3
    assert "may be more" in caplog.text
    caplog.clear()
    recording([], full).get_scoreboard(limit=4)
    assert caplog.text == "", "room to spare: nothing cut"


def test_a_match_part_is_one_part_of_its_details() -> None:
    espn = recording([], match_details())
    assert espn.get_line_ups("9001")[0]["formation"] == "4-4-2"
    assert espn.get_commentary("9001") == [{"sequence": 1, "text": "First Half begins."}]
    assert espn.get_match_info("9001")["attendance"] == 20000
    assert espn.get_odds("9001") is None, "a part ESPN doesn't have"


def test_match_parts_come_from_one_request() -> None:
    seen: list[httpx.URL] = []
    parts = recording(seen, match_details()).get_match_parts(
        "9001", [MatchPart.LINE_UPS, MatchPart.COMMENTARY, MatchPart.ODDS]
    )
    assert list(parts) == ["rosters", "commentary"], "under ESPN's keys; missing ones left out"
    assert len(seen) == 1


def test_a_match_is_parsed_from_the_parts_it_reads() -> None:
    details = match_details()
    parts = recording([], details).get_match_parts("9001", MATCH_PARTS)
    assert set(parts) == {"header", "keyEvents", "gameInfo"}
    assert recording([], parts).match("9001") == recording([], details).match("9001")


def test_plays_follow_espn_s_pages() -> None:
    seen: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"pageCount": 2, "items": [{"id": str(page)}]})

    plays = client(handler).get_plays("9001")
    assert plays == {"count": 2, "items": [{"id": "1"}, {"id": "2"}]}
    assert str(seen[0].copy_with(query=None)) == (
        "https://sports.core.api.espn.com/v2/sports/soccer/leagues/all/events/9001"
        "/competitions/9001/plays"
    )
    assert seen[0].params["limit"] == "1000"


def test_team_reads_one_club() -> None:
    handler = lambda request: httpx.Response(200, json={"team": team("369", "Home Town")})  # noqa: E731
    assert client(handler).team("369").name == "Home Town"


def test_an_unknown_team_is_an_empty_object_raw_and_not_found_typed() -> None:
    """ESPN answers an unknown club's id with HTTP 200 and `{}`, not a 404."""
    espn = recording([], {})
    assert espn.get_team("999999") == {}
    with pytest.raises(ESPNFootballNotFoundError, match="no team 999999"):
        espn.team("999999")


def test_espns_not_found_code_in_a_server_error_is_not_found_and_not_retried() -> None:
    """ESPN answers an unknown club's schedule with HTTP 500 and code 2404."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500, json={"code": 2404, "detail": "http error: not found"})

    with pytest.raises(ESPNFootballNotFoundError):
        client(handler, retries=2).schedule("999999")
    assert calls == 1


def test_a_scoreboard_whose_events_arent_a_list_is_a_parse_error() -> None:
    with pytest.raises(ESPNFootballParseError, match="'events' isn't a list"):
        recording([], {"events": 42}).get_scoreboard()


def test_plays_whose_items_arent_a_list_are_a_parse_error() -> None:
    with pytest.raises(ESPNFootballParseError, match="'items' isn't a list"):
        recording([], {"items": 42, "pageCount": 1}).get_plays("1")


def test_an_unreadable_page_count_is_a_parse_error() -> None:
    with pytest.raises(ESPNFootballParseError, match="pageCount: unreadable 'unknown'"):
        recording([], {"items": [{"id": "1"}], "pageCount": "unknown"}).get_plays("1")


def test_a_page_count_past_the_most_pages_is_a_parse_error_not_endless_requests() -> None:
    seen: list[httpx.URL] = []
    with pytest.raises(ESPNFootballParseError, match="pages"):
        recording(seen, {"items": [{"id": "1"}], "pageCount": 10**9}).get_plays("1")
    assert len(seen) == 1


def test_a_page_count_too_large_for_a_float_still_meets_the_page_cap() -> None:
    """A JSON integer of 400 digits can't become a float: it's read as the integer it is."""
    text = '{"items": [{"id": "1"}], "pageCount": ' + "9" * 400 + "}"
    with pytest.raises(ESPNFootballParseError, match="more than 10 pages"):
        client(lambda request: httpx.Response(200, text=text)).get_plays("1")


def serving(*payloads: dict[str, Any]) -> tuple[ESPNFootball, list[int]]:
    """A client answering each request with the next payload (the last one again after that),
    recording the pages asked for."""
    asked: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(int(request.url.params["page"]))
        return httpx.Response(200, json=payloads[min(len(asked), len(payloads)) - 1])

    return client(handler), asked


def plays_page(index: int, ids: range, count: int = 5, pages: int = 3) -> dict[str, Any]:
    """A page of plays as ESPN sends one (its `$ref` left out)."""
    items = [{"id": str(n), "text": "Throw In"} for n in ids]
    return {"count": count, "pageIndex": index, "pageSize": 2, "pageCount": pages, "items": items}


PAGE_1, PAGE_2, PAGE_3 = (
    plays_page(1, range(0, 2)),
    plays_page(2, range(2, 4)),
    plays_page(3, range(4, 5)),
)


def test_plays_read_every_page_and_keep_espns_count() -> None:
    espn, asked = serving(PAGE_1, PAGE_2, PAGE_3)
    plays = espn.get_plays("1")
    assert plays["count"] == 5
    assert [play["id"] for play in plays["items"]] == ["0", "1", "2", "3", "4"]
    assert asked == [1, 2, 3]


@pytest.mark.parametrize(
    ("second", "why"),
    [
        (PAGE_1, "asked for page 2, ESPN sent page 1"),
        (plays_page(2, range(1, 3)), "play '1' came again on page 2"),
        (plays_page(2, range(0)), "page 2 of 3 is empty"),
    ],
    ids=["repeated page", "repeated play", "empty page before the last"],
)
def test_pages_that_dont_agree_are_read_again_then_an_error(
    second: dict[str, Any], why: str
) -> None:
    espn, asked = serving(PAGE_1, second, PAGE_1, second)
    with pytest.raises(ESPNFootballParseError, match=f"plays: {why}, twice in a row"):
        espn.get_plays("1")
    assert asked == [1, 2, 1, 2]


def without(page: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """`page` with each field set to its value, or left out when the value is `...`."""
    changed = {**page, **fields}
    return {key: value for key, value in changed.items() if value is not ...}


@pytest.mark.parametrize(
    "second",
    [
        without(PAGE_2, pageCount=..., count=None),
        without(PAGE_2, pageCount=None, count=...),
        without(PAGE_2, pageCount=..., count=...),
    ],
    ids=["no pageCount, null count", "null pageCount, no count", "neither"],
)
def test_a_page_without_totals_keeps_the_last_ones_known(second: dict[str, Any]) -> None:
    espn, asked = serving(PAGE_1, second, PAGE_3)
    plays = espn.get_plays("1")
    assert [play["id"] for play in plays["items"]] == ["0", "1", "2", "3", "4"]
    assert asked == [1, 2, 3]


@pytest.mark.parametrize(
    ("second", "why"),
    [
        (plays_page(2, range(2, 4), count=4, pages=2), "page 2 has pageCount 2, an earlier page 3"),
        (plays_page(2, range(2, 4), count=4), "page 2 has count 4, an earlier page 5"),
    ],
    ids=["lower pageCount", "lower count"],
)
def test_lower_totals_on_a_later_page_are_read_again_then_an_error(
    second: dict[str, Any], why: str
) -> None:
    espn, asked = serving(PAGE_1, second, PAGE_1, second)
    with pytest.raises(ESPNFootballParseError, match=f"plays: {why}, twice in a row"):
        espn.get_plays("1")
    assert asked == [1, 2, 1, 2]


def test_lower_totals_once_are_read_again() -> None:
    espn, asked = serving(
        PAGE_1, plays_page(2, range(2, 4), count=4, pages=2), PAGE_1, PAGE_2, PAGE_3
    )
    assert espn.get_plays("1")["count"] == 5
    assert asked == [1, 2, 1, 2, 3]


def test_fewer_plays_than_espn_counts_is_an_error() -> None:
    espn, asked = serving(plays_page(1, range(1), count=1805, pages=1))
    with pytest.raises(ESPNFootballParseError, match="ESPN counts 1805 plays, 1 were read"):
        espn.get_plays("1")
    assert asked == [1, 1]


def test_pages_that_disagree_once_are_read_again() -> None:
    espn, asked = serving(PAGE_1, PAGE_1, PAGE_1, PAGE_2, PAGE_3)
    assert espn.get_plays("1")["count"] == 5
    assert asked == [1, 2, 1, 2, 3]


def test_a_live_match_can_gain_plays_between_pages() -> None:
    espn, _ = serving(
        plays_page(1, range(0, 2), count=3, pages=2), plays_page(2, range(2, 4), count=4, pages=2)
    )
    assert espn.get_plays("1")["count"] == 4


def test_plays_without_ids_or_espns_page_fields_are_read() -> None:
    espn, asked = serving({"items": [{"text": "Foul"}, {"text": "Foul"}]})
    assert espn.get_plays("1") == {"count": 2, "items": [{"text": "Foul"}, {"text": "Foul"}]}
    assert asked == [1]


@pytest.mark.parametrize(
    "payload",
    [
        {"count": 0, "pageIndex": 1, "pageSize": 1000, "pageCount": 0, "items": []},
        {"count": 0, "pageIndex": 1, "pageSize": 1000, "pageCount": 1, "items": []},
        {"items": []},
    ],
)
def test_a_match_without_plays_is_an_empty_list(payload: dict[str, Any]) -> None:
    espn, asked = serving(payload)
    assert espn.get_plays("1") == {"count": 0, "items": []}
    assert asked == [1]


def test_json_nested_too_deep_to_decode_is_a_parse_error() -> None:
    """Too deep for Python's decoder on some platforms (RecursionError, "not JSON"); where it
    decodes, a list isn't an object. A parse error either way."""
    body = b"[" * 100_000 + b"]" * 100_000
    with pytest.raises(ESPNFootballParseError):
        client(lambda request: httpx.Response(200, content=body)).get_team("1")


def test_a_score_of_1e309_in_espns_json_is_read_as_unknown() -> None:
    text = '{"events": [EVENT]}'.replace("EVENT", json.dumps(schedule_event("1")))
    text = text.replace('"value": 2.0', '"value": 1e309', 1)
    assert "1e309" in text
    [fixture] = client(lambda request: httpx.Response(200, text=text)).schedule("369")
    assert fixture.home.score is None


def test_wrong_arguments_raise_value_or_type_errors() -> None:
    with pytest.raises(ValueError, match="retries"):
        ESPNFootball(retries=-1)
    with pytest.raises(TypeError, match=r"datetime\.date"):
        recording([], {"events": []}).get_scoreboard(day="2024-08-24")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value", [None, 42, "x", {}, [None], [7], float("inf"), 10**9, 10**400, "9" * 400, True]
)
@pytest.mark.parametrize("field", ["events", "items", "pageCount", "pageIndex", "count"])
def test_client_reads_of_espn_s_json_give_data_or_espn_errors(field: str, value: object) -> None:
    payload = {"events": [], "items": [{"id": "1"}], "pageCount": 1} | {field: value}
    text = json.dumps(payload)  # as ESPN would send it: infinity as `Infinity`
    espn = client(lambda request: httpx.Response(200, text=text))
    calls: list[Callable[[], object]] = [espn.get_scoreboard, lambda: espn.get_plays("1")]
    for call in calls:
        with contextlib.suppress(ESPNFootballError):
            call()


def test_an_unknown_match_is_not_found() -> None:
    handler = lambda request: httpx.Response(404, json={"code": 404})  # noqa: E731
    with pytest.raises(ESPNFootballNotFoundError):
        client(handler).match("1")


def test_server_errors_are_retried_then_raised() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    with pytest.raises(ESPNFootballConnectionError, match="503"):
        client(handler, retries=2).get_match_details("1")
    assert calls == 3


def test_a_retry_that_works_returns_the_data() -> None:
    answers = iter([httpx.Response(500), httpx.Response(200, json=match_details())])
    assert client(lambda request: next(answers)).match("9001").id == "9001"


def test_waits_between_retries_double_up_to_a_minute() -> None:
    waits: list[float] = []
    espn = ESPNFootball(
        retries=1025,  # past the point 2.0 ** n overflows a float
        http=httpx.Client(
            base_url=BASE_URL, transport=httpx.MockTransport(lambda r: httpx.Response(503))
        ),
        sleep=waits.append,
    )
    with pytest.raises(ESPNFootballConnectionError, match="503"):
        espn.get_team("1")
    assert waits[:8] == [1, 2, 4, 8, 16, 32, 60, 60]
    assert len(waits) == 1025
    assert max(waits) == MAX_RETRY_WAIT == 60


def test_rate_limiting_has_its_own_error() -> None:
    with pytest.raises(ESPNFootballTooManyRequestsError):
        client(lambda request: httpx.Response(429), retries=0).get_match_details("1")


def test_network_errors_are_connection_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(ESPNFootballConnectionError, match="unreachable"):
        client(handler, retries=1).get_match_details("1")


def test_a_body_that_isnt_json_is_a_parse_error() -> None:
    with pytest.raises(ESPNFootballParseError):
        client(lambda request: httpx.Response(200, text="<html>")).get_match_details("1")


NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def retrying(
    *answers: httpx.Response, retries: int = 2
) -> tuple[Transport, list[float], list[httpx.Request]]:
    """A transport answering with `answers` in turn (the last one again after that), recording
    its waits and requests, at a fixed time (`NOW`)."""
    waits: list[float] = []
    asked: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return answers[min(len(asked), len(answers)) - 1]

    http = httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(handler))
    return Transport(http, retries, waits.append, now=lambda: NOW), waits, asked


def test_a_retry_waits_as_long_as_retry_after_says() -> None:
    transport, waits, _ = retrying(
        httpx.Response(429, headers={"Retry-After": "30"}), httpx.Response(200, json={"ok": 1})
    )
    assert transport.get("/x") == {"ok": 1}
    assert waits == [30]


def test_a_server_errors_retry_after_is_honoured_too() -> None:
    transport, waits, _ = retrying(
        httpx.Response(503, headers={"Retry-After": "5"}), httpx.Response(200, json={})
    )
    transport.get("/x")
    assert waits == [5]


@pytest.mark.parametrize(
    ("header", "wait"),
    [
        ("Wed, 09 Dec 2026 12:00:30 GMT", 30),
        ("Wed, 09 Dec 2026 11:00:00 GMT", 0),  # already past
        ("Wed, 09 Dec 2026 12:01:00 -0000", 60),
        (" 60 ", 60),  # the cap itself is honoured
        ("000000000000000030", 30),  # leading zeros don't make it longer
        ("0" * 5000 + "30", 30),
        ("0", 0),
        ("000", 0),
    ],
)
def test_retry_after_in_seconds_or_as_a_date(header: str, wait: float) -> None:
    transport, waits, _ = retrying(
        httpx.Response(429, headers={"Retry-After": header}), httpx.Response(200, json={})
    )
    transport.get("/x")
    assert waits == [wait]


@pytest.mark.parametrize(
    "header", ["", "-5", "1.5", "soon", "30, 30", "Wed, 32 Dec 2026 12:00:30 GMT", "²"]
)
def test_an_unreadable_retry_after_falls_back_to_doubling_waits(header: str) -> None:
    # As bytes, the way a server sends it: httpx refuses a non-ASCII `str` header.
    transport, waits, _ = retrying(httpx.Response(503, headers={b"Retry-After": header.encode()}))
    with pytest.raises(ESPNFootballConnectionError, match="503"):
        transport.get("/x")
    assert waits == [1, 2]


@pytest.mark.parametrize(
    "header",
    ["61", "3600", "000000000000000061", "9" * 400, "9" * 5000, "Fri, 31 Dec 9999 23:59:59 GMT"],
)
def test_a_retry_after_longer_than_the_cap_raises_at_once(header: str) -> None:
    transport, waits, asked = retrying(httpx.Response(429, headers={"Retry-After": header}))
    with pytest.raises(ESPNFootballTooManyRequestsError, match="MAX_RETRY_WAIT") as raised:
        transport.get("/x")
    assert (waits, len(asked)) == ([], 1)
    assert raised.value.response.headers["Retry-After"] == header


def test_a_server_error_asking_for_too_long_a_wait_is_a_connection_error() -> None:
    transport, waits, _ = retrying(httpx.Response(503, headers={"Retry-After": "120"}))
    with pytest.raises(ESPNFootballConnectionError, match=r"503.*Retry-After '120'"):
        transport.get("/x")
    assert waits == []


def test_retry_after_on_the_last_try_doesnt_wait() -> None:
    transport, waits, asked = retrying(
        httpx.Response(429, headers={"Retry-After": "30"}), retries=0
    )
    with pytest.raises(ESPNFootballTooManyRequestsError):
        transport.get("/x")
    assert (waits, len(asked)) == ([], 1)
