import asyncio
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

import app.demo_analyzer as demo_module
from app.demo_analyzer import (
    DemoExtractedData,
    DemoStore,
    DemoTeamCreate,
    attach_existing_demo_to_team,
    build_demo_analysis,
    build_demo_validation,
    build_team_dashboard,
    build_team_map_demo_summary,
    build_team_demo_summary,
    build_team_objective_demo_summary,
    build_team_player_demo_summary,
    build_team_recommendations,
    build_team_rounds_demo_summary,
    build_team_tactics_demo_summary,
    build_team_scoped_extracted_data,
)


class DemoAnalyzerTests(unittest.TestCase):
    def test_build_demo_analysis_adds_player_and_team_aggregates(self):
        extracted = DemoExtractedData.model_validate(
            {
                "demo_id": "demo-1",
                "match_id": "match-1",
                "map": "de_mirage",
                "teams": ["Alpha", "Bravo"],
                "score": {"Alpha": 13, "Bravo": 9},
                "players": [
                    {
                        "nickname": "Entry",
                        "team": "Alpha",
                        "kills": 24,
                        "deaths": 16,
                        "assists": 4,
                        "adr": 92,
                        "opening_kills": 5,
                        "opening_deaths": 2,
                    },
                    {
                        "nickname": "Support",
                        "team": "Alpha",
                        "kills": 14,
                        "deaths": 12,
                        "assists": 9,
                        "adr": 71,
                        "utility_damage": 220,
                        "enemies_flashed": 11,
                    },
                    {
                        "nickname": "Opponent",
                        "team": "Bravo",
                        "kills": 18,
                        "deaths": 18,
                        "adr": 80,
                    },
                ],
            }
        )

        analysis = build_demo_analysis(extracted)

        self.assertEqual(analysis["demo_id"], "demo-1")
        self.assertEqual(analysis["map"], "de_mirage")
        self.assertEqual(analysis["top_fragger"]["nickname"], "Entry")
        self.assertEqual(analysis["players"][0]["kd"], 1.5)
        self.assertEqual(analysis["players"][0]["opening_success"], 71.43)
        self.assertEqual(analysis["team_summary"][0]["team"], "Alpha")
        self.assertEqual(analysis["team_summary"][0]["kills"], 38)
        self.assertEqual(analysis["team_summary"][0]["avg_adr"], 81.5)

    def test_team_scoped_extracted_data_keeps_only_requested_players(self):
        extracted = DemoExtractedData.model_validate(
            {
                "demo_id": "demo-1",
                "match_id": "match-1",
                "map": "de_anubis",
                "teams": ["Alpha", "Bravo"],
                "score": {"Alpha": 13, "Bravo": 10},
                "normalized_tables": {
                    "rounds": [{"round": 1, "tick": 100, "winner": "T", "player_sides": {"1": "T", "2": "T", "3": "CT"}}],
                    "kills": [
                        {"tick": 90, "round": 1, "attacker_steamid": "1", "user_steamid": "3"},
                        {"tick": 95, "round": 1, "attacker_steamid": "9", "user_steamid": "8"},
                    ],
                    "damages": [
                        {"tick": 70, "round": 1, "attacker_steamid": "2", "user_steamid": "3"},
                    ],
                    "shots": [
                        {"tick": 50, "round": 1, "user_steamid": "1"},
                        {"tick": 51, "round": 1, "user_steamid": "3"},
                    ],
                    "bomb": [{"tick": 80, "round": 1, "user_steamid": "2"}],
                    "grenades": [{"tick": 60, "round": 1, "user_steamid": "3"}],
                },
                "players": [
                    {"nickname": "Entry", "team": "Alpha", "steam_id": "1", "kills": 20, "deaths": 12},
                    {"nickname": "Support", "team": "Alpha", "steam_id": "2", "kills": 12, "deaths": 10},
                    {"nickname": "Opponent", "team": "Bravo", "steam_id": "3", "kills": 25, "deaths": 16},
                ],
            }
        )
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "entry", "normalized_nickname": "entry", "steam_id": None},
                {"nickname": "support", "normalized_nickname": "support", "steam_id": None},
            ],
        }

        scoped, metadata = build_team_scoped_extracted_data(extracted, team)
        analysis = build_demo_analysis(scoped)

        self.assertEqual([player.nickname for player in scoped.players], ["Entry", "Support"])
        self.assertEqual(scoped.teams, ["Alpha"])
        self.assertEqual(scoped.score, {"Alpha": 13})
        self.assertEqual(scoped.rounds[0]["team_side"], "T")
        self.assertEqual(scoped.rounds[0]["team_result"], "win")
        self.assertEqual(scoped.normalized_tables["rounds"][0]["team_result"], "win")
        self.assertEqual(metadata["matched_count"], 2)
        self.assertEqual(analysis["team_summary"][0]["players"], 2)
        self.assertEqual(len(scoped.normalized_tables["kills"]), 1)
        self.assertEqual(len(scoped.normalized_tables["damages"]), 1)
        self.assertEqual(len(scoped.normalized_tables["shots"]), 1)
        self.assertEqual(len(scoped.normalized_tables["bomb"]), 1)
        self.assertEqual(len(scoped.normalized_tables["grenades"]), 0)

    def test_unified_team_store_creates_players_and_updates_steam_ids(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            store = DemoStore(Path(temp_dir) / "demo_analysis.db")
            team = store._create_team_sync(
                DemoTeamCreate(
                    name="My Stack",
                    nicknames=["Entry", "Support", "Entry"],
                )
            )

            self.assertEqual(team["name"], "My Stack")
            self.assertEqual(len(team["players"]), 2)
            self.assertIn("faceit_player_id", team["players"][0])

            store._update_team_player_steam_ids_sync(
                team["team_id"],
                [{"nickname": "Entry", "steam_id": "765"}],
                "demo-1",
            )
            updated_team = store._get_team_sync(team["team_id"])
            entry = next(player for player in updated_team["players"] if player["nickname"] == "Entry")

            self.assertEqual(entry["steam_id"], "765")
            self.assertEqual(entry["first_seen_demo_id"], "demo-1")
            self.assertEqual(entry["last_seen_demo_id"], "demo-1")

    def test_demo_store_finds_duplicates_by_sha_and_deletes_demo(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            temp_path = Path(temp_dir)
            demo_file = temp_path / "demo.dem"
            demo_file.write_bytes(b"demo-bytes")
            store = DemoStore(temp_path / "demo_analysis.db")

            store._upsert_demo_sync(
                "demo-1",
                "demo.dem",
                "parsed",
                str(demo_file),
                "sha-1",
                {
                    "demo_id": "demo-1",
                    "map": "de_mirage",
                    "players": [],
                    "rounds": [],
                    "normalized_tables": {"rounds": [{"round": 1, "tick": 100}]},
                },
                {"demo_id": "demo-1"},
                None,
                None,
            )

            duplicate = store._get_demo_by_sha256_sync("sha-1")
            self.assertEqual(duplicate["demo_id"], "demo-1")

            deleted = store._delete_demo_sync("demo-1")
            self.assertTrue(deleted)
            self.assertIsNone(store._get_demo_sync("demo-1"))
            self.assertFalse(demo_file.exists())
            self.assertEqual(store._get_normalized_tables_sync("demo-1")["rounds"], [])

    def test_duplicate_demo_can_be_attached_to_selected_team(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as temp_dir:
            temp_path = Path(temp_dir)
            demo_file = temp_path / "demo.dem"
            demo_file.write_bytes(b"demo-bytes")
            store = DemoStore(temp_path / "demo_analysis.db")
            original_store = demo_module.demo_store
            demo_module.demo_store = store

            try:
                team = store._create_team_sync(
                    DemoTeamCreate(name="My Stack", nicknames=["Entry", "Support"])
                )
                store._upsert_demo_sync(
                    "demo-1",
                    "demo.dem",
                    "parsed",
                    str(demo_file),
                    "sha-1",
                    {
                        "demo_id": "demo-1",
                        "map": "de_mirage",
                        "players": [
                            {"nickname": "Entry", "steam_id": "1", "kills": 10, "deaths": 8},
                            {"nickname": "Support", "steam_id": "2", "kills": 8, "deaths": 9},
                            {"nickname": "Enemy", "steam_id": "9", "kills": 12, "deaths": 7},
                        ],
                        "rounds": [],
                        "normalized_tables": {
                            "rounds": [{"round": 1, "tick": 100}],
                            "kills": [],
                            "damages": [],
                            "shots": [],
                            "bomb": [],
                            "grenades": [],
                        },
                    },
                    {"demo_id": "demo-1"},
                    None,
                    None,
                )

                duplicate = store._get_demo_by_sha256_sync("sha-1")
                attached = asyncio.run(attach_existing_demo_to_team(duplicate, team["team_id"]))

                self.assertEqual(attached["team_id"], team["team_id"])
                self.assertEqual(len(attached["analysis"]["players"]), 2)
                self.assertEqual(store._list_team_demos_sync(team["team_id"])[0]["demo_id"], "demo-1")
                updated_team = store._get_team_sync(team["team_id"])
                entry = next(player for player in updated_team["players"] if player["nickname"] == "Entry")
                self.assertEqual(entry["steam_id"], "1")
            finally:
                demo_module.demo_store = original_store

    def test_demo_validation_reports_parser_diagnostics_and_missing_players(self):
        demo = {
            "demo_id": "demo-1",
            "status": "parsed",
            "team_id": "team-1",
            "map_name": "de_mirage",
            "extracted": {
                "map": "de_mirage",
                "match_id": "match-1",
                "players": [{"nickname": "Entry"}, {"nickname": "Support"}],
                "normalized_tables": {
                    "rounds": [
                        {"round": 1, "team_side": "T", "side_sample_size": 2},
                        {"round": 2, "team_result": "unknown", "side_sample_size": 0},
                    ],
                    "kills": [{"tick": 100}],
                    "damages": [],
                    "shots": [{"tick": 50}],
                    "bomb": [],
                    "grenades": [],
                },
                "parser_metadata": {
                    "parser": "demoparser2",
                    "event_counts": {"player_death": 1, "weapon_fire": 1},
                    "team_scope": {
                        "team_id": "team-1",
                        "team_name": "My Stack",
                        "requested_players": ["Entry", "Support", "Anchor"],
                        "matched_players": ["Entry", "Support"],
                        "matched_count": 2,
                    },
                },
            },
            "analysis": {},
        }

        validation = build_demo_validation(demo)

        self.assertTrue(validation["is_valid"])
        self.assertEqual(validation["health"], "warning")
        self.assertEqual(validation["event_counts"]["player_death"], 1)
        self.assertEqual(validation["table_counts"]["rounds"], 2)
        self.assertEqual(validation["team_scope"]["missing_players"], ["Anchor"])
        self.assertEqual(validation["side_mapping"]["coverage_percent"], 50)

    def test_team_demo_summary_aggregates_parsed_demos(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": "1"},
                {"nickname": "Support", "steam_id": "2"},
            ],
        }
        extracted = {
            "map": "de_mirage",
            "score": {"Alpha": 13, "Bravo": 10},
            "rounds": [{"round": 1}, {"round": 2}],
            "normalized_tables": {
                "rounds": [{"round": 1}, {"round": 2}],
                "kills": [{"tick": 10}],
                "damages": [{"tick": 11}],
                "shots": [{"tick": 12}],
                "bomb": [],
                "grenades": [{"tick": 13}],
            },
            "parser_metadata": {
                "team_scope": {
                    "matched_players": ["Entry", "Support"],
                    "matched_count": 2,
                    "detected_team_names": ["Alpha"],
                }
            },
        }
        analysis = {
            "map": "de_mirage",
            "score": {"Alpha": 13, "Bravo": 10},
            "rounds_analyzed": 2,
            "team_scope": extracted["parser_metadata"]["team_scope"],
            "players": [
                {
                    "nickname": "Entry",
                    "steam_id": "1",
                    "kills": 20,
                    "deaths": 10,
                    "assists": 4,
                    "kd": 2,
                    "adr": 95,
                    "headshot_percent": 50,
                    "enemies_flashed": 8,
                },
                {
                    "nickname": "Support",
                    "steam_id": "2",
                    "kills": 12,
                    "deaths": 14,
                    "assists": 7,
                    "kd": 0.86,
                    "adr": 72,
                    "headshot_percent": 40,
                    "enemies_flashed": 16,
                },
            ],
        }
        demos = [
            {
                "demo_id": "demo-1",
                "file_name": "demo.dem",
                "created_at": "2026-01-01T00:00:00+00:00",
                "extracted": extracted,
                "analysis": analysis,
            }
        ]

        summary = build_team_demo_summary(team, demos)

        self.assertEqual(summary["demos_analyzed"], 1)
        self.assertEqual(summary["wins"], 1)
        self.assertEqual(summary["winrate"], 100)
        self.assertEqual(summary["total_rounds"], 2)
        self.assertEqual(summary["map_stats"][0]["map"], "de_mirage")
        self.assertEqual(summary["players"][0]["nickname"], "Entry")
        self.assertEqual(summary["data_coverage"]["table_rows"]["grenades"], 1)

    def test_team_player_demo_summary_includes_activity_and_trend(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": "1", "faceit_player_id": None, "faceit_nickname": None},
            ],
        }
        demos = []
        for index in range(6):
            demos.append(
                {
                    "demo_id": f"demo-{index}",
                    "file_name": f"demo-{index}.dem",
                    "created_at": f"2026-01-0{index + 1}T00:00:00+00:00",
                    "extracted": {
                        "map": "de_mirage" if index < 5 else "de_anubis",
                        "normalized_tables": {
                            "shots": [{"user_steamid": "1"} for _ in range(10 + index)],
                            "grenades": [{"user_steamid": "1"} for _ in range(2)],
                            "bomb": [{"user_steamid": "1", "event_type": "planted"}],
                        },
                    },
                    "analysis": {
                        "map": "de_mirage" if index < 5 else "de_anubis",
                        "players": [
                            {
                                "nickname": "Entry",
                                "steam_id": "1",
                                "kills": 10 + index,
                                "deaths": 5,
                                "assists": 2,
                                "kd": round((10 + index) / 5, 2),
                                "adr": 70 + index,
                                "headshot_percent": 40,
                                "enemies_flashed": 3,
                            }
                        ],
                    },
                }
            )

        summary = build_team_player_demo_summary(team, demos)
        player = summary["players"][0]

        self.assertEqual(player["nickname"], "Entry")
        self.assertEqual(player["demos_played"], 6)
        self.assertEqual(player["shots_fired"], 75)
        self.assertEqual(player["grenades_thrown"], 12)
        self.assertEqual(player["bomb_plants"], 6)
        self.assertEqual(player["maps_played"], 2)
        self.assertEqual(player["best_map"]["map"], "de_anubis")
        self.assertIsNotNone(player["trend"]["delta"]["avg_adr"])

    def test_team_player_demo_summary_merges_renamed_players_by_steam_id(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Up2Moon", "steam_id": "765", "faceit_player_id": None, "faceit_nickname": None},
            ],
        }
        demos = [
            {
                "demo_id": "demo-1",
                "file_name": "old.dem",
                "created_at": "2026-01-01T00:00:00+00:00",
                "extracted": {
                    "map": "de_anubis",
                    "normalized_tables": {
                        "shots": [{"user_steamid": "765"}],
                        "grenades": [{"user_steamid": "765"}],
                        "bomb": [{"user_steamid": "765", "event_type": "planted"}],
                    },
                },
                "analysis": {
                    "map": "de_anubis",
                    "players": [
                        {
                            "nickname": "Up2Moon",
                            "steam_id": "765",
                            "kills": 12,
                            "deaths": 8,
                            "assists": 3,
                            "kd": 1.5,
                            "adr": 111,
                            "headshot_percent": 44,
                            "enemies_flashed": 5,
                        }
                    ],
                },
            },
            {
                "demo_id": "demo-2",
                "file_name": "renamed.dem",
                "created_at": "2026-01-02T00:00:00+00:00",
                "extracted": {
                    "map": "de_anubis",
                    "normalized_tables": {
                        "shots": [{"user_steamid": "765"}],
                        "grenades": [{"user_steamid": "765"}],
                        "bomb": [{"user_steamid": "765", "event_type": "defused"}],
                    },
                },
                "analysis": {
                    "map": "de_anubis",
                    "players": [
                        {
                            "nickname": "aBy_=",
                            "steam_id": "765",
                            "kills": 14,
                            "deaths": 10,
                            "assists": 4,
                            "kd": 1.4,
                            "adr": 120,
                            "headshot_percent": 48,
                            "enemies_flashed": 7,
                        }
                    ],
                },
            },
        ]

        summary = build_team_player_demo_summary(team, demos)

        self.assertEqual(len(summary["players"]), 1)
        player = summary["players"][0]
        self.assertEqual(player["nickname"], "Up2Moon")
        self.assertEqual(player["steam_id"], "765")
        self.assertEqual(player["demos_played"], 2)
        self.assertEqual(player["kills"], 26)
        self.assertEqual(player["shots_fired"], 2)
        self.assertEqual(player["grenades_thrown"], 2)
        self.assertEqual(player["bomb_plants"], 1)
        self.assertEqual(player["bomb_defuses"], 1)

    def test_team_map_demo_summary_builds_map_pool_rows(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": None},
                {"nickname": "Support", "steam_id": None},
            ],
        }
        demos = [
            {
                "demo_id": "demo-1",
                "file_name": "demo-1.dem",
                "created_at": "2026-01-01T00:00:00+00:00",
                "extracted": {
                    "map": "de_mirage",
                    "score": {"Alpha": 13, "Bravo": 8},
                    "rounds": [{"round": index} for index in range(1, 22)],
                    "normalized_tables": {
                        "shots": [{"user_steamid": "1"} for _ in range(20)],
                        "grenades": [{"user_steamid": "1"} for _ in range(10)],
                        "bomb": [
                            {"user_steamid": "1", "event_type": "planted"},
                            {"user_steamid": "2", "event_type": "defused"},
                        ],
                    },
                    "parser_metadata": {
                        "team_scope": {"detected_team_names": ["Alpha"]},
                    },
                },
                "analysis": {
                    "map": "de_mirage",
                    "score": {"Alpha": 13, "Bravo": 8},
                    "rounds_analyzed": 21,
                    "team_scope": {"detected_team_names": ["Alpha"]},
                    "players": [
                        {"nickname": "Entry", "steam_id": "1", "kills": 24, "deaths": 12, "assists": 4, "kd": 2, "adr": 100, "headshot_percent": 50, "enemies_flashed": 8},
                        {"nickname": "Support", "steam_id": "2", "kills": 10, "deaths": 14, "assists": 8, "kd": 0.71, "adr": 65, "headshot_percent": 35, "enemies_flashed": 20},
                    ],
                },
            }
        ]

        summary = build_team_map_demo_summary(team, demos)
        map_row = summary["maps"][0]

        self.assertEqual(map_row["map"], "de_mirage")
        self.assertEqual(map_row["sample_quality"], "low_sample")
        self.assertEqual(map_row["winrate"], 100)
        self.assertEqual(map_row["utility_per_round"], 0.48)
        self.assertEqual(map_row["bomb_plants"], 1)
        self.assertEqual(map_row["bomb_defuses"], 1)
        self.assertEqual(map_row["best_player"]["nickname"], "Entry")
        self.assertEqual(map_row["weakest_player"]["nickname"], "Support")

    def test_team_tactics_demo_summary_counts_openings_and_trades(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": "1"},
                {"nickname": "Support", "steam_id": "2"},
            ],
        }
        demos = [
            {
                "demo_id": "demo-1",
                "file_name": "demo-1.dem",
                "created_at": "2026-01-01T00:00:00+00:00",
                "extracted": {
                    "map": "de_mirage",
                    "normalized_tables": {
                        "rounds": [
                            {"round": 1, "tick": 1000, "winner": "T", "team_side": "T", "team_result": "win", "opponent_side": "CT"},
                            {"round": 2, "tick": 2000, "winner": "CT", "team_side": "T", "team_result": "loss", "opponent_side": "CT"},
                        ],
                        "kills": [
                            {
                                "round": 1,
                                "tick": 100,
                                "attacker_steamid": "1",
                                "attacker_name": "Entry",
                                "user_steamid": "9",
                                "user_name": "Enemy",
                            },
                            {
                                "round": 2,
                                "tick": 1100,
                                "attacker_steamid": "8",
                                "attacker_name": "Enemy2",
                                "user_steamid": "1",
                                "user_name": "Entry",
                            },
                            {
                                "round": 2,
                                "tick": 1200,
                                "attacker_steamid": "2",
                                "attacker_name": "Support",
                                "user_steamid": "8",
                                "user_name": "Enemy2",
                            },
                        ],
                    },
                },
                "analysis": {
                    "map": "de_mirage",
                    "players": [
                        {"nickname": "Entry", "steam_id": "1"},
                        {"nickname": "Support", "steam_id": "2"},
                    ],
                },
            }
        ]

        summary = build_team_tactics_demo_summary(team, demos, trade_window_ticks=320)

        self.assertEqual(summary["team"]["opening_kills"], 1)
        self.assertEqual(summary["team"]["opening_deaths"], 1)
        self.assertEqual(summary["team"]["opening_success"], 50)
        self.assertEqual(summary["team"]["trade_kills"], 1)
        self.assertEqual(summary["team"]["traded_deaths"], 1)
        self.assertEqual(summary["team"]["untraded_deaths"], 0)
        self.assertEqual(summary["team"]["avg_time_to_trade_ticks"], 100)
        support = next(player for player in summary["players"] if player["nickname"] == "Support")
        entry = next(player for player in summary["players"] if player["nickname"] == "Entry")
        self.assertEqual(support["trade_kills"], 1)
        self.assertEqual(entry["traded_deaths"], 1)

    def test_team_rounds_demo_summary_tags_and_filters_rounds(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": "1"},
                {"nickname": "Support", "steam_id": "2"},
            ],
        }
        demos = [
            {
                "demo_id": "demo-1",
                "file_name": "demo-1.dem",
                "created_at": "2026-01-01T00:00:00+00:00",
                "extracted": {
                    "map": "de_mirage",
                    "normalized_tables": {
                        "rounds": [
                            {"round": 1, "tick": 1000, "winner": "T", "team_side": "T", "team_result": "win", "opponent_side": "CT"},
                            {"round": 2, "tick": 2000, "winner": "CT", "team_side": "T", "team_result": "loss", "opponent_side": "CT"},
                        ],
                        "kills": [
                            {
                                "round": 1,
                                "tick": 100,
                                "attacker_steamid": "1",
                                "attacker_name": "Entry",
                                "user_steamid": "9",
                                "user_name": "Enemy",
                                "weapon": "ak47",
                            },
                            {
                                "round": 2,
                                "tick": 1100,
                                "attacker_steamid": "8",
                                "attacker_name": "Enemy2",
                                "user_steamid": "1",
                                "user_name": "Entry",
                                "weapon": "m4a1",
                            },
                            {
                                "round": 2,
                                "tick": 1200,
                                "attacker_steamid": "2",
                                "attacker_name": "Support",
                                "user_steamid": "8",
                                "user_name": "Enemy2",
                                "weapon": "ak47",
                            },
                        ],
                        "bomb": [
                            {"round": 1, "tick": 700, "event_type": "planted", "site": "A", "user_name": "Entry"},
                            {"round": 2, "tick": 1900, "event_type": "defused", "site": "B", "user_name": "Support"},
                        ],
                    },
                },
                "analysis": {
                    "map": "de_mirage",
                    "players": [
                        {"nickname": "Entry", "steam_id": "1"},
                        {"nickname": "Support", "steam_id": "2"},
                    ],
                },
            }
        ]

        summary = build_team_rounds_demo_summary(team, demos)
        trade_rounds = build_team_rounds_demo_summary(team, demos, tag_filter="trade_kill")
        entry_rounds = build_team_rounds_demo_summary(team, demos, player_filter="Entry")

        self.assertEqual(summary["rounds_matched"], 2)
        self.assertEqual(summary["tag_counts"]["opening_kill"], 1)
        self.assertEqual(summary["tag_counts"]["opening_death"], 1)
        self.assertEqual(summary["tag_counts"]["trade_kill"], 1)
        self.assertEqual(summary["tag_counts"]["traded_death"], 1)
        self.assertEqual(summary["tag_counts"]["bomb_planted"], 1)
        self.assertEqual(summary["tag_counts"]["bomb_planted_won"], 1)
        self.assertNotIn("lost_after_opening_kill", summary["tag_counts"])
        self.assertEqual(trade_rounds["rounds_matched"], 1)
        self.assertEqual(trade_rounds["rounds"][0]["round"], 2)
        self.assertEqual(trade_rounds["rounds"][0]["team_side"], "T")
        self.assertEqual(trade_rounds["rounds"][0]["team_result"], "loss")
        self.assertEqual(entry_rounds["rounds_matched"], 2)

    def test_team_objective_demo_summary_counts_postplants_and_retakes(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": None},
                {"nickname": "Support", "steam_id": None},
            ],
        }
        demos = [
            {
                "demo_id": "demo-1",
                "file_name": "demo-1.dem",
                "created_at": "2026-01-01T00:00:00+00:00",
                "extracted": {
                    "map": "de_mirage",
                    "normalized_tables": {
                        "rounds": [
                            {"round": 1, "team_side": "T", "team_result": "win"},
                            {"round": 2, "team_side": "T", "team_result": "loss"},
                            {"round": 3, "team_side": "CT", "team_result": "win"},
                            {"round": 4, "team_side": "CT", "team_result": "loss"},
                        ],
                        "bomb": [
                            {"round": 1, "tick": 100, "event_type": "planted", "site": "A", "user_name": "Entry"},
                            {"round": 2, "tick": 200, "event_type": "planted", "site": "B", "user_name": "Entry"},
                            {"round": 2, "tick": 250, "event_type": "defused", "site": "B", "user_name": "Enemy"},
                            {"round": 3, "tick": 300, "event_type": "planted", "site": "A", "user_name": "Enemy"},
                            {"round": 3, "tick": 350, "event_type": "defused", "site": "A", "user_name": "Support"},
                            {"round": 4, "tick": 400, "event_type": "planted", "site": "B", "user_name": "Enemy"},
                        ],
                    },
                },
                "analysis": {"map": "de_mirage"},
            }
        ]

        summary = build_team_objective_demo_summary(team, demos)
        rounds = build_team_rounds_demo_summary(team, demos)

        self.assertEqual(summary["team"]["plants_as_t"], 2)
        self.assertEqual(summary["team"]["plants_won"], 1)
        self.assertEqual(summary["team"]["plants_lost"], 1)
        self.assertEqual(summary["team"]["postplant_conversion"], 50)
        self.assertEqual(summary["team"]["retake_attempts"], 2)
        self.assertEqual(summary["team"]["retake_wins"], 1)
        self.assertEqual(summary["team"]["retake_losses"], 1)
        self.assertEqual(summary["team"]["retake_success"], 50)
        self.assertEqual(summary["team"]["bomb_defused_against"], 1)
        self.assertEqual(summary["players"][0]["nickname"], "Entry")
        self.assertIn("postplant_won", rounds["tag_counts"])
        self.assertIn("postplant_lost", rounds["tag_counts"])
        self.assertIn("retake_won", rounds["tag_counts"])
        self.assertIn("retake_lost", rounds["tag_counts"])
        self.assertIn("bomb_defused_against", rounds["tag_counts"])

    def test_team_recommendations_flags_coaching_patterns(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": "1"},
                {"nickname": "Support", "steam_id": "2"},
            ],
        }
        demos = []
        for index in range(3):
            demos.append(
                {
                    "demo_id": f"demo-{index + 1}",
                    "file_name": f"demo-{index + 1}.dem",
                    "created_at": f"2026-01-0{index + 1}T00:00:00+00:00",
                    "extracted": {
                        "map": "de_mirage",
                        "score": {"Alpha": 6, "Bravo": 13},
                        "normalized_tables": {
                            "rounds": [
                                {"round": 1, "team_side": "T", "team_result": "loss"},
                                {"round": 2, "team_side": "CT", "team_result": "loss"},
                            ],
                            "kills": [
                                {
                                    "round": 1,
                                    "tick": 100,
                                    "attacker_steamid": "9",
                                    "attacker_name": "Enemy",
                                    "user_steamid": "1",
                                    "user_name": "Entry",
                                }
                            ],
                            "bomb": [
                                {"round": 1, "tick": 500, "event_type": "planted", "site": "A", "user_name": "Support"},
                                {"round": 1, "tick": 700, "event_type": "defused", "site": "A", "user_name": "Enemy"},
                                {"round": 2, "tick": 500, "event_type": "planted", "site": "B", "user_name": "Enemy"},
                            ],
                        },
                        "parser_metadata": {
                            "team_scope": {"detected_team_names": ["Alpha"]},
                        },
                    },
                    "analysis": {
                        "map": "de_mirage",
                        "score": {"Alpha": 6, "Bravo": 13},
                        "rounds_analyzed": 2,
                        "team_scope": {"detected_team_names": ["Alpha"]},
                        "players": [
                            {"nickname": "Entry", "steam_id": "1", "kills": 4, "deaths": 7, "assists": 1, "kd": 0.57, "adr": 52},
                            {"nickname": "Support", "steam_id": "2", "kills": 5, "deaths": 6, "assists": 2, "kd": 0.83, "adr": 61},
                        ],
                    },
                }
            )

        payload = build_team_recommendations(team, demos)
        recommendation_ids = {item["id"] for item in payload["recommendations"]}

        self.assertIn("team-low-trade-rate", recommendation_ids)
        self.assertIn("team-low-postplant-conversion", recommendation_ids)
        self.assertIn("team-low-retake-success", recommendation_ids)
        self.assertIn("player-isolated-deaths-entry", recommendation_ids)
        self.assertIn("map-weak-openings-de_mirage", recommendation_ids)
        self.assertEqual(payload["recommendations"][0]["severity"], "high")

    def test_team_dashboard_combines_summaries_quality_and_problem_rounds(self):
        team = {
            "team_id": "team-1",
            "name": "My Stack",
            "players": [
                {"nickname": "Entry", "steam_id": "1"},
                {"nickname": "Support", "steam_id": "2"},
                {"nickname": "Anchor", "steam_id": None},
            ],
        }
        demos = [
            {
                "demo_id": "demo-1",
                "file_name": "demo-1.dem",
                "status": "parsed",
                "created_at": "2026-01-01T00:00:00+00:00",
                "extracted": {
                    "map": "de_mirage",
                    "score": {"Alpha": 11, "Bravo": 13},
                    "players": [
                        {"nickname": "Entry", "team": "Alpha", "steam_id": "1"},
                        {"nickname": "Support", "team": "Alpha", "steam_id": "2"},
                    ],
                    "normalized_tables": {
                        "rounds": [
                            {"round": 1, "tick": 1000, "winner": "CT", "team_side": "T", "team_result": "loss"},
                            {"round": 2, "tick": 2000, "winner": "CT", "team_side": "T", "team_result": "loss"},
                        ],
                        "kills": [
                            {
                                "round": 1,
                                "tick": 100,
                                "attacker_steamid": "1",
                                "attacker_name": "Entry",
                                "user_steamid": "9",
                                "user_name": "Enemy",
                            },
                            {
                                "round": 2,
                                "tick": 1100,
                                "attacker_steamid": "8",
                                "attacker_name": "Enemy2",
                                "user_steamid": "1",
                                "user_name": "Entry",
                            },
                        ],
                        "damages": [],
                        "shots": [{"round": 1, "tick": 50, "user_steamid": "1"}],
                        "bomb": [
                            {"round": 2, "tick": 1700, "event_type": "planted", "site": "A", "user_name": "Support"},
                            {"round": 2, "tick": 1900, "event_type": "defused", "site": "A", "user_name": "Enemy2"},
                        ],
                        "grenades": [],
                    },
                    "parser_metadata": {
                        "parser": "demoparser2",
                        "event_counts": {"player_death": 2, "weapon_fire": 1},
                        "team_scope": {
                            "team_id": "team-1",
                            "team_name": "My Stack",
                            "requested_players": ["Entry", "Support", "Anchor"],
                            "matched_players": ["Entry", "Support"],
                            "matched_count": 2,
                            "detected_team_names": ["Alpha"],
                        },
                    },
                },
                "analysis": {
                    "map": "de_mirage",
                    "score": {"Alpha": 11, "Bravo": 13},
                    "rounds_analyzed": 2,
                    "team_scope": {
                        "team_id": "team-1",
                        "team_name": "My Stack",
                        "requested_players": ["Entry", "Support", "Anchor"],
                        "matched_players": ["Entry", "Support"],
                        "matched_count": 2,
                        "detected_team_names": ["Alpha"],
                    },
                    "players": [
                        {"nickname": "Entry", "steam_id": "1", "kills": 14, "deaths": 16, "assists": 2, "kd": 0.88, "adr": 74},
                        {"nickname": "Support", "steam_id": "2", "kills": 10, "deaths": 14, "assists": 6, "kd": 0.71, "adr": 68},
                    ],
                },
            }
        ]

        dashboard = build_team_dashboard(team, demos, problem_rounds_limit=5)

        self.assertEqual(dashboard["team_id"], "team-1")
        self.assertIn("demo_summary", dashboard)
        self.assertIn("players_summary", dashboard)
        self.assertIn("maps_summary", dashboard)
        self.assertIn("tactics_summary", dashboard)
        self.assertIn("objective_summary", dashboard)
        self.assertEqual(dashboard["rounds_summary"]["rounds_matched"], 2)
        self.assertEqual(dashboard["data_quality"]["demos_checked"], 1)
        self.assertEqual(dashboard["data_quality"]["health_counts"]["warning"], 1)
        self.assertEqual(dashboard["data_quality"]["demos"][0]["missing_players"], ["Anchor"])
        self.assertTrue(dashboard["recent_problem_rounds"])
        self.assertIn("postplant_lost", dashboard["recent_problem_rounds"][0]["problem_tags"])
        self.assertTrue(dashboard["top_recommendations"])
        self.assertEqual(dashboard["top_recommendations"][0]["id"], "map-low-sample-de_mirage")


if __name__ == "__main__":
    unittest.main()
