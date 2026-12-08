"""Lineup management: max PF (the best lineup a roster allowed), the lineup
calls that cost points, per-season totals and the all-time endpoint."""

from datetime import datetime, timezone
from types import SimpleNamespace as NS

from fastapi.testclient import TestClient

from app import loaders, main
from app.lineups import aggregate_seasons, optimal_lineup, summarize, team_week

SLOTS = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "RB/WR/TE": 1, "D/ST": 1, "K": 1, "BE": 6, "IR": 1}


def p(name, pos, slot, pts):
    return {"name": name, "player_id": hash(name) % 1000, "position": pos, "slot_position": slot,
            "points": pts, "projected_points": 0.0}


def roster(**overrides):
    """A full lineup scoring 100, and a bench."""
    players = [
        p("QB1", "QB", "QB", 20), p("RB1", "RB", "RB", 15), p("RB2", "RB", "RB", 10),
        p("WR1", "WR", "WR", 14), p("WR2", "WR", "WR", 11), p("TE1", "TE", "TE", 8),
        p("FX", "WR", "RB/WR/TE", 9), p("DST", "D/ST", "D/ST", 7), p("K1", "K", "K", 6),
        p("QB2", "QB", "BE", 5), p("RB3", "RB", "BE", 3),
    ]
    return players + overrides.get("extra", [])


def test_a_perfect_lineup_scores_its_max():
    best, picks = optimal_lineup(roster(), SLOTS)
    assert best == 100 and len(picks) == 9
    week = team_week({"team_id": 1, "lineup": roster()}, None, SLOTS)
    assert week["efficiency"] == 1.0 and week["missed_points"] == 0
    assert week["should_have_started"] == [] and week["should_have_sat"] == []
    assert week["bench_points"] == 8


def test_bench_points_go_where_they_fit_including_flex():
    # A bench TE outscoring the starting one takes the TE slot, and a bench
    # WR outscoring the flex takes the flex. WR9 (12) also beats WR2 (11),
    # but WR2 keeping his slot with WR9 at flex is worth the same, and the
    # lineup closest to the one set wins the tie.
    lineup = roster(extra=[p("TE2", "TE", "BE", 18), p("WR9", "WR", "BE", 12)])
    week = team_week({"team_id": 1, "lineup": lineup}, None, SLOTS)
    # Best: TE2 at TE (18), WR9 at flex (12) -> 100 - 8 - 9 + 18 + 12.
    assert week["optimal_points"] == 113 and week["missed_points"] == 13
    assert [(x["name"], x["optimal_slot"]) for x in week["should_have_started"]] == [
        ("TE2", "TE"), ("WR9", "RB/WR/TE"),
    ]
    assert [x["name"] for x in week["should_have_sat"]] == ["TE1", "FX"]


def test_ir_players_are_left_out():
    lineup = roster(extra=[p("Hurt", "QB", "IR", 40)])
    assert optimal_lineup(lineup, SLOTS)[0] == 100


def test_an_equal_swap_is_not_a_mistake():
    # Worth the same as the flex (9), and less than the RBs.
    lineup = roster(extra=[p("Twin", "RB", "BE", 9)])
    week = team_week({"team_id": 1, "lineup": lineup}, None, SLOTS)
    assert week["should_have_started"] == [] and week["should_have_sat"] == []


def test_a_slot_used_beyond_the_settings_still_counts():
    # The settings say one QB; the team started two (a mid-season change).
    lineup = roster(extra=[p("QB3", "QB", "QB", 12)])
    week = team_week({"team_id": 1, "lineup": lineup}, None, SLOTS)
    assert week["actual_points"] == 112 and week["optimal_points"] == 112


def test_a_loss_the_best_lineup_would_have_won():
    mine = {"team_id": 1, "lineup": roster(extra=[p("WR9", "WR", "BE", 30)])}
    theirs = {"team_id": 2, "lineup": [p("X", "QB", "QB", 110)]}
    week = team_week(mine, theirs, SLOTS)
    assert week["result"] == "L" and week["opponent_points"] == 110
    assert week["optimal_points"] == 121 and week["optimal_would_win"]
    # Scoring more already, a win is never "would have won".
    assert not team_week(theirs, mine, {"QB": 1})["optimal_would_win"]


def test_summaries_and_all_time():
    weeks = [
        {"week": 1, "kind": "regular", "actual_points": 90, "optimal_points": 100, "missed_points": 10,
         "optimal_would_win": True},
        {"week": 2, "kind": "regular", "actual_points": 100, "optimal_points": 100, "missed_points": 0,
         "optimal_would_win": False},
    ]
    s = summarize(weeks)
    assert s == {"games": 2, "actual_points": 190, "optimal_points": 200, "missed_points": 10,
                 "missed_per_game": 5.0, "efficiency": 0.95, "perfect_weeks": 1, "losses_to_lineup": 1}
    assert summarize([])["games"] == 0

    def season(year, name, ws):
        return {"year": year, "teams": [{"owner_id": "o1", "owner_name": "Owner One", "team_name": name,
                                         "logo_url": "", "regular_season": summarize(ws),
                                         "playoffs": summarize([]), "weeks": ws}]}

    owners, worst = aggregate_seasons([season(2023, "Old", weeks), season(2024, "New", weeks[:1])])
    assert len(owners) == 1 and owners[0]["current_team_name"] == "New"
    assert owners[0]["seasons_with_data"] == 2
    assert owners[0]["regular_season"]["games"] == 3 and owners[0]["regular_season"]["missed_points"] == 20
    assert [(w["year"], w["missed_points"]) for w in worst] == [(2023, 10), (2024, 10)]


# --- The loader and endpoints ----------------------------------------------

TEAMS = {"teams": [
    {"team_id": t, "team_name": f"Team {t}", "logo_url": "", "standing": t, "wins": 3, "losses": 0, "ties": 0,
     "owners": [{"id": f"o{t}", "first_name": "Owner", "last_name": str(t)}]}
    for t in (1, 2, 3, 4)
]}


def _box(week):
    """Teams 1 and 2 play; in week 3 (the playoffs) 3 and 4 play a consolation game."""
    def side(tid, bench):
        return {"team_id": tid, "lineup": [p(f"Q{tid}", "QB", "QB", 10 * tid), p(f"B{tid}", "QB", "BE", bench)]}
    games = [{"home": side(1, 25), "away": side(2, 5)}]
    if week == 3:
        games.append({"home": side(3, 0), "away": side(4, 0)})
    return {"matchups": games}


def _wire(monkeypatch, store, fail=()):
    league = NS(settings=NS(reg_season_count=2, position_slot_counts={"QB": 1, "BE": 1, "IR": 0}),
                teams=[NS(outcomes=["W"] * 3)])

    def box_scores(lid, year, week, *a, **k):
        if week in fail:
            raise ConnectionResetError("ESPN hiccup")
        return _box(week)

    def get(lid, year, key, fresh_since=None):
        row = store.get((year, key))
        if row is None or (fresh_since is not None and row["at"] < fresh_since):
            return None
        return row["payload"]

    def put(lid, year, key, payload):
        store[(year, key)] = {"payload": payload, "at": datetime(2025, 1, 1, tzinfo=timezone.utc)}

    monkeypatch.setattr(main.cache, "get", get)
    monkeypatch.setattr(main.cache, "put", put)
    monkeypatch.setattr(loaders, "is_live_season", lambda year: False)
    monkeypatch.setattr(loaders, "last_refresh_point", lambda: datetime(2025, 1, 2, tzinfo=timezone.utc))
    monkeypatch.setattr(loaders, "get_league", lambda *a, **k: league)
    monkeypatch.setattr(loaders, "_get_season_teams", lambda *a, **k: TEAMS)
    monkeypatch.setattr(loaders, "_get_season_matchups", lambda *a, **k: [
        {"week": 3, "round_label": "championship", "team_a_id": 1, "team_b_id": 2},
    ])
    monkeypatch.setattr(loaders, "_get_season_box_scores", box_scores)


def test_a_season(monkeypatch):
    store = {}
    _wire(monkeypatch, store)
    season = loaders._compute_lineups_for_year(1, 2024, None, None)
    assert season["slot_counts"] == {"QB": 1}
    by_id = {t["team_id"]: t for t in season["teams"]}
    one = by_id[1]
    assert [w["kind"] for w in one["weeks"]] == ["regular", "regular", "playoff"]
    # 10 scored, 25 on the bench, every week.
    assert one["regular_season"]["games"] == 2 and one["regular_season"]["missed_points"] == 30
    assert one["regular_season"]["losses_to_lineup"] == 2  # lost 10-20, 25 would have won
    assert one["playoffs"]["games"] == 1
    # Consolation games count in neither total.
    assert [w["kind"] for w in by_id[3]["weeks"]] == ["consolation"]
    assert by_id[3]["regular_season"]["games"] == 0 and by_id[3]["playoffs"]["games"] == 0
    # Most efficient first: team 2 started its best player every week.
    assert season["teams"][0]["team_id"] == 2


def test_a_week_espn_wont_serve_is_reported_and_retried(monkeypatch):
    store = {}
    fail = {2}
    _wire(monkeypatch, store, fail)
    first = loaders._compute_lineups_for_year(1, 2024, None, None)
    assert first["missing_weeks"] == [2]
    fail.clear()
    # Cached before the latest refresh point, so it's built again.
    assert loaders._compute_lineups_for_year(1, 2024, None, None)["missing_weeks"] == []


def test_endpoints(monkeypatch):
    _wire(monkeypatch, {})
    ctx = main.LeagueContext(espn_league_id=1, espn_s2=None, swid=None, display_name="Test League")
    monkeypatch.setattr(loaders, "discover_years", lambda *a, **k: [2018, 2023, 2024])
    main.app.dependency_overrides[main.get_user_league] = lambda: ctx
    try:
        client = TestClient(main.app)
        r = client.get("/api/leagues/1/seasons/2024/lineups")
        assert r.status_code == 200, r.text
        assert len(r.json()["teams"]) == 4
        assert client.get("/api/leagues/1/seasons/2018/lineups").status_code == 400

        r = client.get("/api/leagues/1/lineups/aggregate")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["years"] == [2023, 2024]
        one = next(o for o in body["owners"] if o["owner_id"] == "o1")
        assert one["seasons_with_data"] == 2 and one["regular_season"]["games"] == 4
        assert body["worst_weeks"][0]["owner_id"] == "o1" and body["worst_weeks"][0]["missed_points"] == 15
    finally:
        main.app.dependency_overrides.clear()
