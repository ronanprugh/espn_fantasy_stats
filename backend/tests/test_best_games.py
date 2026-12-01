import math

from fastapi.testclient import TestClient

from app import loaders, main
from app.best_games import best_games, percentiles, season_games


def _teams(owners_by_team):
    return {"teams": [
        {"team_id": tid, "team_name": f"Team {tid}", "logo_url": "",
         "owners": [{"id": oid, "first_name": "Owner", "last_name": oid}]}
        for tid, oid in owners_by_team.items()
    ]}


def _game(week, a, a_pts, b, b_pts, playoff=False, played=True, live=False):
    if not played:
        a_pts = b_pts = 0.0
    winner = None if (live or not played) else a if a_pts > b_pts else b if b_pts > a_pts else None
    return {"week": week, "is_playoff": playoff,
            "round_label": "championship" if playoff else "regular",
            "team_a_id": a, "team_b_id": b,
            "team_a_score": a_pts, "team_b_score": b_pts, "winner_id": winner}


TEAMS = _teams({1: "o1", 2: "o2", 3: "o3", 4: "o4"})


def test_percentiles_span_zero_to_one_and_share_ties():
    assert percentiles([10, 30, 20]) == [0.0, 1.0, 0.5]
    assert percentiles([5, 5, 9]) == [0.25, 0.25, 1.0]
    assert percentiles([42]) == [1.0]


def test_high_scoring_and_close_beats_either_alone():
    matchups = [
        _game(1, 1, 150, 2, 148),   # high and close: the best
        _game(1, 3, 170, 4, 100),   # a blowout
        _game(2, 1, 90, 3, 89),     # closest, low-scoring
        _game(2, 2, 100, 4, 80),
    ]
    games = season_games(2024, TEAMS, matchups)
    assert [(g["winner"]["team_id"], g["loser"]["team_id"]) for g in games][0] == (1, 2)
    best = games[0]
    assert best["total"] == 298 and best["margin"] == 2 and best["losers_score"] == 148
    # Highest total of 4 (1), 2nd-narrowest margin of 4 (2/3): sqrt(2/3) = 81.6.
    assert (best["total_pct"], best["close_pct"]) == (100, 66.7)
    assert best["excitement"] == round(math.sqrt(2 / 3) * 100, 1) == 81.6
    # The blowout scored plenty but has the widest margin: 0.
    blowout = next(g for g in games if g["winner"]["team_id"] == 3 and g["week"] == 1)
    assert blowout["total_pct"] == 66.7 and blowout["close_pct"] == 0 and blowout["excitement"] == 0


def test_winner_comes_first_and_owners_ride_along():
    g = season_games(2024, TEAMS, [_game(1, 1, 90, 2, 110)])[0]
    assert g["winner"] == {"team_id": 2, "team_name": "Team 2", "logo_url": "",
                           "owner_id": "o2", "owner_name": "Owner o2", "score": 110}
    assert g["loser"]["team_id"] == 1 and not g["is_tie"]


def test_unplayed_and_live_games_are_left_out():
    games = season_games(2024, TEAMS, [
        _game(1, 1, 100, 2, 99),
        _game(2, 3, 60, 4, 58, live=True),
        _game(3, 1, 0, 3, 0, played=False),
    ])
    assert [g["week"] for g in games] == [1]
    assert season_games(2024, TEAMS, [_game(3, 1, 0, 3, 0, played=False)]) == []


def test_a_tie_counts_as_the_closest_game():
    games = season_games(2024, TEAMS, [_game(1, 1, 100, 2, 100), _game(1, 3, 100, 4, 90)])
    tie = next(g for g in games if g["is_tie"])
    assert tie["margin"] == 0 and tie["close_pct"] == 100


def test_all_time_ranks_across_seasons_and_limits():
    s2023 = [_game(1, 1, 100, 2, 99), _game(1, 3, 80, 4, 40), _game(2, 1, 70, 3, 69)]
    s2024 = [_game(1, 1, 200, 2, 199), _game(1, 3, 150, 4, 60), _game(15, 2, 120, 4, 119, playoff=True)]
    out = best_games([(2023, TEAMS, s2023), (2024, TEAMS, s2024)], limit=2)
    assert [s["year"] for s in out["seasons"]] == [2023, 2024]
    assert all(len(s["games"]) == 2 for s in out["seasons"])
    assert out["seasons"][1]["games_played"] == 3
    # Each season's best is 100 by percentile; the tie goes to the higher losing score.
    assert [(g["year"], g["losers_score"]) for g in out["all_time"]] == [(2024, 199), (2023, 99)]
    assert best_games([(2023, TEAMS, s2023)], all_time=False)["all_time"] is None


def _client(monkeypatch, by_year):
    ctx = main.LeagueContext(espn_league_id=1, espn_s2=None, swid=None, display_name="Test League")
    monkeypatch.setattr(loaders, "discover_years", lambda *a, **k: sorted(by_year))
    monkeypatch.setattr(loaders, "_get_season_teams", lambda lid, y, *a, **k: by_year[y][0])
    monkeypatch.setattr(loaders, "_get_season_matchups", lambda lid, y, *a, **k: by_year[y][1])
    main.app.dependency_overrides[main.get_user_league] = lambda: ctx
    return TestClient(main.app)


def test_endpoint(monkeypatch):
    by_year = {
        2023: (TEAMS, [_game(1, 1, 100, 2, 99), _game(1, 3, 80, 4, 40)]),
        2024: (TEAMS, [_game(1, 1, 120, 2, 118), _game(1, 3, 90, 4, 50)]),
    }
    try:
        client = _client(monkeypatch, by_year)
        r = client.get("/api/leagues/1/best_games")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["limit"] == 10 and [s["year"] for s in body["seasons"]] == [2023, 2024]
        assert len(body["all_time"]) == 4

        r = client.get("/api/leagues/1/best_games", params={"year": 2024, "limit": 1})
        body = r.json()
        assert [s["year"] for s in body["seasons"]] == [2024] and body["all_time"] is None
        assert body["seasons"][0]["games"][0]["winner"]["score"] == 120

        assert client.get("/api/leagues/1/best_games", params={"year": 1999}).status_code == 404
        assert client.get("/api/leagues/1/best_games", params={"limit": 0}).status_code == 422
    finally:
        main.app.dependency_overrides.clear()
