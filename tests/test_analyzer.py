import unittest

from app.analyzer import (
    _assign_team_relative_roles,
    _player_contribution_role_scores,
    build_action_plan,
    build_advanced_summary,
    build_map_insights,
    build_player_insights,
    build_team_insights,
    format_ratio_as_percent,
    is_valid_map_name,
    summarize_recent_matches,
)
from app.main import _increment_roster_debug_count, _initial_roster_debug_counts


class AnalyzerTests(unittest.TestCase):
    def test_roster_debug_counts_initialize_zero_to_five_requested_players(self):
        counts = _initial_roster_debug_counts(2)

        for requested_count in range(0, 6):
            self.assertEqual(counts[f"matches_with_{requested_count}_requested_players"], 0)

        self.assertEqual(counts["matches_with_1_requested_player"], 0)
        self.assertEqual(counts["total_anchor_matches_checked"], 2)

    def test_roster_debug_counts_safely_increment_one_and_two_player_matches(self):
        counts = {}

        _increment_roster_debug_count(counts, 1)
        _increment_roster_debug_count(counts, 2)
        _increment_roster_debug_count(counts, 2)

        self.assertEqual(counts["matches_with_1_requested_players"], 1)
        self.assertEqual(counts["matches_with_1_requested_player"], 1)
        self.assertEqual(counts["matches_with_2_requested_players"], 2)

    def test_personal_summary_response_shape(self):
        player = {
            "player_id": "player-1",
            "nickname": "TestPlayer",
            "games": {
                "cs2": {
                    "faceit_elo": 2100,
                    "region": "EU",
                }
            },
        }
        match_history = {
            "items": [
                {
                    "match_id": "match-1",
                    "finished_at": 1700000000,
                    "game_mode": "5v5",
                    "faceit_url": {"en": "https://www.faceit.com/en/cs2/room/match-1"},
                    "results": {
                        "winner": "faction1",
                        "score": {"faction1": 13, "faction2": 9},
                    },
                    "teams": {
                        "faction1": {
                            "players": [
                                {
                                    "player_id": "player-1",
                                    "nickname": "TestPlayer",
                                }
                            ]
                        }
                    },
                }
            ]
        }
        match_stats_by_id = {
            "match-1": {
                "rounds": [
                    {
                        "round_stats": {"Map": "de_mirage"},
                        "teams": [
                            {
                                "team_id": "faction1",
                                "players": [
                                    {
                                        "player_id": "player-1",
                                        "nickname": "TestPlayer",
                                        "player_stats": {
                                            "Kills": "22",
                                            "Deaths": "14",
                                            "Assists": "5",
                                            "K/D Ratio": "1.57",
                                            "K/R Ratio": "0.88",
                                            "ADR": "91.4",
                                            "Headshots %": "50",
                                        },
                                    }
                                ],
                            }
                        ],
                    }
                ]
            }
        }

        summary = summarize_recent_matches(player, match_history, match_stats_by_id)

        self.assertEqual(summary["nickname"], "TestPlayer")
        self.assertEqual(summary["player_id"], "player-1")
        self.assertEqual(summary["faceit_elo"], 2100)
        self.assertIsNone(summary["skill_level"])
        self.assertEqual(summary["region"], "EU")
        self.assertEqual(summary["matches_analyzed"], 1)
        self.assertEqual(summary["wins"], 1)
        self.assertEqual(summary["losses"], 0)
        self.assertEqual(summary["winrate"], 100)
        self.assertEqual(summary["current_streak"], {"type": "win", "count": 1})
        self.assertEqual(summary["avg_kills"], 22)
        self.assertEqual(summary["avg_deaths"], 14)
        self.assertEqual(summary["avg_assists"], 5)
        self.assertEqual(summary["avg_kd"], 1.57)
        self.assertEqual(summary["avg_hs_percent"], 50)
        self.assertEqual(summary["avg_kr_ratio"], 0.88)
        self.assertEqual(summary["avg_adr"], 91.4)
        self.assertEqual(summary["map_stats"][0]["map"], "de_mirage")
        self.assertEqual(summary["map_stats"][0]["avg_adr"], 91.4)
        self.assertNotIn("elo_before", summary["recent_matches"][0])
        self.assertNotIn("elo_after", summary["recent_matches"][0])
        self.assertNotIn("elo_change", summary["recent_matches"][0])
        self.assertEqual(
            summary["recent_matches"][0]["faceit_url"],
            "https://www.faceit.com/en/cs2/room/match-1",
        )

    def test_missing_match_stats_return_nulls(self):
        player = {
            "player_id": "player-1",
            "nickname": "TestPlayer",
            "games": {"cs2": {}},
        }
        match_history = {
            "items": [
                {
                    "match_id": "match-1",
                    "results": {},
                    "teams": {},
                }
            ]
        }

        summary = summarize_recent_matches(player, match_history, {})
        recent_match = summary["recent_matches"][0]

        self.assertIsNone(summary["faceit_elo"])
        self.assertIsNone(summary["region"])
        self.assertIsNone(summary["winrate"])
        self.assertIsNone(summary["avg_kills"])
        self.assertIsNone(summary["avg_adr"])
        self.assertIsNone(recent_match["kills"])
        self.assertIsNone(recent_match["kd"])
        self.assertEqual(recent_match["faceit_url"], "https://www.faceit.com/en/cs2/room/match-1")

    def test_faceit_url_uses_english_room_url(self):
        player = {
            "player_id": "player-1",
            "nickname": "TestPlayer",
            "games": {"cs2": {}},
        }
        match_history = {
            "items": [
                {
                    "match_id": "match-1",
                    "faceit_url": "https://www.faceit.com/{lang}/cs2/room/match-1",
                    "results": {},
                    "teams": {},
                },
                {
                    "match_id": "match-2",
                    "faceit_url": {"ua": "https://www.faceit.com/ua/cs2/room/match-2"},
                    "results": {},
                    "teams": {},
                },
            ]
        }

        summary = summarize_recent_matches(player, match_history, {})

        self.assertEqual(
            summary["recent_matches"][0]["faceit_url"],
            "https://www.faceit.com/en/cs2/room/match-1",
        )
        self.assertEqual(
            summary["recent_matches"][1]["faceit_url"],
            "https://www.faceit.com/en/cs2/room/match-2",
        )

    def test_invalid_maps_are_excluded_from_map_stats_only(self):
        player = {
            "player_id": "player-1",
            "nickname": "TestPlayer",
            "games": {"cs2": {}},
        }
        match_history = {
            "items": [
                {
                    "match_id": "match-1",
                    "game_mode": "5v5",
                    "results": {"winner": "faction1"},
                    "teams": {
                        "faction1": {
                            "players": [{"player_id": "player-1", "nickname": "TestPlayer"}]
                        }
                    },
                },
                {
                    "match_id": "match-2",
                    "results": {"winner": "faction2"},
                    "teams": {
                        "faction1": {
                            "players": [{"player_id": "player-1", "nickname": "TestPlayer"}]
                        }
                    },
                },
            ]
        }
        match_stats_by_id = {
            "match-2": {
                "rounds": [
                    {
                        "round_stats": {"Map": "de_inferno"},
                        "teams": [{"players": [{"player_id": "player-1", "player_stats": {}}]}],
                    }
                ]
            }
        }

        summary = summarize_recent_matches(player, match_history, match_stats_by_id)

        self.assertTrue(is_valid_map_name("de_mirage"))
        self.assertTrue(is_valid_map_name("DE_INFERNO"))
        self.assertFalse(is_valid_map_name("5v5"))
        self.assertFalse(is_valid_map_name(""))
        self.assertFalse(is_valid_map_name(None))
        self.assertEqual(summary["matches_analyzed"], 2)
        self.assertEqual(summary["wins"], 1)
        self.assertEqual(summary["losses"], 1)
        self.assertEqual([item["map"] for item in summary["map_stats"]], ["de_inferno"])

    def test_advanced_summary_extracts_performance_stats(self):
        player = {
            "player_id": "player-1",
            "nickname": "TestPlayer",
            "games": {"cs2": {"faceit_elo": 2050, "skill_level": 8}},
        }
        match_history = {
            "items": [
                {
                    "match_id": "match-1",
                    "finished_at": 1700000000,
                    "results": {"winner": "faction1"},
                    "teams": {
                        "faction1": {
                            "players": [{"player_id": "player-1", "nickname": "TestPlayer"}]
                        }
                    },
                },
            ]
        }
        match_stats_by_id = {
            "match-1": {
                "rounds": [
                    {
                        "round_stats": {"Map": "de_mirage"},
                        "teams": [
                            {
                                "players": [
                                    {
                                        "player_id": "player-1",
                                        "player_stats": {
                                            "Kills": "21",
                                            "Deaths": "12",
                                            "ADR": "92",
                                            "Match Entry Rate": "28",
                                            "Match Entry Success Rate": "64",
                                            "First Kills": "5",
                                            "Flash Success Rate per Match": "45",
                                            "Enemies Flashed": "8",
                                            "Utility Damage": "180",
                                            "Utility Damage per Round in a Match": "12.5",
                                            "Utility Usage per Round": "1.1",
                                            "Sniper Kills": "4",
                                            "Clutch Kills": "2",
                                            "MVPs": "3",
                                            "Pistol Kills": "4",
                                            "Match 1v1 Win Rate": "50.5%",
                                            "Match 1v2 Win Rate": "25.5%",
                                        },
                                    }
                                ]
                            }
                        ],
                    }
                ]
            },
        }

        summary = build_advanced_summary(player, match_history, match_stats_by_id)

        self.assertEqual(summary["skill_level"], 8)
        self.assertEqual(summary["avg_entry_rate"], 28)
        self.assertEqual(summary["avg_entry_success_rate"], 64)
        self.assertEqual(summary["avg_first_kills"], 5)
        self.assertEqual(summary["avg_flash_success_rate"], 45)
        self.assertEqual(summary["avg_utility_damage"], 180)
        self.assertEqual(summary["avg_utility_damage_per_round"], 12.5)
        self.assertEqual(summary["avg_utility_usage_per_round"], 1.1)
        self.assertEqual(summary["avg_enemies_flashed"], 8)
        self.assertEqual(summary["avg_clutch_kills"], 2)
        self.assertEqual(summary["avg_sniper_kills"], 4)
        self.assertEqual(summary["avg_mvp_count"], 3)
        self.assertEqual(summary["avg_pistol_kills"], 4)
        self.assertEqual(summary["avg_1v1_win_rate"], 50.5)
        self.assertEqual(summary["avg_1v2_win_rate"], 25.5)
        self.assertEqual(summary["advanced_recent_matches"][0]["one_v_one_win_rate"], 50.5)
        self.assertEqual(summary["advanced_recent_matches"][0]["one_v_two_win_rate"], 25.5)
        self.assertIn(summary["estimated_role"], ["entry fragger", "support", "awper", "lurker", "hybrid"])
        self.assertEqual(set(summary["role_scores"]), {"entry", "support", "awper", "lurker", "hybrid"})
        self.assertIsNotNone(summary["role_confidence"])
        self.assertIn("strong entry success", summary["strengths"])

    def test_team_relative_roles_cap_awpers(self):
        players = [
            {"nickname": "Primary", "avg_sniper_kills": 8, "avg_kd": 1.2, "avg_adr": 82, "avg_entry_rate": 18},
            {"nickname": "Second", "avg_sniper_kills": 6, "avg_kd": 1.1, "avg_adr": 78, "avg_entry_rate": 20},
            {"nickname": "Third", "avg_sniper_kills": 5.5, "avg_kd": 1.05, "avg_adr": 76, "avg_entry_rate": 22},
            {"nickname": "Entry", "avg_entry_rate": 34, "avg_entry_success_rate": 58, "avg_first_kills": 4},
            {"nickname": "Support", "avg_flash_success_rate": 52, "avg_enemies_flashed": 9, "avg_utility_damage": 140, "avg_assists": 6},
        ]
        for player in players:
            player["role_scores"] = _player_contribution_role_scores(player)

        _assign_team_relative_roles(players)
        awpers = [player for player in players if player["estimated_role"] == "awper"]

        self.assertEqual([player["nickname"] for player in awpers], ["Primary"])
        self.assertNotEqual(players[1]["estimated_role"], "awper")
        self.assertNotEqual(players[2]["estimated_role"], "awper")
        self.assertTrue(all("role_confidence" in player for player in players))

    def test_low_awp_scores_do_not_create_primary_awper(self):
        players = [
            {"nickname": "Occasional1", "avg_sniper_kills": 2, "avg_entry_rate": 16, "avg_kd": 1.1},
            {"nickname": "Occasional2", "avg_sniper_kills": 2.5, "avg_entry_rate": 18, "avg_kd": 1.0},
            {"nickname": "Support", "avg_flash_success_rate": 55, "avg_enemies_flashed": 10, "avg_assists": 7},
        ]
        for player in players:
            player["role_scores"] = _player_contribution_role_scores(player)

        _assign_team_relative_roles(players)

        self.assertFalse(any(player["estimated_role"] == "awper" for player in players))

    def test_role_scoring_handles_missing_stats(self):
        player = {"nickname": "Sparse"}
        player["role_scores"] = _player_contribution_role_scores(player)

        _assign_team_relative_roles([player])

        self.assertEqual(player["estimated_role"], "hybrid")
        self.assertEqual(set(player["role_scores"]), {"entry", "support", "awper", "lurker", "hybrid"})

    def test_player_insights_use_actual_statistics(self):
        advanced_summary = {
            "nickname": "TestPlayer",
            "player_id": "player-1",
            "matches_analyzed": 8,
            "winrate": 50,
            "avg_adr": 76,
            "avg_entry_success_rate": 38,
            "avg_utility_damage_per_round": 10,
            "avg_flash_success_rate": 30,
            "avg_1v1_win_rate": 20,
            "avg_1v2_win_rate": 25,
            "estimated_role": "support",
            "role_scores": {
                "entry fragger": 35,
                "support": 70,
                "awper": 20,
                "lurker": 30,
            },
            "strengths": [],
            "weaknesses": [],
            "map_stats": [
                {
                    "map": "de_inferno",
                    "matches": 4,
                    "wins": 3,
                    "losses": 1,
                    "winrate": 75,
                    "avg_kd": 1.3,
                    "avg_hs_percent": 48,
                },
                {
                    "map": "de_mirage",
                    "matches": 4,
                    "wins": 1,
                    "losses": 3,
                    "winrate": 25,
                    "avg_kd": 0.8,
                    "avg_hs_percent": 42,
                },
            ],
            "recent_matches": [
                {"match_id": "8", "date": "2024-01-08T00:00:00+00:00", "result": "loss", "map": "de_mirage", "kd": 0.7, "adr": 65},
                {"match_id": "7", "date": "2024-01-07T00:00:00+00:00", "result": "loss", "map": "de_mirage", "kd": 0.8, "adr": 68},
                {"match_id": "6", "date": "2024-01-06T00:00:00+00:00", "result": "loss", "map": "de_mirage", "kd": 0.9, "adr": 70},
                {"match_id": "5", "date": "2024-01-05T00:00:00+00:00", "result": "win", "map": "de_inferno", "kd": 1.2, "adr": 75},
                {"match_id": "4", "date": "2024-01-04T00:00:00+00:00", "result": "win", "map": "de_inferno", "kd": 1.3, "adr": 82},
                {"match_id": "3", "date": "2024-01-03T00:00:00+00:00", "result": "win", "map": "de_inferno", "kd": 1.4, "adr": 88},
                {"match_id": "2", "date": "2024-01-02T00:00:00+00:00", "result": "loss", "map": "de_mirage", "kd": 0.9, "adr": 90},
                {"match_id": "1", "date": "2024-01-01T00:00:00+00:00", "result": "win", "map": "de_inferno", "kd": 1.4, "adr": 94},
            ],
        }

        insights = build_player_insights(advanced_summary)

        self.assertEqual(insights["detected_playstyle"], "support")
        self.assertEqual(insights["best_maps"][0]["map"], "de_inferno")
        self.assertEqual(insights["avoid_maps"][0]["map"], "de_mirage")
        self.assertIsNotNone(insights["consistency_score"])
        self.assertGreater(insights["confidence_score"], 0)
        self.assertTrue(any("Inferno" in item and "Mirage" in item for item in insights["recommendations"]))
        self.assertTrue(any("utility impact" in item and "entry success" in item for item in insights["recommendations"]))

    def test_insight_percent_text_formats_ratios(self):
        self.assertEqual(format_ratio_as_percent(0.48), "48%")
        self.assertEqual(format_ratio_as_percent(0.21), "21%")
        self.assertEqual(format_ratio_as_percent(48), "48%")

        advanced_summary = {
            "nickname": "TestPlayer",
            "player_id": "player-1",
            "matches_analyzed": 6,
            "winrate": 0.5,
            "avg_adr": 72,
            "avg_entry_success_rate": 0.38,
            "avg_utility_damage_per_round": 10,
            "avg_flash_success_rate": 0.21,
            "avg_1v1_win_rate": 0.21,
            "avg_1v2_win_rate": 0.21,
            "estimated_role": "support",
            "role_scores": {
                "entry fragger": 30,
                "support": 65,
                "awper": 15,
                "lurker": 25,
            },
            "strengths": [],
            "weaknesses": [],
            "map_stats": [
                {
                    "map": "de_inferno",
                    "matches": 3,
                    "wins": 2,
                    "losses": 1,
                    "winrate": 0.75,
                    "avg_kd": 1.2,
                    "avg_hs_percent": 44,
                },
                {
                    "map": "de_mirage",
                    "matches": 3,
                    "wins": 1,
                    "losses": 2,
                    "winrate": 0.25,
                    "avg_kd": 0.8,
                    "avg_hs_percent": 40,
                },
            ],
            "recent_matches": [
                {"match_id": str(index), "date": f"2024-01-0{index}T00:00:00+00:00", "result": "loss" if index <= 3 else "win", "map": "de_mirage", "kd": 1, "adr": 70}
                for index in range(1, 7)
            ],
        }

        insights = build_player_insights(advanced_summary)
        recommendations = " ".join(insights["recommendations"])
        weaknesses = " ".join(insights["weaknesses"])

        self.assertIn("75%", recommendations)
        self.assertIn("25%", recommendations)
        self.assertIn("38%", recommendations)
        self.assertIn("21%", recommendations)
        self.assertNotIn("0.38%", recommendations)
        self.assertNotIn("0.21%", recommendations)
        self.assertIn("25%", weaknesses)

    def test_map_insights_compare_map_to_overall_stats(self):
        advanced_summary = {
            "nickname": "TestPlayer",
            "player_id": "player-1",
            "matches_analyzed": 6,
            "winrate": 50,
            "avg_kd": 1.0,
            "avg_adr": 80,
            "map_stats": [
                {
                    "map": "de_inferno",
                    "matches": 4,
                    "wins": 3,
                    "losses": 1,
                    "winrate": 75,
                    "avg_kd": 1.2,
                    "avg_adr": 86.5,
                    "avg_hs_percent": 45,
                },
                {
                    "map": "de_mirage",
                    "matches": 2,
                    "wins": 0,
                    "losses": 2,
                    "winrate": 0,
                    "avg_kd": 0.75,
                    "avg_adr": 60,
                    "avg_hs_percent": 40,
                },
                {
                    "map": "5v5",
                    "matches": 10,
                    "wins": 10,
                    "losses": 0,
                    "winrate": 100,
                    "avg_kd": 2,
                    "avg_hs_percent": 60,
                },
            ],
            "recent_matches": [
                {"match_id": "1", "map": "de_inferno", "result": "win", "adr": 92},
                {"match_id": "2", "map": "de_inferno", "result": "win", "adr": 88},
                {"match_id": "3", "map": "de_inferno", "result": "win", "adr": 84},
                {"match_id": "4", "map": "de_inferno", "result": "loss", "adr": 82},
                {"match_id": "5", "map": "de_mirage", "result": "loss", "adr": 62},
                {"match_id": "6", "map": "de_mirage", "result": "loss", "adr": 58},
            ],
            "advanced_recent_matches": [
                {"match_id": "1", "entry_success_rate": 60, "flash_success_rate": 50, "utility_damage": 170, "enemies_flashed": 8, "clutch_kills": 1},
                {"match_id": "2", "entry_success_rate": 58, "flash_success_rate": 45, "utility_damage": 160, "enemies_flashed": 7, "clutch_kills": 1},
                {"match_id": "3", "entry_success_rate": 55, "flash_success_rate": 42, "utility_damage": 155, "enemies_flashed": 6, "clutch_kills": 0},
                {"match_id": "4", "entry_success_rate": 52, "flash_success_rate": 44, "utility_damage": 150, "enemies_flashed": 6, "clutch_kills": 1},
                {"match_id": "5", "entry_success_rate": 30, "flash_success_rate": 20, "utility_damage": 50, "enemies_flashed": 2, "clutch_kills": 0},
                {"match_id": "6", "entry_success_rate": 32, "flash_success_rate": 22, "utility_damage": 60, "enemies_flashed": 3, "clutch_kills": 0},
            ],
        }

        insights = build_map_insights(advanced_summary)

        self.assertEqual([item["map"] for item in insights["maps"]], ["de_inferno", "de_mirage"])
        self.assertIn("Strong map", insights["maps"][0]["badges"])
        self.assertIn("Weak map", insights["maps"][1]["badges"])
        self.assertIn("Low sample", insights["maps"][1]["badges"])
        self.assertTrue(any("strongest maps" in item for item in insights["maps"][0]["strengths"]))
        self.assertTrue(any("Strong ADR" in item for item in insights["maps"][0]["strengths"]))
        self.assertTrue(any("Low ADR" in item for item in insights["maps"][1]["weaknesses"]))
        self.assertTrue(any("consider avoiding" in item for item in insights["maps"][1]["recommendations"]))

    def test_action_plan_generates_practical_session_advice(self):
        advanced_summary = {
            "nickname": "TestPlayer",
            "player_id": "player-1",
            "estimated_role": "support",
            "avg_entry_success_rate": 38,
            "avg_utility_damage_per_round": 10,
            "avg_flash_success_rate": 30,
            "avg_1v1_win_rate": 20,
            "avg_1v2_win_rate": 25,
        }
        gameplay_insights = {
            "detected_playstyle": "support",
            "consistency_score": 45,
            "confidence_score": 80,
            "context": {
                "recent_form": {"matches": 10, "wins": 3, "losses": 7, "winrate": 30},
                "adr_trend": {"direction": "declining", "delta": -8},
                "longest_loss_streak": 3,
                "role_scores": {
                    "entry fragger": 30,
                    "support": 70,
                    "awper": 15,
                    "lurker": 20,
                },
            },
        }
        map_insights = {
            "maps": [
                {
                    "map": "de_inferno",
                    "label": "Inferno",
                    "matches": 6,
                    "winrate": 70,
                    "avg_utility_damage": 160,
                    "badges": ["Strong map"],
                },
                {
                    "map": "de_mirage",
                    "label": "Mirage",
                    "matches": 5,
                    "winrate": 20,
                    "badges": ["Weak map"],
                },
            ]
        }

        plan = build_action_plan(advanced_summary, gameplay_insights, map_insights)

        self.assertEqual(plan["risk_level"], "high")
        self.assertIn("Queue Inferno today.", plan["summary"])
        self.assertTrue(any("Avoid Mirage" in item for item in plan["priority_actions"]))
        self.assertIn("support impact is stronger", plan["role_recommendation"])
        self.assertTrue(any("15 minutes" in plan["session_advice"] for _ in [0]))

    def test_team_insights_expose_flash_aim_round_and_consistency_signals(self):
        team_summary = {
            "team_name": "Test Stack",
            "matches_analyzed": 4,
            "detected_stack_matches": 4,
            "full_stack_detected": 2,
            "four_stack_detected": 4,
            "winrate": 50,
            "team_avg_kd": 1.02,
            "team_avg_adr": 79,
            "team_avg_hs_percent": 51,
            "team_avg_entry_rate": 0.2,
            "team_avg_entry_success": 0.4,
            "team_avg_flash_success": 0.52,
            "team_avg_enemies_flashed": 32,
            "team_avg_utility_damage": 520,
            "team_avg_round_diff": -1.5,
            "close_losses": 1,
            "stomp_losses": 1,
            "player_contributions": [
                {
                    "nickname": "Support",
                    "avg_flash_success_rate": 0.6,
                    "avg_enemies_flashed": 12,
                    "avg_utility_damage": 180,
                    "avg_hs_percent": 45,
                    "consistency_score": 80,
                    "consistency_label": "stable",
                },
                {
                    "nickname": "Rifler",
                    "avg_flash_success_rate": 0.35,
                    "avg_enemies_flashed": 4,
                    "avg_utility_damage": 90,
                    "avg_hs_percent": 58,
                    "consistency_score": 42,
                    "consistency_label": "volatile",
                },
            ],
            "recent_matches": [
                {"team_kd": 1.1, "team_adr": 82},
                {"team_kd": 0.9, "team_adr": 72},
                {"team_kd": 1.05, "team_adr": 80},
            ],
            "best_maps": [],
            "worst_maps": [],
        }

        insights = build_team_insights(team_summary)

        self.assertEqual(insights["flash_impact"]["conversion"], "not converted")
        self.assertEqual(insights["aim_impact"]["best_hs_player"], "Rifler")
        self.assertEqual(insights["round_differential"]["close_losses"], 1)
        self.assertEqual(insights["player_consistency"]["most_stable_player"], "Support")
        self.assertIn("Rifler", insights["player_consistency"]["volatile_players"])


if __name__ == "__main__":
    unittest.main()
