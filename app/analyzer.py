from __future__ import annotations

from datetime import datetime, timezone
from itertools import combinations
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse


VALID_CS2_MAPS = {
    "de_dust2",
    "de_mirage",
    "de_inferno",
    "de_nuke",
    "de_anubis",
    "de_ancient",
    "de_overpass",
    "de_cache",
    "de_train",
    "de_vertigo",
}


STAT_KEY_ALIASES = {
    "kills": ("Kills", "kills"),
    "deaths": ("Deaths", "deaths"),
    "assists": ("Assists", "assists"),
    "kd": ("K/D Ratio", "K/D", "KD", "kd"),
    "kr_ratio": ("K/R Ratio", "K/R", "KR", "kr_ratio"),
    "adr": ("ADR", "Average Damage per Round", "adr"),
    "hs_percent": ("Headshots %", "HS %", "Headshot %", "hs_percent"),
    "headshots": ("Headshots", "headshots"),
    "map": ("Map", "map", "Map Name", "i1"),
    "entry_rate": ("Match Entry Rate", "Entry Rate", "entry_rate"),
    "entry_success_rate": ("Match Entry Success Rate", "Entry Success Rate", "entry_success_rate"),
    "first_kills": ("First Kills", "Entry Kills", "first_kills"),
    "flash_count": ("Flash Count", "Flashes Thrown", "flash_count"),
    "flash_success_rate": ("Flash Success Rate per Match", "Flash Success Rate", "flash_success_rate"),
    "utility_damage": ("Utility Damage", "utility_damage"),
    "utility_damage_per_round": (
        "Utility Damage per Round in a Match",
        "Utility Damage per Round",
        "Utility Damage/Round",
        "utility_damage_per_round",
    ),
    "utility_usage_per_round": ("Utility Usage per Round", "utility_usage_per_round"),
    "enemies_flashed": ("Enemies Flashed", "enemies_flashed"),
    "clutch_kills": ("Clutch Kills", "clutch_kills"),
    "sniper_kills": ("Sniper Kills", "AWP Kills", "sniper_kills"),
    "mvp_count": ("MVPs", "MVP", "mvp_count"),
    "pistol_kills": ("Pistol Kills", "pistol_kills"),
    "one_v_one_win_rate": (
        "Match 1v1 Win Rate",
        "1v1 Win Rate",
        "1v1 Win %",
        "1v1",
        "one_v_one_win_rate",
    ),
    "one_v_two_win_rate": (
        "Match 1v2 Win Rate",
        "1v2 Win Rate",
        "1v2 Win %",
        "1v2",
        "one_v_two_win_rate",
    ),
}


def _first_value(source: Dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in source and source[key] not in (None, ""):
            return source[key]
    return None


def _to_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    if isinstance(value, str):
        cleaned = value.strip().replace("%", "").replace(",", ".")
        try:
            return float(cleaned)
        except ValueError:
            return None

    return None


def _to_int(value: Any) -> Optional[int]:
    number = _to_float(value)
    return int(number) if number is not None else None


def _round_or_none(value: Optional[float], digits: int = 2) -> Optional[float]:
    return round(value, digits) if value is not None else None


def format_ratio_as_percent(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return "N/A"

    if 0 <= number <= 1:
        number *= 100

    formatted = f"{round(number, 2):.2f}".rstrip("0").rstrip(".")
    return f"{formatted}%"


def _percent_number(value: Any) -> Optional[float]:
    number = _to_float(value)
    if number is None:
        return None

    if 0 <= number <= 1:
        return number * 100

    return number


def is_valid_map_name(map_name: Any) -> bool:
    if not isinstance(map_name, str):
        return False

    return map_name.strip().lower() in VALID_CS2_MAPS


def _date_from_finished_at(finished_at: Any) -> Optional[str]:
    timestamp = _to_float(finished_at)
    if timestamp is None:
        return None

    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def _faceit_url(match: Dict[str, Any]) -> Optional[str]:
    match_id = match.get("match_id")
    url = match.get("faceit_url")

    if isinstance(url, str):
        normalized_url = url.replace("{lang}", "en")
        parsed_url = urlparse(normalized_url)
        path_parts = [part for part in parsed_url.path.split("/") if part]

        if len(path_parts) >= 4 and path_parts[1:3] == ["cs2", "room"]:
            path_parts[0] = "en"
            return f"{parsed_url.scheme}://{parsed_url.netloc}/{'/'.join(path_parts)}"

        return normalized_url

    if isinstance(url, dict):
        selected_url = url.get("en") or next((value for value in url.values() if value), None)
        if selected_url:
            return _faceit_url({"match_id": match_id, "faceit_url": selected_url})

    if match_id:
        return f"https://www.faceit.com/en/cs2/room/{match_id}"

    return None


def _player_faction(match: Dict[str, Any], player_id: str, nickname: str) -> Optional[str]:
    teams = match.get("teams", {})

    for faction_name, faction in teams.items():
        players = faction.get("players", []) if isinstance(faction, dict) else []
        for player in players:
            if player.get("player_id") == player_id:
                return faction_name
            if player.get("nickname", "").lower() == nickname.lower():
                return faction_name

    return None


def _match_result(match: Dict[str, Any], player_faction: Optional[str]) -> Optional[str]:
    winner = match.get("results", {}).get("winner")

    if not winner or not player_faction:
        return None

    return "win" if winner == player_faction else "loss"


def _iter_match_stat_players(match_stats: Dict[str, Any]) -> List[Dict[str, Any]]:
    players = []

    for round_data in match_stats.get("rounds", []):
        round_stats = round_data.get("round_stats", {})
        for team in round_data.get("teams", []):
            for player in team.get("players", []):
                player_copy = dict(player)
                player_copy["_round_stats"] = round_stats
                player_copy["_team_id"] = team.get("team_id")
                players.append(player_copy)

    return players


def _find_player_match_stats(
    match_stats: Dict[str, Any],
    player_id: str,
    nickname: str,
) -> Optional[Dict[str, Any]]:
    for player_stats in _iter_match_stat_players(match_stats):
        if player_stats.get("player_id") == player_id:
            return player_stats
        if player_stats.get("nickname", "").lower() == nickname.lower():
            return player_stats

    return None


def _extract_map(match: Dict[str, Any], match_stats: Optional[Dict[str, Any]]) -> Optional[str]:
    if match_stats:
        for round_data in match_stats.get("rounds", []):
            map_name = _first_value(round_data.get("round_stats", {}), STAT_KEY_ALIASES["map"])
            if map_name:
                return str(map_name).strip().lower()

    game_mode = match.get("game_mode")
    return str(game_mode).strip().lower() if game_mode else None


def _extract_player_numbers(player_match_stats: Optional[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    if not player_match_stats:
        return {
            "kills": None,
            "deaths": None,
            "assists": None,
            "kd": None,
            "kr_ratio": None,
            "adr": None,
            "hs_percent": None,
        }

    stats = player_match_stats.get("player_stats", {})
    kills = _to_int(_first_value(stats, STAT_KEY_ALIASES["kills"]))
    deaths = _to_int(_first_value(stats, STAT_KEY_ALIASES["deaths"]))
    assists = _to_int(_first_value(stats, STAT_KEY_ALIASES["assists"]))
    kd = _to_float(_first_value(stats, STAT_KEY_ALIASES["kd"]))
    kr_ratio = _to_float(_first_value(stats, STAT_KEY_ALIASES["kr_ratio"]))
    adr = _to_float(_first_value(stats, STAT_KEY_ALIASES["adr"]))
    hs_percent = _to_float(_first_value(stats, STAT_KEY_ALIASES["hs_percent"]))

    if kd is None and kills is not None and deaths is not None:
        kd = kills if deaths == 0 else kills / deaths

    if hs_percent is None and kills:
        headshots = _to_int(_first_value(stats, STAT_KEY_ALIASES["headshots"]))
        if headshots is not None:
            hs_percent = (headshots / kills) * 100

    return {
        "kills": kills,
        "deaths": deaths,
        "assists": assists,
        "kd": _round_or_none(kd),
        "kr_ratio": _round_or_none(kr_ratio),
        "adr": _round_or_none(adr),
        "hs_percent": _round_or_none(hs_percent),
    }


def _average(values: List[Optional[float]]) -> Optional[float]:
    numeric_values = [value for value in values if value is not None]
    if not numeric_values:
        return None

    return round(sum(numeric_values) / len(numeric_values), 2)


def _recent_streak(results: List[str]) -> Dict[str, Any]:
    known_results = [result for result in results if result in ("win", "loss")]
    if not known_results:
        return {"type": "none", "count": 0}

    streak_type = known_results[0]
    count = 0

    for result in known_results:
        if result != streak_type:
            break
        count += 1

    return {"type": streak_type, "count": count}


def _player_region(player: Dict[str, Any]) -> Optional[str]:
    cs2 = player.get("games", {}).get("cs2", {})
    return cs2.get("region") or player.get("region")


def _extract_advanced_numbers(player_match_stats: Optional[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    if not player_match_stats:
        return {
            "entry_rate": None,
            "entry_success_rate": None,
            "first_kills": None,
            "flash_count": None,
            "flash_success_rate": None,
            "utility_damage": None,
            "utility_damage_per_round": None,
            "utility_usage_per_round": None,
            "enemies_flashed": None,
            "clutch_kills": None,
            "sniper_kills": None,
            "mvp_count": None,
            "pistol_kills": None,
            "one_v_one_win_rate": None,
            "one_v_two_win_rate": None,
        }

    stats = player_match_stats.get("player_stats", {})
    values = {}

    for output_key in (
        "entry_rate",
        "entry_success_rate",
        "first_kills",
        "flash_count",
        "flash_success_rate",
        "utility_damage",
        "utility_damage_per_round",
        "utility_usage_per_round",
        "enemies_flashed",
        "clutch_kills",
        "sniper_kills",
        "mvp_count",
        "pistol_kills",
        "one_v_one_win_rate",
        "one_v_two_win_rate",
    ):
        values[output_key] = _round_or_none(_to_float(_first_value(stats, STAT_KEY_ALIASES[output_key])))

    return values


def _score_from_value(value: Optional[float], scale: float, weight: float) -> float:
    if value is None:
        return 0.0

    return min(value / scale, 1.0) * weight


def _inverse_score_from_value(value: Optional[float], scale: float, weight: float) -> float:
    if value is None:
        return 0.0

    return max(0.0, 1.0 - min(value / scale, 1.0)) * weight


def _role_scores(summary: Dict[str, Any], advanced: Dict[str, Optional[float]]) -> Dict[str, float]:
    entry_rate = advanced.get("avg_entry_rate")
    flash_success = advanced.get("avg_flash_success_rate")
    utility_damage = advanced.get("avg_utility_damage_per_round")
    if utility_damage is None:
        utility_damage = advanced.get("avg_utility_damage")

    scores = {
        "entry": (
            _score_from_value(entry_rate, 35, 35)
            + _score_from_value(advanced.get("avg_entry_success_rate"), 65, 25)
            + _score_from_value(advanced.get("avg_first_kills"), 5, 25)
            + _score_from_value(summary.get("avg_adr"), 90, 10)
            + _score_from_value(summary.get("avg_deaths"), 20, 5)
        ),
        "support": (
            _score_from_value(advanced.get("avg_utility_usage_per_round"), 1.2, 15)
            + _score_from_value(utility_damage, 12, 22)
            + _score_from_value(flash_success, 55, 25)
            + _score_from_value(advanced.get("avg_enemies_flashed"), 8, 20)
            + _score_from_value(summary.get("avg_assists"), 6, 12)
            + _inverse_score_from_value(entry_rate, 30, 6)
        ),
        "awper": (
            _score_from_value(advanced.get("avg_sniper_kills"), 8, 72)
            + _score_from_value(summary.get("avg_kd"), 1.35, 12)
            + _score_from_value(summary.get("avg_adr"), 90, 8)
            + _inverse_score_from_value(entry_rate, 35, 4)
            + _inverse_score_from_value(summary.get("avg_deaths"), 20, 4)
        ),
        "lurker": (
            _score_from_value(advanced.get("avg_clutch_kills"), 3, 35)
            + _score_from_value(summary.get("avg_kd"), 1.35, 20)
            + _inverse_score_from_value(entry_rate, 35, 18)
            + _inverse_score_from_value(flash_success, 55, 10)
            + _inverse_score_from_value(utility_damage, 12, 7)
            + _score_from_value(advanced.get("avg_1v1_win_rate"), 60, 6)
            + _score_from_value(advanced.get("avg_1v2_win_rate"), 35, 4)
        ),
    }
    top_score = max(scores.values()) if scores else 0
    score_spread = top_score - min(scores.values()) if scores else 0
    scores["hybrid"] = max(35.0, min(68.0, 62.0 - (score_spread * 0.35)))

    return {role: round(score, 2) for role, score in scores.items()}


def _estimate_role(role_scores: Dict[str, float], allow_awper: bool = True) -> str:
    scores = dict(role_scores)
    if not allow_awper:
        scores.pop("awper", None)
    sorted_scores = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    if not sorted_scores or sorted_scores[0][1] == 0:
        return "hybrid"

    if sorted_scores[0][0] == "awper" and sorted_scores[0][1] < 60:
        scores.pop("awper", None)
        return _estimate_role(scores, allow_awper=False)

    if len(sorted_scores) > 1 and sorted_scores[1][1] >= sorted_scores[0][1] * 0.88:
        return "hybrid"

    return "entry fragger" if sorted_scores[0][0] == "entry" else sorted_scores[0][0]


def _role_confidence(role_scores: Dict[str, float], role: str) -> float:
    score_key = "entry" if role == "entry fragger" else role
    sorted_scores = sorted(role_scores.values(), reverse=True)
    if not sorted_scores or sorted_scores[0] <= 0:
        return 0.0
    if role == "hybrid":
        spread = sorted_scores[0] - (sorted_scores[1] if len(sorted_scores) > 1 else 0)
        return round(max(0.35, min(0.82, 0.82 - (spread / 100))), 2)
    selected = role_scores.get(score_key, 0)
    next_best = max([score for key, score in role_scores.items() if key != score_key] or [0])
    return round(max(0.35, min(0.96, (selected / 100) * 0.72 + ((selected - next_best) / 100) * 0.28)), 2)


def _apply_role_result(player: Dict[str, Any], role: str) -> None:
    player["estimated_role"] = role
    player["role_confidence"] = _role_confidence(player.get("role_scores", {}), role)


def _assign_team_relative_roles(players: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for player in players:
        player.setdefault("role_scores", _player_contribution_role_scores(player))
        _apply_role_result(player, _estimate_role(player["role_scores"], allow_awper=False))

    awp_candidates = sorted(
        [player for player in players if (player.get("role_scores", {}).get("awper") or 0) >= 60],
        key=lambda item: item.get("role_scores", {}).get("awper") or 0,
        reverse=True,
    )
    if not awp_candidates:
        return players

    primary = awp_candidates[0]
    _apply_role_result(primary, "awper")
    primary_score = primary.get("role_scores", {}).get("awper") or 0

    if len(awp_candidates) > 1:
        secondary = awp_candidates[1]
        secondary_score = secondary.get("role_scores", {}).get("awper") or 0
        if secondary_score >= 68 and secondary_score >= primary_score * 0.88:
            non_awp_role = _estimate_role(secondary.get("role_scores", {}), allow_awper=False)
            _apply_role_result(secondary, "hybrid" if non_awp_role == "hybrid" else non_awp_role)

    return players


def _format_map_name(map_name: Optional[str]) -> str:
    if not map_name:
        return "Unknown"

    labels = {
        "de_dust2": "Dust2",
        "de_mirage": "Mirage",
        "de_inferno": "Inferno",
        "de_nuke": "Nuke",
        "de_anubis": "Anubis",
        "de_ancient": "Ancient",
        "de_overpass": "Overpass",
        "de_cache": "Cache",
        "de_train": "Train",
        "de_vertigo": "Vertigo",
    }
    return labels.get(map_name, map_name)


def _recent_form(matches: List[Dict[str, Any]], count: int = 10) -> Dict[str, Any]:
    recent = [match for match in matches[:count] if match["result"] in ("win", "loss")]
    wins = sum(1 for match in recent if match["result"] == "win")
    losses = sum(1 for match in recent if match["result"] == "loss")
    total = wins + losses

    return {
        "matches": total,
        "wins": wins,
        "losses": losses,
        "winrate": round((wins / total) * 100, 2) if total else None,
    }


def _longest_streak(matches: List[Dict[str, Any]], result: str) -> int:
    longest = 0
    current = 0

    for match in matches:
        if match["result"] == result:
            current += 1
            longest = max(longest, current)
        elif match["result"] in ("win", "loss"):
            current = 0

    return longest


def _adr_trend(matches: List[Dict[str, Any]]) -> Dict[str, Any]:
    adr_values = [match["adr"] for match in matches if match.get("adr") is not None]

    if len(adr_values) < 6:
        return {"direction": "unknown", "recent_avg": None, "previous_avg": None, "delta": None}

    half = max(3, len(adr_values) // 2)
    recent_avg = _average(adr_values[:half])
    previous_avg = _average(adr_values[half:])
    delta = round(recent_avg - previous_avg, 2) if recent_avg is not None and previous_avg is not None else None

    if delta is None:
        direction = "unknown"
    elif delta >= 5:
        direction = "improving"
    elif delta <= -5:
        direction = "declining"
    else:
        direction = "stable"

    return {
        "direction": direction,
        "recent_avg": recent_avg,
        "previous_avg": previous_avg,
        "delta": delta,
    }


def _consistency_score(matches: List[Dict[str, Any]], winrate: Optional[float]) -> Optional[float]:
    kd_values = [match["kd"] for match in matches if match.get("kd") is not None]
    adr_values = [match["adr"] for match in matches if match.get("adr") is not None]

    if len(kd_values) < 3:
        return None

    kd_avg = sum(kd_values) / len(kd_values)
    kd_variance = sum((value - kd_avg) ** 2 for value in kd_values) / len(kd_values)
    kd_stddev = kd_variance ** 0.5
    kd_score = max(0, 100 - (kd_stddev * 45))

    if len(adr_values) >= 3:
        adr_avg = sum(adr_values) / len(adr_values)
        adr_variance = sum((value - adr_avg) ** 2 for value in adr_values) / len(adr_values)
        adr_stddev = adr_variance ** 0.5
        adr_score = max(0, 100 - (adr_stddev * 1.25))
    else:
        adr_score = kd_score

    if winrate is not None:
        balance_score = max(0, 100 - abs(50 - winrate))
    else:
        balance_score = 50

    return round((kd_score * 0.45) + (adr_score * 0.35) + (balance_score * 0.2), 2)


def _confidence_score(summary: Dict[str, Any], advanced: Dict[str, Any]) -> float:
    matches = summary.get("matches_analyzed") or 0
    sample_score = min(matches / 50, 1) * 55
    advanced_fields = [
        "avg_entry_success_rate",
        "avg_utility_damage_per_round",
        "avg_flash_success_rate",
        "avg_clutch_kills",
        "avg_1v1_win_rate",
        "avg_1v2_win_rate",
        "avg_adr",
    ]
    available = sum(1 for field in advanced_fields if advanced.get(field) is not None)
    stat_score = (available / len(advanced_fields)) * 45

    return round(sample_score + stat_score, 2)


def build_player_insights(advanced_summary: Dict[str, Any]) -> Dict[str, Any]:
    matches = advanced_summary.get("recent_matches", [])
    map_stats = advanced_summary.get("map_stats", [])
    best_maps = [
        map_stat
        for map_stat in map_stats
        if map_stat["matches"] >= 2
        and _percent_number(map_stat["winrate"]) is not None
        and _percent_number(map_stat["winrate"]) >= 55
    ]
    avoid_maps = [
        map_stat
        for map_stat in map_stats
        if map_stat["matches"] >= 2
        and _percent_number(map_stat["winrate"]) is not None
        and _percent_number(map_stat["winrate"]) <= 45
    ]
    best_maps.sort(key=lambda item: (_percent_number(item["winrate"]) or 0, item["matches"]), reverse=True)
    avoid_maps.sort(key=lambda item: (_percent_number(item["winrate"]) or 0, -item["matches"]))

    strengths = list(advanced_summary.get("strengths", []))
    weaknesses = list(advanced_summary.get("weaknesses", []))
    recommendations = []
    recent_form = _recent_form(matches)
    adr_trend = _adr_trend(matches)
    longest_loss_streak = _longest_streak(matches, "loss")
    consistency = _consistency_score(matches, advanced_summary.get("winrate"))
    confidence = _confidence_score(advanced_summary, advanced_summary)

    if best_maps:
        top_map = best_maps[0]
        strengths.append(
            f"You win {format_ratio_as_percent(top_map['winrate'])} on {_format_map_name(top_map['map'])} "
            f"across {top_map['matches']} matches."
        )

    if avoid_maps:
        weak_map = avoid_maps[0]
        weaknesses.append(
            f"You win only {format_ratio_as_percent(weak_map['winrate'])} on {_format_map_name(weak_map['map'])} "
            f"across {weak_map['matches']} matches."
        )

    if best_maps and avoid_maps:
        recommendations.append(
            f"You perform significantly better on {_format_map_name(best_maps[0]['map'])} "
            f"({format_ratio_as_percent(best_maps[0]['winrate'])}) than {_format_map_name(avoid_maps[0]['map'])} "
            f"({format_ratio_as_percent(avoid_maps[0]['winrate'])}). Favor the stronger map in vetoes."
        )

    entry_success = advanced_summary.get("avg_entry_success_rate")
    entry_success_percent = _percent_number(entry_success)
    utility_dpr = advanced_summary.get("avg_utility_damage_per_round")
    flash_success = advanced_summary.get("avg_flash_success_rate")
    flash_success_percent = _percent_number(flash_success)
    clutch_rates = [
        advanced_summary.get("avg_1v1_win_rate"),
        advanced_summary.get("avg_1v2_win_rate"),
    ]
    known_clutch_rates = [rate for rate in clutch_rates if rate is not None]
    clutch_average = _average(known_clutch_rates)
    clutch_average_percent = _percent_number(clutch_average)

    if utility_dpr is not None and entry_success_percent is not None:
        if utility_dpr >= 8 and entry_success_percent < 45:
            recommendations.append(
                f"Your utility impact is strong ({utility_dpr} utility damage per round), "
                f"but entry success is below average at {format_ratio_as_percent(entry_success)}. "
                "Trade behind entries or use utility before first contact."
            )
        elif entry_success_percent >= 55 and utility_dpr < 6:
            recommendations.append(
                f"Your entry success is strong at {format_ratio_as_percent(entry_success)}, "
                f"but utility damage is low at {utility_dpr} per round. "
                "Add more nade damage before taking opening duels."
            )

    if flash_success_percent is not None and flash_success_percent < 35:
        recommendations.append(
            f"Flash impact is low at {format_ratio_as_percent(flash_success)}. "
            "Build set flashes for common entries instead of throwing reactive flashes."
        )

    if clutch_average_percent is not None and clutch_average_percent < 35:
        recommendations.append(
            f"Clutch conversion is low at {format_ratio_as_percent(clutch_average)}. "
            "Slow down late rounds and isolate 1v1s before committing."
        )

    if adr_trend["direction"] == "declining":
        recommendations.append(
            f"Your ADR is trending down by {abs(adr_trend['delta'])} points recently. Review recent opening deaths and low-damage rounds."
        )
    elif adr_trend["direction"] == "improving":
        strengths.append(
            f"ADR is improving by {adr_trend['delta']} points compared with the earlier sample."
        )

    avg_adr = advanced_summary.get("avg_adr")
    avg_kd = advanced_summary.get("avg_kd")
    winrate = _percent_number(advanced_summary.get("winrate"))
    if avg_adr is not None and winrate is not None:
        if avg_adr >= 85 and winrate < 50:
            recommendations.append(
                f"High ADR ({avg_adr}) but low winrate ({format_ratio_as_percent(winrate)}) means impact is not converting into rounds."
            )
        elif avg_adr < 65 and avg_kd is not None and avg_kd < 1:
            weaknesses.append(
                f"Low ADR ({avg_adr}) and low KD ({avg_kd}) suggest low damage impact in recent matches."
            )
        elif avg_adr >= 85 and avg_kd is not None and avg_kd >= 1:
            strengths.append(
                f"Strong ADR ({avg_adr}) with stable KD ({avg_kd}) indicates consistent fighting impact."
            )

    if longest_loss_streak >= 3:
        recommendations.append(
            f"You had a {longest_loss_streak}-match losing streak in this sample. After two losses, switch to comfort maps or lower-risk roles."
        )

    if recent_form["winrate"] is not None and advanced_summary.get("winrate") is not None:
        form_delta = round(recent_form["winrate"] - advanced_summary["winrate"], 2)
        if form_delta >= 15:
            strengths.append(
                f"Recent form is improving: last {recent_form['matches']} matches are "
                f"{format_ratio_as_percent(recent_form['winrate'])} winrate versus "
                f"{format_ratio_as_percent(advanced_summary['winrate'])} overall."
            )
        elif form_delta <= -15:
            weaknesses.append(
                f"Recent form is dropping: last {recent_form['matches']} matches are "
                f"{format_ratio_as_percent(recent_form['winrate'])} winrate versus "
                f"{format_ratio_as_percent(advanced_summary['winrate'])} overall."
            )

    role_scores = advanced_summary.get("role_scores", {})
    support_score = role_scores.get("support", 0)
    entry_score = role_scores.get("entry", role_scores.get("entry fragger", 0))
    if support_score >= entry_score + 15:
        recommendations.append(
            f"Your support impact is stronger than your fragging impact "
            f"(support score {support_score}, entry score {entry_score}). Lean into utility setups and trading."
        )
    elif entry_score >= support_score + 15:
        recommendations.append(
            f"Your entry profile is stronger than support impact "
            f"(entry score {entry_score}, support score {support_score}). Take more structured first-contact routes."
        )

    if not recommendations:
        recommendations.append(
            f"Your profile is balanced over {advanced_summary.get('matches_analyzed', 0)} matches. Focus review on losses with KD below 1.0."
        )

    return {
        "nickname": advanced_summary.get("nickname"),
        "player_id": advanced_summary.get("player_id"),
        "matches_analyzed": advanced_summary.get("matches_analyzed"),
        "strengths": strengths,
        "weaknesses": weaknesses,
        "recommendations": recommendations,
        "best_maps": [
            {
                "map": map_stat["map"],
                "label": _format_map_name(map_stat["map"]),
                "matches": map_stat["matches"],
                "winrate": map_stat["winrate"],
                "avg_kd": map_stat["avg_kd"],
                "avg_adr": map_stat.get("avg_adr"),
            }
            for map_stat in best_maps[:3]
        ],
        "avoid_maps": [
            {
                "map": map_stat["map"],
                "label": _format_map_name(map_stat["map"]),
                "matches": map_stat["matches"],
                "winrate": map_stat["winrate"],
                "avg_kd": map_stat["avg_kd"],
                "avg_adr": map_stat.get("avg_adr"),
            }
            for map_stat in avoid_maps[:3]
        ],
        "detected_playstyle": advanced_summary.get("estimated_role"),
        "consistency_score": consistency,
        "confidence_score": confidence,
        "context": {
            "recent_form": recent_form,
            "adr_trend": adr_trend,
            "longest_loss_streak": longest_loss_streak,
            "role_scores": role_scores,
        },
    }


def _matches_for_map(advanced_summary: Dict[str, Any], map_name: str) -> List[Dict[str, Any]]:
    advanced_by_match_id = {
        match["match_id"]: match for match in advanced_summary.get("advanced_recent_matches", [])
    }
    matches = []

    for match in advanced_summary.get("recent_matches", []):
        if match.get("map") != map_name:
            continue

        advanced_match = advanced_by_match_id.get(match["match_id"], {})
        matches.append({**match, **advanced_match})

    return matches


def _map_confidence_score(matches_count: int, available_fields: int) -> float:
    sample_score = min(matches_count / 8, 1) * 65
    stat_score = min(available_fields / 8, 1) * 35
    return round(sample_score + stat_score, 2)


def build_map_insights(advanced_summary: Dict[str, Any]) -> Dict[str, Any]:
    overall_winrate = _percent_number(advanced_summary.get("winrate"))
    overall_kd = advanced_summary.get("avg_kd")
    overall_adr = advanced_summary.get("avg_adr")
    maps = []

    for map_stat in advanced_summary.get("map_stats", []):
        map_name = map_stat.get("map")
        if not is_valid_map_name(map_name):
            continue

        map_matches = _matches_for_map(advanced_summary, map_name)
        advanced_fields = {
            "avg_adr": _average([match.get("adr") for match in map_matches]) or map_stat.get("avg_adr"),
            "avg_entry_rate": _average([match.get("entry_rate") for match in map_matches]),
            "avg_entry_success_rate": _average([match.get("entry_success_rate") for match in map_matches]),
            "avg_flash_success_rate": _average([match.get("flash_success_rate") for match in map_matches]),
            "avg_utility_damage": _average([match.get("utility_damage") for match in map_matches]),
            "avg_enemies_flashed": _average([match.get("enemies_flashed") for match in map_matches]),
            "avg_clutch_kills": _average([match.get("clutch_kills") for match in map_matches]),
        }
        available_fields = sum(1 for value in advanced_fields.values() if value is not None)
        winrate = _percent_number(map_stat.get("winrate"))
        avg_kd = map_stat.get("avg_kd")
        avg_adr = advanced_fields["avg_adr"]
        strengths = []
        weaknesses = []
        recommendations = []
        badges = []

        if map_stat["matches"] < 3:
            badges.append("Low sample")
            recommendations.append(
                f"{_format_map_name(map_name)} has only {map_stat['matches']} matches in this sample, so treat this read as directional."
            )

        if winrate is not None and overall_winrate is not None:
            winrate_delta = round(winrate - overall_winrate, 2)
            if winrate_delta >= 10:
                badges.append("Strong map")
                strengths.append(
                    f"{_format_map_name(map_name)} is one of your strongest maps: +{format_ratio_as_percent(winrate_delta)} winrate vs overall."
                )
            elif winrate_delta <= -10:
                badges.append("Weak map")
                weaknesses.append(
                    f"{_format_map_name(map_name)} is underperforming: {format_ratio_as_percent(abs(winrate_delta))} below your overall winrate."
                )

        if avg_kd is not None and overall_kd is not None:
            kd_delta = round(avg_kd - overall_kd, 2)
            if kd_delta >= 0.15:
                strengths.append(
                    f"Your KD is stronger here ({avg_kd}) than your overall average ({overall_kd})."
                )
            elif kd_delta <= -0.15:
                weaknesses.append(
                    f"Your KD drops on this map ({avg_kd}) compared with your overall average ({overall_kd})."
                )

        if avg_adr is not None and overall_adr is not None:
            adr_delta = round(avg_adr - overall_adr, 1)
            if adr_delta >= 8:
                strengths.append(
                    f"ADR is higher than usual by {adr_delta} points, suggesting strong damage impact."
                )
            elif adr_delta <= -8:
                weaknesses.append(
                    f"ADR is lower than usual by {abs(adr_delta)} points, so review low-damage rounds on this map."
                )

        if winrate is not None and avg_adr is not None:
            if avg_adr >= 85 and winrate < 45:
                recommendations.append(
                    f"High ADR ({avg_adr}) but low winrate ({format_ratio_as_percent(winrate)}) means impact is not converting into rounds on {_format_map_name(map_name)}."
                )
            if avg_adr < 65 and avg_kd is not None and avg_kd < 1:
                weaknesses.append(
                    f"Low ADR ({avg_adr}) and low KD ({avg_kd}) suggest low damage impact on this map."
                )
            if avg_adr >= 85 and avg_kd is not None and avg_kd >= 1:
                strengths.append(
                    f"Strong ADR ({avg_adr}) with stable KD ({avg_kd}) indicates consistent fighting impact."
                )

        entry_success = _percent_number(advanced_fields["avg_entry_success_rate"])
        flash_success = _percent_number(advanced_fields["avg_flash_success_rate"])
        utility_damage = advanced_fields["avg_utility_damage"]

        if entry_success is not None and entry_success < 42:
            weaknesses.append(f"Entry success is low at {format_ratio_as_percent(entry_success)}.")
            recommendations.append(
                f"On {_format_map_name(map_name)}, avoid dry first contact and use flashes before opening duels."
            )
        elif entry_success is not None and entry_success >= 55:
            strengths.append(f"Entry success is reliable at {format_ratio_as_percent(entry_success)}.")

        if flash_success is not None and flash_success < 35:
            weaknesses.append(f"Flash success is low at {format_ratio_as_percent(flash_success)}.")
            recommendations.append(
                f"Improve {_format_map_name(map_name)} flash setups; current flash impact is limiting round conversion."
            )

        if utility_damage is not None and utility_damage >= 150:
            strengths.append(f"Utility damage is strong at {utility_damage} per match.")
        elif utility_damage is not None and utility_damage < 80:
            weaknesses.append(f"Utility damage is low at {utility_damage} per match.")

        if (
            winrate is not None
            and winrate < 45
            and avg_kd is not None
            and overall_kd is not None
            and avg_kd >= overall_kd
        ):
            recommendations.append(
                f"{_format_map_name(map_name)} has acceptable KD but poor winrate, check team setups or round conversion."
            )
        elif winrate is not None and winrate < 45 and avg_kd is not None and avg_kd < (overall_kd or avg_kd):
            recommendations.append(
                f"{_format_map_name(map_name)} has low winrate and below-average KD, consider avoiding it until setups improve."
            )

        if not strengths:
            strengths.append(f"No standout strength detected on {_format_map_name(map_name)} yet.")
        if not weaknesses:
            weaknesses.append(f"No major weakness detected on {_format_map_name(map_name)} yet.")
        if not recommendations:
            recommendations.append(
                f"Keep tracking {_format_map_name(map_name)}; current stats are close to your overall profile."
            )

        if "Strong map" not in badges and "Weak map" not in badges and "Low sample" not in badges:
            badges.append("Stable")

        maps.append(
            {
                "map": map_name,
                "label": _format_map_name(map_name),
                "matches": map_stat["matches"],
                "wins": map_stat["wins"],
                "losses": map_stat["losses"],
                "winrate": map_stat["winrate"],
                "avg_kd": avg_kd,
                "avg_adr": avg_adr,
                "avg_hs_percent": map_stat.get("avg_hs_percent"),
                **advanced_fields,
                "strengths": strengths,
                "weaknesses": weaknesses,
                "recommendations": recommendations,
                "badges": badges,
                "confidence_score": _map_confidence_score(map_stat["matches"], available_fields),
            }
        )

    maps.sort(key=lambda item: item["matches"], reverse=True)

    return {
        "nickname": advanced_summary.get("nickname"),
        "player_id": advanced_summary.get("player_id"),
        "matches_analyzed": advanced_summary.get("matches_analyzed"),
        "maps": maps,
    }


def build_action_plan(
    advanced_summary: Dict[str, Any],
    gameplay_insights: Dict[str, Any],
    map_insights: Dict[str, Any],
) -> Dict[str, Any]:
    recommended_maps = [
        map_item
        for map_item in map_insights.get("maps", [])
        if "Strong map" in map_item.get("badges", []) or map_item.get("winrate", 0) >= 55
    ][:3]
    avoid_maps = [
        map_item
        for map_item in map_insights.get("maps", [])
        if "Weak map" in map_item.get("badges", []) or map_item.get("winrate", 100) <= 45
    ][:3]
    role_scores = gameplay_insights.get("context", {}).get("role_scores", {})
    support_score = role_scores.get("support", 0)
    entry_score = role_scores.get("entry", role_scores.get("entry fragger", 0))
    role = gameplay_insights.get("detected_playstyle") or advanced_summary.get("estimated_role") or "hybrid"
    recent_form = gameplay_insights.get("context", {}).get("recent_form", {})
    adr_trend = gameplay_insights.get("context", {}).get("adr_trend", {})
    longest_loss_streak = gameplay_insights.get("context", {}).get("longest_loss_streak", 0)
    consistency_score = gameplay_insights.get("consistency_score")
    confidence_score = gameplay_insights.get("confidence_score") or 0
    avg_entry_success = _percent_number(advanced_summary.get("avg_entry_success_rate"))
    avg_utility_dpr = advanced_summary.get("avg_utility_damage_per_round")
    avg_flash_success = _percent_number(advanced_summary.get("avg_flash_success_rate"))
    clutch_average = _percent_number(
        _average(
            [
                value
                for value in (
                    advanced_summary.get("avg_1v1_win_rate"),
                    advanced_summary.get("avg_1v2_win_rate"),
                )
                if value is not None
            ]
        )
    )
    priority_actions = []
    quick_tips = []

    if recommended_maps:
        map_labels = " and ".join(map_item["label"] for map_item in recommended_maps[:2])
        top_recommendation = f"Queue {map_labels} today."
    else:
        top_recommendation = "Queue your comfort maps and keep the session short until stronger map signals appear."

    if avoid_maps:
        top_avoid = avoid_maps[0]
        priority_actions.append(f"Avoid {top_avoid['label']} until winrate improves.")
        quick_tips.append(f"Review two lost {top_avoid['label']} demos before queueing it again.")

    if support_score >= entry_score + 15:
        role_recommendation = (
            f"Your support impact is stronger than your entry impact "
            f"({support_score} vs {entry_score}). Play utility setups, trading, and late-round structure."
        )
    elif entry_score >= support_score + 15:
        role_recommendation = (
            f"Your entry impact is stronger than support impact "
            f"({entry_score} vs {support_score}). Take planned first-contact routes with a trade behind you."
        )
    else:
        role_recommendation = f"Your role profile is balanced as {role}; stay flexible and fill what the team lacks."

    if longest_loss_streak >= 3:
        session_advice = "After two losses in a row, stop queueing for 15 minutes and reset before continuing."
    elif recent_form.get("winrate") is not None and recent_form["winrate"] >= 60:
        session_advice = f"Recent form is strong at {format_ratio_as_percent(recent_form['winrate'])}; keep the current map pool."
    else:
        session_advice = "Start with one warmup match and avoid expanding the map pool during the session."

    if avg_utility_dpr is not None and avg_utility_dpr >= 8:
        strongest_utility_map = next(
            (
                map_item
                for map_item in map_insights.get("maps", [])
                if map_item.get("avg_utility_damage") is not None
            ),
            None,
        )
        if strongest_utility_map:
            utility_focus = f"Your utility damage is strongest on {strongest_utility_map['label']}; reuse those nade routines on weaker maps."
        else:
            utility_focus = f"Utility damage is solid at {avg_utility_dpr} per round; keep using set nades before contact."
    elif avg_flash_success is not None and avg_flash_success < 35:
        utility_focus = f"Flash success is low at {format_ratio_as_percent(avg_flash_success)}; practice two pop flashes for your main entry routes."
        priority_actions.append("Improve flash setups before taking opening duels.")
    else:
        utility_focus = "Add one repeatable smoke, molotov, and flash sequence for each queued map."

    if consistency_score is None:
        consistency_advice = "Not enough stable KD/ADR data for consistency scoring yet."
    elif consistency_score < 55:
        consistency_advice = f"Consistency score is {consistency_score}; reduce risky opening fights and focus on repeatable positions."
        priority_actions.append("Reduce high-risk opening deaths.")
    elif consistency_score < 75:
        consistency_advice = f"Consistency score is {consistency_score}; keep roles stable across the first five rounds."
    else:
        consistency_advice = f"Consistency score is strong at {consistency_score}; keep the same pre-round routine."

    if avg_entry_success is not None and avg_entry_success < 45:
        priority_actions.append(f"Raise entry success from {format_ratio_as_percent(avg_entry_success)} by using utility before first contact.")
        quick_tips.append("Do not dry peek opening angles; ask for a flash or trade setup.")

    if clutch_average is not None and clutch_average < 35:
        priority_actions.append(f"Improve clutch conversion from {format_ratio_as_percent(clutch_average)}.")
        quick_tips.append("In clutches, isolate one duel and avoid instant re-peeks after first contact.")

    if adr_trend.get("direction") == "declining":
        priority_actions.append("Stop the ADR slide by reviewing recent low-damage rounds.")
        quick_tips.append("If you die with full utility twice, switch to a safer default position.")
    elif adr_trend.get("direction") == "improving":
        quick_tips.append("ADR is improving; keep taking the same damage-positive fights.")

    if not priority_actions:
        priority_actions.append("Queue strongest maps first and keep role assignments consistent.")
    if not quick_tips:
        quick_tips.append("Trade every opening duel and save utility for the first planned execute.")

    risk_points = 0
    if avoid_maps:
        risk_points += 1
    if longest_loss_streak >= 3:
        risk_points += 1
    if consistency_score is not None and consistency_score < 55:
        risk_points += 1
    if confidence_score < 45:
        risk_points += 1
    if recent_form.get("winrate") is not None and recent_form["winrate"] < 40:
        risk_points += 1

    if risk_points >= 3:
        risk_level = "high"
    elif risk_points >= 1:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "nickname": advanced_summary.get("nickname"),
        "player_id": advanced_summary.get("player_id"),
        "summary": top_recommendation,
        "recommended_maps": recommended_maps,
        "avoid_maps": avoid_maps,
        "role_recommendation": role_recommendation,
        "session_advice": session_advice,
        "utility_focus": utility_focus,
        "consistency_advice": consistency_advice,
        "risk_level": risk_level,
        "priority_actions": priority_actions[:5],
        "quick_tips": quick_tips[:5],
    }


def _build_strengths(summary: Dict[str, Any], advanced: Dict[str, Optional[float]]) -> List[str]:
    strengths = []

    entry_success = _percent_number(advanced["avg_entry_success_rate"])
    if entry_success is not None and entry_success >= 55:
        strengths.append("strong entry success")
    if advanced["avg_utility_damage_per_round"] is not None and advanced["avg_utility_damage_per_round"] >= 8:
        strengths.append("good utility impact")
    elif advanced["avg_utility_damage"] is not None and advanced["avg_utility_damage"] >= 150:
        strengths.append("good utility impact")
    if summary["avg_adr"] is not None and summary["avg_adr"] >= 85:
        strengths.append("high ADR")

    for map_stat in summary["map_stats"]:
        if map_stat["matches"] >= 2 and map_stat["winrate"] is not None and map_stat["winrate"] >= 60:
            strengths.append(f"strong {map_stat['map']} performance")
            break

    return strengths


def _build_weaknesses(summary: Dict[str, Any], advanced: Dict[str, Optional[float]]) -> List[str]:
    weaknesses = []

    for map_stat in summary["map_stats"]:
        if map_stat["matches"] >= 2 and map_stat["winrate"] is not None and map_stat["winrate"] <= 40:
            weaknesses.append(f"weak {map_stat['map']} performance")
            break

    clutch_rates = [advanced["avg_1v1_win_rate"], advanced["avg_1v2_win_rate"]]
    known_clutch_rates = [rate for rate in clutch_rates if rate is not None]
    clutch_average = _average(known_clutch_rates)
    clutch_average_percent = _percent_number(clutch_average)
    if clutch_average_percent is not None and clutch_average_percent < 35:
        weaknesses.append("low clutch conversion")
    flash_success = _percent_number(advanced["avg_flash_success_rate"])
    if flash_success is not None and flash_success < 35:
        weaknesses.append("low flash impact")
    if advanced["avg_sniper_kills"] is not None and advanced["avg_sniper_kills"] < 2:
        weaknesses.append("inconsistent AWP impact")

    return weaknesses


def _team_faction(match_details: Dict[str, Any], player_ids: set[str]) -> Optional[str]:
    teams = match_details.get("teams", {})
    factions_with_players = []

    for faction_name, faction in teams.items():
        players = []
        if isinstance(faction, dict):
            players = faction.get("players") or faction.get("roster") or []
        faction_player_ids = {
            player.get("player_id")
            for player in players
            if player.get("player_id")
        }
        present_count = len(player_ids & faction_player_ids)

        if present_count:
            factions_with_players.append((faction_name, present_count))

        if player_ids.issubset(faction_player_ids):
            return faction_name

    if len(factions_with_players) > 1:
        return None

    return None


def _team_stack_detection(
    match_details: Dict[str, Any],
    player_ids: set[str],
    minimum_players_together: int,
) -> Optional[Dict[str, Any]]:
    teams = match_details.get("teams", {})
    best_detection = None

    for faction_name, faction in teams.items():
        players = []
        if isinstance(faction, dict):
            players = faction.get("players") or faction.get("roster") or []

        faction_player_ids = [
            player.get("player_id")
            for player in players
            if player.get("player_id") in player_ids
        ]
        detected_count = len(faction_player_ids)

        if detected_count >= minimum_players_together and (
            best_detection is None or detected_count > best_detection["detected_stack_size"]
        ):
            if detected_count == 5:
                stack_quality = "full_stack"
            elif detected_count == 4:
                stack_quality = "near_full_stack"
            else:
                stack_quality = "core_stack"

            best_detection = {
                "faction": faction_name,
                "players_detected_in_match": faction_player_ids,
                "detected_stack_size": detected_count,
                "stack_quality": stack_quality,
            }

    return best_detection


def _team_match_score(match_details: Dict[str, Any]) -> Any:
    return match_details.get("results", {}).get("score")


def _team_best_worst_maps(map_stats: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    eligible = [map_stat for map_stat in map_stats if map_stat.get("matches", 0) >= 1]
    best = sorted(
        eligible,
        key=lambda item: (
            (item.get("weighted_winrate") if item.get("weighted_winrate") is not None else item.get("winrate") or 0),
            item.get("full_stack_matches") or 0,
            item.get("matches", 0),
            item.get("avg_kd") or 0,
        ),
        reverse=True,
    )[:3]
    worst = sorted(
        eligible,
        key=lambda item: (
            item.get("weighted_winrate")
            if item.get("weighted_winrate") is not None
            else item.get("winrate")
            if item.get("winrate") is not None
            else 100,
            -(item.get("stomp_losses") or 0),
            -(item.get("matches") or 0),
        ),
    )[:3]
    return best, worst


def _player_contribution_role_scores(contribution: Dict[str, Any]) -> Dict[str, float]:
    summary = {
        "avg_adr": contribution.get("avg_adr"),
        "avg_kd": contribution.get("avg_kd"),
        "avg_deaths": contribution.get("avg_deaths"),
        "avg_assists": contribution.get("avg_assists"),
    }
    advanced = {
        "avg_entry_rate": contribution.get("avg_entry_rate"),
        "avg_entry_success_rate": contribution.get("avg_entry_success_rate"),
        "avg_first_kills": contribution.get("avg_first_kills"),
        "avg_utility_usage_per_round": None,
        "avg_utility_damage_per_round": contribution.get("avg_utility_damage_per_round"),
        "avg_utility_damage": contribution.get("avg_utility_damage"),
        "avg_flash_success_rate": contribution.get("avg_flash_success_rate"),
        "avg_enemies_flashed": contribution.get("avg_enemies_flashed"),
        "avg_sniper_kills": contribution.get("avg_sniper_kills"),
        "avg_mvp_count": None,
        "avg_clutch_kills": contribution.get("avg_clutch_kills"),
        "avg_1v1_win_rate": None,
        "avg_1v2_win_rate": None,
    }
    return _role_scores(summary, advanced)


def _player_contribution_role(contribution: Dict[str, Any]) -> str:
    return _estimate_role(_player_contribution_role_scores(contribution))


def _stack_quality_weight(stack_size: Optional[int]) -> float:
    if stack_size is None:
        return 0.6
    if stack_size >= 5:
        return 1.0
    if stack_size == 4:
        return 0.82
    if stack_size == 3:
        return 0.58
    return 0.35


def _team_rounds_from_score(score: Any, faction: Optional[str]) -> tuple[Optional[int], Optional[int]]:
    if not isinstance(score, dict) or not faction:
        return None, None

    team_score = _to_float(score.get(faction))
    opponent_scores = [_to_float(value) for key, value in score.items() if key != faction]
    opponent_scores = [value for value in opponent_scores if value is not None]
    if team_score is None or not opponent_scores:
        return None, None

    return int(team_score), int(opponent_scores[0])


def _round_result_profile(score: Any, faction: Optional[str], result: Optional[str]) -> Dict[str, Any]:
    team_rounds, opponent_rounds = _team_rounds_from_score(score, faction)
    round_diff = team_rounds - opponent_rounds if team_rounds is not None and opponent_rounds is not None else None
    abs_diff = abs(round_diff) if round_diff is not None else None
    return {
        "team_rounds": team_rounds,
        "opponent_rounds": opponent_rounds,
        "round_diff": round_diff,
        "is_close_match": abs_diff is not None and abs_diff <= 3,
        "is_stomp": abs_diff is not None and abs_diff >= 7,
        "is_close_loss": result == "loss" and abs_diff is not None and abs_diff <= 3,
        "is_stomp_loss": result == "loss" and abs_diff is not None and abs_diff >= 7,
        "is_close_win": result == "win" and abs_diff is not None and abs_diff <= 3,
        "is_stomp_win": result == "win" and abs_diff is not None and abs_diff >= 7,
    }


def _consistency_profile(kd_values: List[Optional[float]], adr_values: List[Optional[float]]) -> Dict[str, Any]:
    kd_values = [value for value in kd_values if value is not None]
    adr_values = [value for value in adr_values if value is not None]
    if len(kd_values) < 3 and len(adr_values) < 3:
        return {
            "consistency_score": None,
            "consistency_label": "limited_sample",
            "ceiling_score": None,
            "floor_score": None,
        }

    score_parts = []
    if len(kd_values) >= 3:
        kd_avg = sum(kd_values) / len(kd_values)
        kd_stddev = (sum((value - kd_avg) ** 2 for value in kd_values) / len(kd_values)) ** 0.5
        score_parts.append(max(0, 100 - (kd_stddev * 70)))
    if len(adr_values) >= 3:
        adr_avg = sum(adr_values) / len(adr_values)
        adr_stddev = (sum((value - adr_avg) ** 2 for value in adr_values) / len(adr_values)) ** 0.5
        score_parts.append(max(0, 100 - (adr_stddev * 1.35)))

    consistency_score = round(sum(score_parts) / len(score_parts), 2) if score_parts else None
    ceiling_score = round(max(adr_values), 2) if adr_values else round(max(kd_values), 2) if kd_values else None
    floor_score = round(min(adr_values), 2) if adr_values else round(min(kd_values), 2) if kd_values else None
    if consistency_score is None:
        label = "limited_sample"
    elif consistency_score >= 75:
        label = "stable"
    elif ceiling_score is not None and floor_score is not None and ceiling_score - floor_score >= 30:
        label = "volatile"
    else:
        label = "swing"

    return {
        "consistency_score": consistency_score,
        "consistency_label": label,
        "ceiling_score": ceiling_score,
        "floor_score": floor_score,
    }


def _aim_impact_profile(hs_percent: Optional[float], adr: Optional[float], kd: Optional[float], entry_success: Optional[float]) -> Dict[str, Any]:
    hs = _percent_number(hs_percent)
    entry = _percent_number(entry_success)
    if hs is None:
        return {"profile": "limited_sample", "note": "Headshot data is limited."}
    if hs >= 50 and (adr or 0) >= 78 and (kd or 0) >= 1.05:
        profile = "strong rifle impact"
        note = "High HS% is paired with strong damage and KD."
    elif hs >= 50 and (adr is not None and adr < 72):
        profile = "accurate but low damage"
        note = "HS% is high, but ADR is not converting into enough damage impact."
    elif hs < 38 and entry is not None and entry < 45:
        profile = "first-contact aim risk"
        note = "Low HS% and weak entry success can hurt opening duels."
    elif hs >= 48:
        profile = "aim-reliable"
        note = "HS% is a useful rifle signal, but impact depends on ADR and conversion."
    else:
        profile = "balanced aim"
        note = "No extreme aim profile detected."

    return {"profile": profile, "note": note}


def _flash_impact_profile(
    flash_success: Optional[float],
    enemies_flashed: Optional[float],
    entry_success: Optional[float],
) -> Dict[str, Any]:
    flash = _percent_number(flash_success)
    entry = _percent_number(entry_success)
    volume = enemies_flashed
    if flash is None and volume is None:
        return {"profile": "limited_sample", "conversion": "unknown", "note": "Flash data is limited."}

    high_volume = volume is not None and volume >= 8
    high_success = flash is not None and flash >= 45
    low_success = flash is not None and flash < 35
    good_entry = entry is not None and entry >= 50
    poor_entry = entry is not None and entry < 45

    if high_volume and high_success:
        profile = "high flash impact"
    elif high_volume and low_success:
        profile = "high volume, low precision"
    elif high_success:
        profile = "efficient flasher"
    elif low_success:
        profile = "needs better flash timing"
    else:
        profile = "moderate flash impact"

    if high_volume and good_entry:
        conversion = "converted"
        note = "Flash volume is helping opening duels convert."
    elif high_volume and poor_entry:
        conversion = "not converted"
        note = "Flash volume is present, but entries are not converting; timing or trade spacing may be the issue."
    elif not high_volume and poor_entry:
        conversion = "undersupported"
        note = "Entry success is weak and flash volume is low."
    else:
        conversion = "neutral"
        note = "Flash-to-entry conversion is not clearly dominant."

    return {"profile": profile, "conversion": conversion, "note": note}


def _map_role_summary(players: List[Dict[str, Any]]) -> Dict[str, Any]:
    def top_by_role(role: str) -> Optional[str]:
        candidates = [
            player
            for player in players
            if player.get("estimated_role") == role or (role == "entry fragger" and player.get("role_scores", {}).get("entry"))
        ]
        if role == "entry fragger":
            candidates.sort(key=lambda player: player.get("role_scores", {}).get("entry") or 0, reverse=True)
        else:
            score_key = "entry" if role == "entry fragger" else role
            candidates.sort(key=lambda player: player.get("role_scores", {}).get(score_key) or 0, reverse=True)
        return candidates[0].get("nickname") if candidates else None

    roles = {}
    for player in players:
        role = player.get("estimated_role") or "hybrid"
        roles[role] = roles.get(role, 0) + 1

    warnings = []
    if not top_by_role("entry fragger"):
        warnings.append("No clear map entry profile.")
    if not top_by_role("support"):
        warnings.append("No clear map support profile.")

    return {
        "roles": roles,
        "primary_entry": top_by_role("entry fragger"),
        "primary_support": top_by_role("support"),
        "primary_awper": top_by_role("awper"),
        "primary_lurker": top_by_role("lurker"),
        "warnings": warnings,
    }


def _team_map_sample_quality(matches: int) -> str:
    if matches < 3:
        return "low_sample"
    if matches <= 5:
        return "medium_sample"
    return "reliable_sample"


def _team_map_confidence(matches: int, available_fields: int = 0, total_fields: int = 8) -> float:
    sample_score = min(matches / 6, 1) * 65
    field_score = (available_fields / total_fields) * 35 if total_fields else 0
    return round(min(100, sample_score + field_score), 2)


def _team_map_status(map_stat: Dict[str, Any]) -> str:
    matches = map_stat.get("matches") or 0
    winrate = _percent_number(map_stat.get("winrate"))
    avg_kd = map_stat.get("avg_kd")
    avg_adr = map_stat.get("avg_adr")

    if matches < 3:
        return "Low sample"
    if (winrate is not None and winrate >= 60) or ((avg_kd or 0) >= 1.08 and (avg_adr or 0) >= 78):
        return "Strong map"
    if (winrate is not None and winrate <= 40) or ((avg_kd or 1) < 0.92 and (avg_adr or 100) < 70):
        return "Weak map"
    return "Stable"


def _team_map_playstyle_hint(map_stat: Dict[str, Any], overall: Dict[str, Any]) -> str:
    entry_success = _percent_number(map_stat.get("avg_entry_success"))
    flash_success = _percent_number(map_stat.get("avg_flash_success"))
    utility_damage = map_stat.get("avg_utility_damage")
    overall_utility = overall.get("team_avg_utility_damage")
    avg_adr = map_stat.get("avg_adr")
    avg_kd = map_stat.get("avg_kd")
    hs_percent = _percent_number(map_stat.get("avg_hs_percent"))
    enemies_flashed = map_stat.get("avg_enemies_flashed")

    if utility_damage is not None and overall_utility is not None and utility_damage >= overall_utility * 1.12:
        return "utility-heavy"
    if enemies_flashed is not None and enemies_flashed >= 8 and flash_success is not None and flash_success >= 45:
        return "flash impact"
    if entry_success is not None and entry_success >= 55:
        return "strong openings"
    if enemies_flashed is not None and enemies_flashed >= 8:
        return "flash-heavy support"
    if hs_percent is not None and hs_percent >= 50 and avg_adr is not None and avg_adr >= 78:
        return "rifle impact"
    if entry_success is not None and entry_success < 45 and avg_adr is not None and avg_adr >= 75:
        return "passive defaults"
    if entry_success is not None and entry_success < 42:
        return "weak entry success"
    if avg_adr is not None and avg_adr >= 80 and avg_kd is not None and avg_kd >= 1.05:
        return "strong fighting impact"
    return "balanced"


def _build_team_map_insights(map_stat: Dict[str, Any], overall: Dict[str, Any]) -> Dict[str, List[str]]:
    strengths = []
    weaknesses = []
    recommendations = []
    label = map_stat.get("label") or _format_map_name(map_stat.get("map"))
    winrate = _percent_number(map_stat.get("winrate"))
    overall_winrate = _percent_number(overall.get("winrate"))
    avg_kd = map_stat.get("avg_kd")
    avg_adr = map_stat.get("avg_adr")
    overall_adr = overall.get("team_avg_adr")
    hs_percent = _percent_number(map_stat.get("avg_hs_percent"))
    entry_success = _percent_number(map_stat.get("avg_entry_success"))
    flash_success = _percent_number(map_stat.get("avg_flash_success"))
    utility_damage = map_stat.get("avg_utility_damage")
    overall_utility = overall.get("team_avg_utility_damage")
    enemies_flashed = map_stat.get("avg_enemies_flashed")
    round_diff = map_stat.get("avg_round_diff")
    close_losses = map_stat.get("close_losses") or 0
    stomp_losses = map_stat.get("stomp_losses") or 0

    if winrate is not None and overall_winrate is not None:
        delta = round(winrate - overall_winrate, 1)
        if delta >= 10:
            strengths.append(f"{label} is {delta:+g}% winrate above your stack average.")
        elif delta <= -10:
            weaknesses.append(f"{label} is {delta:+g}% winrate below your stack average.")

    if avg_adr is not None and overall_adr is not None:
        delta = round(avg_adr - overall_adr, 1)
        if delta >= 5:
            strengths.append(f"Team ADR is strong on {label}: {avg_adr} average.")
        elif delta <= -5:
            weaknesses.append(f"Team ADR drops on {label}: {avg_adr} average.")

    if utility_damage is not None and overall_utility is not None:
        if utility_damage >= overall_utility * 1.12:
            strengths.append(f"Strong utility damage on {label}: {utility_damage} average.")
        elif utility_damage <= overall_utility * 0.85:
            weaknesses.append(f"Utility impact is low on {label}: {utility_damage} average.")

    if entry_success is not None:
        if entry_success >= 55:
            strengths.append(f"Opening duels convert well on {label}: {format_ratio_as_percent(entry_success)} entry success.")
        elif entry_success < 45:
            weaknesses.append(f"Weak opening duels on {label}: {format_ratio_as_percent(entry_success)} entry success.")

    if flash_success is not None:
        if flash_success >= 45:
            strengths.append(f"Flash success is solid on {label}: {format_ratio_as_percent(flash_success)}.")
        elif flash_success < 35:
            weaknesses.append(f"Flash timing is weak on {label}: {format_ratio_as_percent(flash_success)} success.")

    if enemies_flashed is not None:
        if enemies_flashed >= 8:
            strengths.append(f"Flash volume is active on {label}: {enemies_flashed} enemies flashed on average.")
        elif entry_success is not None and entry_success < 45:
            weaknesses.append(f"Entry duels on {label} are undersupported by flash volume.")

    if enemies_flashed is not None and entry_success is not None:
        if enemies_flashed >= 8 and entry_success >= 50:
            strengths.append(f"Flash-to-entry conversion is working on {label}.")
        elif enemies_flashed >= 8 and entry_success < 45:
            weaknesses.append(f"{label} has flash volume, but entries are not converting.")
            recommendations.append(f"Review flash timing and trade spacing on {label}; utility is present but not converting.")

    if hs_percent is not None:
        if hs_percent >= 50 and avg_adr is not None and avg_adr >= 78:
            strengths.append(f"Rifle impact is strong on {label}: {format_ratio_as_percent(hs_percent)} HS with {avg_adr} ADR.")
        elif hs_percent >= 50 and avg_adr is not None and avg_adr < 72:
            weaknesses.append(f"{label} has high HS% but low damage conversion.")

    if round_diff is not None:
        if round_diff >= 3:
            strengths.append(f"Round differential is positive on {label}: {round_diff:+g}.")
        elif round_diff <= -3:
            weaknesses.append(f"Round differential is negative on {label}: {round_diff:+g}.")
    if close_losses:
        recommendations.append(f"{label} has {close_losses} close loss(es); review late-round conversion before hard-banning it.")
    if stomp_losses:
        weaknesses.append(f"{label} has {stomp_losses} heavy loss(es), which is a stronger veto warning.")

    if avg_kd is not None:
        if avg_kd >= 1.08:
            strengths.append(f"Team KD is positive on {label}: {avg_kd}.")
        elif avg_kd < 0.95:
            weaknesses.append(f"Team KD is under pressure on {label}: {avg_kd}.")

    if winrate is not None and winrate < 45 and avg_kd is not None and avg_kd >= 1:
        recommendations.append(f"{label} has acceptable KD but poor winrate; review round conversion and late-round calls.")
    if entry_success is not None and entry_success < 45:
        recommendations.append(f"Use clearer flash timings and trade spacing before first contact on {label}.")
    if utility_damage is not None and overall_utility is not None and utility_damage <= overall_utility * 0.85:
        recommendations.append(f"Add more set utility on {label}; current utility damage is below your stack baseline.")
    if winrate is not None and winrate >= 60 and (map_stat.get("matches") or 0) >= 3:
        recommendations.append(f"Keep {label} in the active pool when veto allows it.")

    return {
        "strengths": strengths or ["No major strength detected yet."],
        "weaknesses": weaknesses or ["No major weakness detected yet."],
        "recommendations": recommendations or ["Collect more full-stack games here before making major veto decisions."],
    }


def _lineup_key(players: List[Dict[str, Any]]) -> tuple[str, ...]:
    return tuple(sorted(player["nickname"] for player in players if player.get("nickname")))


def _top_lineups(counter: Dict[tuple[str, ...], int], limit: int = 5) -> List[Dict[str, Any]]:
    return [
        {"players": list(players), "matches": matches}
        for players, matches in sorted(counter.items(), key=lambda item: item[1], reverse=True)[:limit]
    ]


def _build_core_lineup_analysis(matches: List[Dict[str, Any]], total_matches: int) -> Dict[str, Any]:
    teammate_counter: Dict[tuple[str, ...], int] = {}
    fourman_counter: Dict[tuple[str, ...], int] = {}
    fiveman_counter: Dict[tuple[str, ...], int] = {}

    for match in matches:
        detected_players = match.get("players_detected_in_match", [])
        detected_names = [player["nickname"] for player in detected_players if player.get("nickname")]

        for pair in combinations(sorted(detected_names), 2):
            teammate_counter[pair] = teammate_counter.get(pair, 0) + 1

        if len(detected_names) >= 4:
            for lineup in combinations(sorted(detected_names), 4):
                fourman_counter[lineup] = fourman_counter.get(lineup, 0) + 1

        if len(detected_names) >= 5:
            lineup = tuple(sorted(detected_names))
            fiveman_counter[lineup] = fiveman_counter.get(lineup, 0) + 1

    stack_frequency = {
        "full_stack": sum(1 for match in matches if match.get("detected_stack_size") == 5),
        "near_full_stack": sum(1 for match in matches if match.get("detected_stack_size") == 4),
        "core_stack": sum(1 for match in matches if match.get("detected_stack_size") == 3),
    }
    stack_frequency["mixed_stack"] = stack_frequency["near_full_stack"] + stack_frequency["core_stack"]
    stack_frequency["total"] = total_matches

    return {
        "most_common_teammates": _top_lineups(teammate_counter),
        "most_common_4man": _top_lineups(fourman_counter),
        "most_common_5man": _top_lineups(fiveman_counter),
        "stack_frequency": stack_frequency,
    }


def _combination_sample_quality(size: int, matches: int) -> str:
    minimums = {2: 5, 3: 4, 4: 3, 5: 3}
    minimum = minimums.get(size, 3)

    if matches < minimum + 2:
        return "low_sample"
    if matches < minimum * 2:
        return "medium_sample"
    return "reliable_sample"


def _combination_score(
    winrate: Optional[float],
    avg_team_kd: Optional[float],
    avg_team_adr: Optional[float],
    avg_entry_success: Optional[float],
    avg_utility_damage: Optional[float],
    matches: int,
    size: int,
) -> float:
    score = 0.0
    score += ((winrate or 0) / 100) * 45
    score += min(max((avg_team_kd or 0) / 1.25, 0), 1) * 18
    score += min(max((avg_team_adr or 0) / 90, 0), 1) * 14
    score += min(max((avg_entry_success or 0) / 65, 0), 1) * 13
    score += min(max((avg_utility_damage or 0) / max(size * 55, 1), 0), 1) * 10
    score += min(matches / max({2: 10, 3: 8, 4: 6, 5: 6}.get(size, 6), 1), 1) * 8
    return round(min(score, 100), 2)


def _combination_map_splits(matches: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    buckets: Dict[str, Dict[str, Any]] = {}

    for match in matches:
        map_name = match.get("map")
        if not is_valid_map_name(map_name):
            continue

        bucket = buckets.setdefault(
            map_name,
            {"map": map_name, "label": _format_map_name(map_name), "matches": 0, "wins": 0, "losses": 0},
        )
        bucket["matches"] += 1
        if match.get("result") == "win":
            bucket["wins"] += 1
        elif match.get("result") == "loss":
            bucket["losses"] += 1

    map_items = []
    for bucket in buckets.values():
        known_results = bucket["wins"] + bucket["losses"]
        map_items.append(
            {
                **bucket,
                "winrate": round((bucket["wins"] / known_results) * 100, 2) if known_results else None,
            }
        )

    best = sorted(
        map_items,
        key=lambda item: (item.get("winrate") or 0, item.get("matches") or 0),
        reverse=True,
    )[:3]
    worst = sorted(
        map_items,
        key=lambda item: (item.get("winrate") if item.get("winrate") is not None else 100, -(item.get("matches") or 0)),
    )[:3]
    return best, worst


def _build_synergy_item(players: tuple[str, ...], matches: List[Dict[str, Any]]) -> Dict[str, Any]:
    wins = sum(1 for match in matches if match.get("result") == "win")
    losses = sum(1 for match in matches if match.get("result") == "loss")
    known_results = wins + losses
    winrate = round((wins / known_results) * 100, 2) if known_results else None
    best_maps, worst_maps = _combination_map_splits(matches)
    avg_team_kd = _average([match.get("team_kd") for match in matches])
    avg_team_adr = _average([match.get("team_adr") for match in matches])
    avg_entry_success = _average([match.get("team_entry_success") for match in matches])
    avg_utility_damage = _average([match.get("team_utility_damage") for match in matches])

    return {
        "players": list(players),
        "matches": len(matches),
        "wins": wins,
        "losses": losses,
        "winrate": winrate,
        "avg_team_kd": avg_team_kd,
        "avg_team_adr": avg_team_adr,
        "avg_entry_success": avg_entry_success,
        "avg_utility_damage": avg_utility_damage,
        "best_maps": best_maps,
        "worst_maps": worst_maps,
        "synergy_score": _combination_score(
            winrate,
            avg_team_kd,
            avg_team_adr,
            avg_entry_success,
            avg_utility_damage,
            len(matches),
            len(players),
        ),
        "sample_quality": _combination_sample_quality(len(players), len(matches)),
    }


def _combination_badges(item: Dict[str, Any]) -> List[str]:
    badges = []
    if (item.get("sample_quality") or "") == "low_sample":
        badges.append("Low sample")
    if len(item.get("players") or []) >= 3 and item.get("matches", 0) >= 5:
        badges.append("Stable core")
    if (item.get("synergy_score") or 0) >= 72 and (item.get("winrate") or 0) >= 55:
        badges.append("Strong synergy")
    if (item.get("winrate") is not None and item.get("winrate") < 45) or (item.get("avg_team_kd") or 1) < 0.95:
        badges.append("Risky")
    return badges


def _sort_best_synergy(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        items,
        key=lambda item: (item.get("synergy_score") or 0, item.get("winrate") or 0, item.get("matches") or 0),
        reverse=True,
    )


def _sort_worst_synergy(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(
        items,
        key=lambda item: (
            item.get("winrate") if item.get("winrate") is not None else 100,
            item.get("synergy_score") or 0,
            -(item.get("matches") or 0),
        ),
    )


def _lineup_label(item: Optional[Dict[str, Any]]) -> str:
    if not item:
        return "No lineup"
    return ", ".join(item.get("players") or [])


def _player_effect_note(
    contributions: List[Dict[str, Any]],
    recommended_core: Optional[Dict[str, Any]],
    baseline_entry: Optional[float],
) -> Optional[str]:
    if not contributions or not recommended_core:
        return None

    core_players = set(recommended_core.get("players") or [])
    outside_players = [player for player in contributions if player.get("nickname") not in core_players]
    if not outside_players:
        return None

    candidate = max(outside_players, key=lambda player: player.get("avg_utility_damage") or 0)
    utility = candidate.get("avg_utility_damage")
    entry = candidate.get("avg_entry_success_rate")

    if utility is not None and entry is not None and baseline_entry is not None and entry < baseline_entry:
        return (
            f"{candidate.get('nickname')} improves utility output but lowers entry success "
            f"relative to the recommended core."
        )

    return None


def build_team_synergy(team_summary: Dict[str, Any]) -> Dict[str, Any]:
    recent_matches = team_summary.get("recent_matches", [])
    combination_matches: Dict[int, Dict[tuple[str, ...], List[Dict[str, Any]]]] = {2: {}, 3: {}, 4: {}, 5: {}}
    minimums = {2: 5, 3: 4, 4: 3, 5: 3}

    for match in recent_matches:
        detected_players = [
            player.get("nickname")
            for player in match.get("players_detected_in_match", [])
            if player.get("nickname")
        ]
        unique_players = sorted(set(detected_players))

        for size in (2, 3, 4, 5):
            if len(unique_players) < size:
                continue
            for combo in combinations(unique_players, size):
                combination_matches[size].setdefault(combo, []).append(match)

    grouped: Dict[int, List[Dict[str, Any]]] = {}
    for size, combos in combination_matches.items():
        grouped[size] = []
        for players, matches in combos.items():
            if len(matches) < minimums[size]:
                continue
            item = _build_synergy_item(players, matches)
            item["badges"] = _combination_badges(item)
            grouped[size].append(item)
        grouped[size] = _sort_best_synergy(grouped[size])

    duos = grouped[2]
    trios = grouped[3]
    fourman = grouped[4]
    full_stack = grouped[5]
    strongest_pairing = duos[0] if duos else None
    weakest_pairing = _sort_worst_synergy(duos)[0] if duos else None
    most_stable_core = max(trios + fourman, key=lambda item: item.get("matches") or 0, default=None)
    recommended_core = (fourman[0] if fourman else trios[0] if trios else strongest_pairing)
    full_stack_summary = full_stack[0] if full_stack else None
    risky_lineups = [
        item
        for item in _sort_worst_synergy(duos + trios + fourman)
        if "Risky" in item.get("badges", []) or (item.get("winrate") is not None and item.get("winrate") < 45)
    ][:5]
    most_played = sorted(
        duos + trios + fourman + full_stack,
        key=lambda item: (item.get("matches") or 0, item.get("synergy_score") or 0),
        reverse=True,
    )[:8]

    recommendations = []
    if strongest_pairing:
        recommendations.append(
            f"{' + '.join(strongest_pairing['players'])} have the highest duo score across "
            f"{strongest_pairing['matches']} matches."
        )
    if fourman:
        recommendations.append(
            f"The 4-man core {_lineup_label(fourman[0])} performs better than other variants."
        )
    effect_note = _player_effect_note(
        team_summary.get("player_contributions", []),
        recommended_core,
        recommended_core.get("avg_entry_success") if recommended_core else None,
    )
    if effect_note:
        recommendations.append(effect_note)
    if risky_lineups:
        recommendations.append(
            f"Review {_lineup_label(risky_lineups[0])}; this lineup has the weakest conversion in the current sample."
        )
    if not recommendations:
        recommendations.append("Not enough qualified lineup samples yet. Use core-stack mode and collect more shared matches.")

    api_usage = team_summary.get("debug_metadata", {}).get("api_usage", {})
    cache_metadata = team_summary.get("team_cache_metadata", {})

    faceit_requests_used = cache_metadata.get(
        "faceit_requests_used",
        api_usage.get("faceit_requests_used", 0),
    )
    match_cache_hits = cache_metadata.get("match_cache_hits", api_usage.get("match_cache_hits", 0))
    served_from_cache = bool(cache_metadata.get("served_from_team_cache"))

    return {
        "team_name": team_summary.get("team_name"),
        "matches_analyzed": team_summary.get("matches_analyzed"),
        "combination_minimums": {"duos": 5, "trios": 4, "four_player_lineups": 3, "five_stack": 3},
        "duos": duos,
        "trios": trios,
        "four_player_lineups": fourman,
        "full_stack": full_stack,
        "summaries": {
            "best_duos": duos[:5],
            "worst_duos": _sort_worst_synergy(duos)[:5],
            "best_trios": trios[:5],
            "best_4man_lineups": fourman[:5],
            "full_stack_summary": full_stack_summary,
            "most_played_combinations": most_played,
        },
        "insights": {
            "strongest_pairing": strongest_pairing,
            "weakest_pairing": weakest_pairing,
            "most_stable_core": most_stable_core,
            "recommended_core_lineup": recommended_core,
            "risky_lineups": risky_lineups,
            "synergy_recommendations": recommendations,
        },
        "api_usage": {
            "faceit_requests_used": faceit_requests_used,
            "match_cache_hits": match_cache_hits,
            "served_from_cache": served_from_cache,
        },
        "faceit_requests_used": faceit_requests_used,
        "match_cache_hits": match_cache_hits,
        "served_from_cache": served_from_cache,
    }


def build_team_summary(
    team_name: str,
    requested_players: List[str],
    player_profiles: List[Dict[str, Any]],
    anchor_match_history: Dict[str, Any],
    match_details_by_id: Dict[str, Dict[str, Any]],
    match_stats_by_id: Dict[str, Dict[str, Any]],
    strict_full_stack: bool = True,
    minimum_players_together: int = 5,
    stack_detection_mode: str = "strict_full_stack",
    discovery_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    player_ids = {profile.get("player_id") for profile in player_profiles if profile.get("player_id")}
    player_by_id = {profile.get("player_id"): profile for profile in player_profiles if profile.get("player_id")}
    nickname_by_id = {
        profile.get("player_id"): profile.get("nickname") or requested_players[index]
        for index, profile in enumerate(player_profiles)
        if profile.get("player_id")
    }
    parsed_matches = []
    map_buckets: Dict[str, Dict[str, Any]] = {}
    player_buckets: Dict[str, Dict[str, Any]] = {
        player_id: {
            "nickname": nickname_by_id.get(player_id),
            "matches": 0,
            "kills": [],
            "deaths": [],
            "assists": [],
            "kd": [],
            "adr": [],
            "hs_percent": [],
            "entry_rate": [],
            "entry_success_rate": [],
            "first_kills": [],
            "flash_success_rate": [],
            "utility_damage": [],
            "enemies_flashed": [],
            "clutch_kills": [],
            "sniper_kills": [],
        }
        for player_id in player_ids
    }
    result_sequence = []
    discovery_metadata = dict(discovery_metadata or {})

    for anchor_match in anchor_match_history.get("items", []):
        match_id = anchor_match.get("match_id")
        match_details = match_details_by_id.get(match_id)
        match_stats = match_stats_by_id.get(match_id)

        if not match_id or not match_details or not match_stats:
            discovery_metadata["excluded_due_to_missing_stats"] = (
                discovery_metadata.get("excluded_due_to_missing_stats", 0) + 1
            )
            continue

        detection = anchor_match.get("_stack_detection") or _team_stack_detection(
            match_details,
            player_ids,
            5 if strict_full_stack else minimum_players_together,
        )
        if not detection:
            continue

        faction = detection["faction"]
        detected_player_ids = [
            profile.get("player_id")
            for profile in player_profiles
            if profile.get("player_id") in set(detection["players_detected_in_match"])
        ]
        team_player_numbers = []
        team_advanced_numbers = []
        missing_player_stats = False

        for player_id in detected_player_ids:
            nickname = nickname_by_id.get(player_id, "")
            player_match_stats = _find_player_match_stats(match_stats, player_id, nickname)
            if player_match_stats is None:
                missing_player_stats = True
                break

            numbers = _extract_player_numbers(player_match_stats)
            advanced_numbers = _extract_advanced_numbers(player_match_stats)
            team_player_numbers.append((player_id, numbers))
            team_advanced_numbers.append((player_id, advanced_numbers))

        if missing_player_stats:
            discovery_metadata["excluded_due_to_missing_stats"] = (
                discovery_metadata.get("excluded_due_to_missing_stats", 0) + 1
            )
            continue

        result = _match_result(match_details, faction) or "unknown"
        map_name = _extract_map(match_details, match_stats)
        date = _date_from_finished_at(match_details.get("finished_at") or anchor_match.get("finished_at"))
        score = _team_match_score(match_details)
        round_profile = _round_result_profile(score, faction, result)
        team_kills = sum(value for _, numbers in team_player_numbers if (value := numbers["kills"]) is not None)
        team_deaths = sum(value for _, numbers in team_player_numbers if (value := numbers["deaths"]) is not None)
        team_assists = sum(value for _, numbers in team_player_numbers if (value := numbers["assists"]) is not None)
        team_kd = round(team_kills / team_deaths, 2) if team_deaths else (float(team_kills) if team_kills else None)
        team_adr = _average([numbers["adr"] for _, numbers in team_player_numbers])
        team_hs = _average([numbers["hs_percent"] for _, numbers in team_player_numbers])
        team_entry_rate = _average([advanced["entry_rate"] for _, advanced in team_advanced_numbers])
        team_entry_success = _average([advanced["entry_success_rate"] for _, advanced in team_advanced_numbers])
        team_flash_success = _average([advanced["flash_success_rate"] for _, advanced in team_advanced_numbers])
        team_utility_damage = sum(
            value for _, advanced in team_advanced_numbers if (value := advanced["utility_damage"]) is not None
        )
        team_enemies_flashed = sum(
            value for _, advanced in team_advanced_numbers if (value := advanced["enemies_flashed"]) is not None
        )

        parsed_matches.append(
            {
                "match_id": match_id,
                "date": date,
                "map": map_name,
                "faction": faction,
                "result": result,
                "score": score,
                **round_profile,
                "players_detected_in_match": [
                    {
                        "player_id": player_id,
                        "nickname": nickname_by_id.get(player_id),
                    }
                    for player_id in detection["players_detected_in_match"]
                ],
                "detected_stack_size": detection["detected_stack_size"],
                "stack_quality": detection["stack_quality"],
                "team_kills": team_kills,
                "team_deaths": team_deaths,
                "team_assists": team_assists,
                "team_kd": team_kd,
                "team_adr": team_adr,
                "team_hs_percent": team_hs,
                "team_entry_rate": team_entry_rate,
                "team_entry_success": team_entry_success,
                "team_flash_success": team_flash_success,
                "team_utility_damage": _round_or_none(team_utility_damage),
                "team_enemies_flashed": _round_or_none(team_enemies_flashed),
            }
        )
        result_sequence.append(result)

        for player_id, numbers in team_player_numbers:
            bucket = player_buckets[player_id]
            bucket["matches"] += 1
            for key in ("kills", "deaths", "assists", "kd", "adr", "hs_percent"):
                bucket[key].append(numbers[key])

        for player_id, advanced_numbers in team_advanced_numbers:
            bucket = player_buckets[player_id]
            for key in (
                "entry_rate",
                "entry_success_rate",
                "first_kills",
                "flash_success_rate",
                "utility_damage",
                "enemies_flashed",
                "clutch_kills",
                "sniper_kills",
            ):
                bucket[key].append(advanced_numbers[key])

        if is_valid_map_name(map_name):
            if map_name not in map_buckets:
                map_buckets[map_name] = {
                    "map": map_name,
                    "matches": 0,
                    "wins": 0,
                    "losses": 0,
                    "team_kills": [],
                    "team_deaths": [],
                    "team_kd": [],
                    "team_adr": [],
                    "team_hs_percent": [],
                    "team_entry_success": [],
                    "team_flash_success": [],
                    "team_utility_damage": [],
                    "team_enemies_flashed": [],
                    "round_diff": [],
                    "stack_weight": [],
                    "weighted_win_points": [],
                    "full_stack_matches": 0,
                    "near_full_stack_matches": 0,
                    "close_losses": 0,
                    "stomp_losses": 0,
                    "close_wins": 0,
                    "stomp_wins": 0,
                    "players": {},
                }

            bucket = map_buckets[map_name]
            bucket["matches"] += 1
            if result == "win":
                bucket["wins"] += 1
            elif result == "loss":
                bucket["losses"] += 1
            bucket["team_kills"].append(team_kills)
            bucket["team_deaths"].append(team_deaths)
            bucket["team_kd"].append(team_kd)
            bucket["team_adr"].append(team_adr)
            bucket["team_hs_percent"].append(team_hs)
            bucket["team_entry_success"].append(team_entry_success)
            bucket["team_flash_success"].append(team_flash_success)
            bucket["team_utility_damage"].append(_round_or_none(team_utility_damage))
            bucket["team_enemies_flashed"].append(_round_or_none(team_enemies_flashed))
            bucket["round_diff"].append(round_profile["round_diff"])
            stack_weight = _stack_quality_weight(detection["detected_stack_size"])
            bucket["stack_weight"].append(stack_weight)
            bucket["weighted_win_points"].append(stack_weight if result == "win" else 0)
            if detection["detected_stack_size"] == 5:
                bucket["full_stack_matches"] += 1
            elif detection["detected_stack_size"] == 4:
                bucket["near_full_stack_matches"] += 1
            for flag, key in (
                ("is_close_loss", "close_losses"),
                ("is_stomp_loss", "stomp_losses"),
                ("is_close_win", "close_wins"),
                ("is_stomp_win", "stomp_wins"),
            ):
                if round_profile[flag]:
                    bucket[key] += 1

            advanced_by_id = {player_id: advanced for player_id, advanced in team_advanced_numbers}
            for player_id, numbers in team_player_numbers:
                player_map_bucket = bucket["players"].setdefault(
                    player_id,
                    {
                        "nickname": nickname_by_id.get(player_id),
                        "player_id": player_id,
                        "matches": 0,
                        "kd": [],
                        "adr": [],
                        "hs_percent": [],
                        "entry_rate": [],
                        "entry_success_rate": [],
                        "first_kills": [],
                        "flash_success_rate": [],
                        "utility_damage": [],
                        "enemies_flashed": [],
                        "clutch_kills": [],
                        "sniper_kills": [],
                    },
                )
                player_map_bucket["matches"] += 1
                for key in ("kd", "adr", "hs_percent"):
                    player_map_bucket[key].append(numbers[key])

                advanced_numbers = advanced_by_id.get(player_id, {})
                for key in (
                    "entry_rate",
                    "entry_success_rate",
                    "first_kills",
                    "flash_success_rate",
                    "utility_damage",
                    "enemies_flashed",
                    "clutch_kills",
                    "sniper_kills",
                ):
                    player_map_bucket[key].append(advanced_numbers.get(key))

    wins = sum(1 for match in parsed_matches if match["result"] == "win")
    losses = sum(1 for match in parsed_matches if match["result"] == "loss")
    known_results = wins + losses
    full_stack_detected = discovery_metadata.get("matches_with_5_requested_players", 0)
    four_stack_detected = full_stack_detected + discovery_metadata.get("matches_with_4_requested_players", 0)
    core_stack_detected = four_stack_detected + discovery_metadata.get("matches_with_3_requested_players", 0)
    detected_stack_matches = discovery_metadata.get(
        "flexible_stack_match_ids_found",
        full_stack_detected if minimum_players_together == 5 else four_stack_detected if minimum_players_together == 4 else core_stack_detected,
    )
    analyzed_matches_with_stats = len(parsed_matches)
    weighted_stack_confidence = None
    if parsed_matches:
        stack_weights = {
            5: 1.0,
            4: 0.82,
            3: 0.58,
        }
        weighted_stack_confidence = round(
            (sum(stack_weights.get(match.get("detected_stack_size"), 0) for match in parsed_matches) / len(parsed_matches))
            * 100,
            2,
        )
    overall_summary = {
        "winrate": round((wins / known_results) * 100, 2) if known_results else None,
        "team_avg_adr": _average([match["team_adr"] for match in parsed_matches]),
        "team_avg_utility_damage": _average([match["team_utility_damage"] for match in parsed_matches]),
    }
    map_stats = []
    team_map_breakdown = []

    for bucket in map_buckets.values():
        map_known_results = bucket["wins"] + bucket["losses"]
        player_insights = []

        for player_id, player_bucket in bucket["players"].items():
            player_map_contribution = {
                "nickname": player_bucket["nickname"],
                "player_id": player_id,
                "matches": player_bucket["matches"],
                "avg_kd": _average(player_bucket["kd"]),
                "avg_adr": _average(player_bucket["adr"]),
                "avg_hs_percent": _average(player_bucket["hs_percent"]),
                "avg_entry_rate": _average(player_bucket["entry_rate"]),
                "avg_entry_success_rate": _average(player_bucket["entry_success_rate"]),
                "avg_first_kills": _average(player_bucket["first_kills"]),
                "avg_flash_success_rate": _average(player_bucket["flash_success_rate"]),
                "avg_utility_damage": _average(player_bucket["utility_damage"]),
                "avg_enemies_flashed": _average(player_bucket["enemies_flashed"]),
                "avg_clutch_kills": _average(player_bucket["clutch_kills"]),
                "avg_sniper_kills": _average(player_bucket["sniper_kills"]),
            }
            player_map_contribution["role_scores"] = _player_contribution_role_scores(player_map_contribution)
            player_map_contribution["estimated_role"] = _player_contribution_role(player_map_contribution)
            player_map_contribution["role_confidence"] = _role_confidence(
                player_map_contribution["role_scores"],
                player_map_contribution["estimated_role"],
            )
            player_map_contribution["aim_impact"] = _aim_impact_profile(
                player_map_contribution.get("avg_hs_percent"),
                player_map_contribution.get("avg_adr"),
                player_map_contribution.get("avg_kd"),
                player_map_contribution.get("avg_entry_success_rate"),
            )
            player_map_contribution["flash_impact"] = _flash_impact_profile(
                player_map_contribution.get("avg_flash_success_rate"),
                player_map_contribution.get("avg_enemies_flashed"),
                player_map_contribution.get("avg_entry_success_rate"),
            )
            player_insights.append(player_map_contribution)

        _assign_team_relative_roles(player_insights)
        player_insights.sort(
            key=lambda item: requested_players.index(item["nickname"]) if item["nickname"] in requested_players else 999
        )

        map_stat = {
            "map": bucket["map"],
            "label": _format_map_name(bucket["map"]),
            "matches": bucket["matches"],
            "wins": bucket["wins"],
            "losses": bucket["losses"],
            "winrate": round((bucket["wins"] / map_known_results) * 100, 2) if map_known_results else None,
            "avg_team_kills": _average(bucket["team_kills"]),
            "avg_team_deaths": _average(bucket["team_deaths"]),
            "avg_kd": _average(bucket["team_kd"]),
            "avg_adr": _average(bucket["team_adr"]),
            "avg_hs_percent": _average(bucket["team_hs_percent"]),
            "avg_team_entry_success": _average(bucket["team_entry_success"]),
            "avg_team_flash_success": _average(bucket["team_flash_success"]),
            "avg_team_utility_damage": _average(bucket["team_utility_damage"]),
            "avg_team_enemies_flashed": _average(bucket["team_enemies_flashed"]),
            "avg_round_diff": _average(bucket["round_diff"]),
            "weighted_winrate": round((sum(bucket["weighted_win_points"]) / sum(bucket["stack_weight"])) * 100, 2)
            if sum(bucket["stack_weight"])
            else None,
            "full_stack_matches": bucket["full_stack_matches"],
            "near_full_stack_matches": bucket["near_full_stack_matches"],
            "close_losses": bucket["close_losses"],
            "stomp_losses": bucket["stomp_losses"],
            "close_wins": bucket["close_wins"],
            "stomp_wins": bucket["stomp_wins"],
        }
        available_fields = sum(
            1
            for key in (
                "winrate",
                "avg_kd",
                "avg_adr",
                "avg_hs_percent",
                "avg_team_entry_success",
                "avg_team_utility_damage",
                "avg_team_enemies_flashed",
            )
            if map_stat.get(key) is not None
        )
        insight_source = {
            **map_stat,
            "avg_entry_success": map_stat["avg_team_entry_success"],
            "avg_flash_success": map_stat["avg_team_flash_success"],
            "avg_utility_damage": map_stat["avg_team_utility_damage"],
            "avg_enemies_flashed": map_stat["avg_team_enemies_flashed"],
            "flash_impact": _flash_impact_profile(
                map_stat["avg_team_flash_success"],
                map_stat["avg_team_enemies_flashed"],
                map_stat["avg_team_entry_success"],
            ),
            "aim_impact": _aim_impact_profile(
                map_stat["avg_hs_percent"],
                map_stat["avg_adr"],
                map_stat["avg_kd"],
                map_stat["avg_team_entry_success"],
            ),
        }
        map_insights = _build_team_map_insights(insight_source, overall_summary)
        role_summary = _map_role_summary(player_insights)
        map_stats.append(map_stat)
        team_map_breakdown.append(
            {
                **insight_source,
                "status": _team_map_status(insight_source),
                "sample_quality": _team_map_sample_quality(bucket["matches"]),
                "confidence_score": _team_map_confidence(bucket["matches"], available_fields=available_fields),
                "playstyle_hint": _team_map_playstyle_hint(insight_source, overall_summary),
                "strengths": map_insights["strengths"],
                "weaknesses": map_insights["weaknesses"],
                "recommendations": map_insights["recommendations"],
                "role_summary": role_summary,
                "player_insights": player_insights,
            }
        )

    map_stats.sort(key=lambda item: item["matches"], reverse=True)
    team_map_breakdown.sort(key=lambda item: item["matches"], reverse=True)
    best_maps, worst_maps = _team_best_worst_maps(map_stats)
    player_contributions = []
    discovery_metadata["detected_stack_matches"] = detected_stack_matches
    discovery_metadata["analyzed_matches_with_stats"] = analyzed_matches_with_stats
    discovery_metadata["matches_analyzed"] = analyzed_matches_with_stats
    discovery_metadata["full_stack_detected"] = full_stack_detected
    discovery_metadata["four_stack_detected"] = four_stack_detected
    discovery_metadata["core_stack_detected"] = core_stack_detected
    message = None
    suggestion = None

    if discovery_metadata.get("flexible_stack_match_ids_found", discovery_metadata.get("full_stack_match_ids_found", 0)) == 0:
        message = "No stack matches found in selected history window."
        suggestion = "Try increasing per_player_limit or lowering the stack detection mode."

    for player_id, bucket in player_buckets.items():
        contribution = {
            "nickname": bucket["nickname"],
            "player_id": player_id,
            "matches": bucket["matches"],
            "avg_kills": _average(bucket["kills"]),
            "avg_deaths": _average(bucket["deaths"]),
            "avg_assists": _average(bucket["assists"]),
            "avg_kd": _average(bucket["kd"]),
            "avg_adr": _average(bucket["adr"]),
            "avg_hs_percent": _average(bucket["hs_percent"]),
            "avg_entry_rate": _average(bucket["entry_rate"]),
            "avg_entry_success_rate": _average(bucket["entry_success_rate"]),
            "avg_first_kills": _average(bucket["first_kills"]),
            "avg_flash_success_rate": _average(bucket["flash_success_rate"]),
            "avg_utility_damage": _average(bucket["utility_damage"]),
            "avg_enemies_flashed": _average(bucket["enemies_flashed"]),
            "avg_clutch_kills": _average(bucket["clutch_kills"]),
            "avg_sniper_kills": _average(bucket["sniper_kills"]),
        }
        contribution["role_scores"] = _player_contribution_role_scores(contribution)
        contribution["estimated_role"] = _player_contribution_role(contribution)
        contribution["role_confidence"] = _role_confidence(contribution["role_scores"], contribution["estimated_role"])
        contribution.update(_consistency_profile(bucket["kd"], bucket["adr"]))
        contribution["aim_impact"] = _aim_impact_profile(
            contribution.get("avg_hs_percent"),
            contribution.get("avg_adr"),
            contribution.get("avg_kd"),
            contribution.get("avg_entry_success_rate"),
        )
        contribution["flash_impact"] = _flash_impact_profile(
            contribution.get("avg_flash_success_rate"),
            contribution.get("avg_enemies_flashed"),
            contribution.get("avg_entry_success_rate"),
        )
        player_contributions.append(contribution)

    _assign_team_relative_roles(player_contributions)
    player_contributions.sort(key=lambda item: requested_players.index(item["nickname"]) if item["nickname"] in requested_players else 999)

    return {
        "team_name": team_name,
        "players": [
            {
                "nickname": profile.get("nickname") or requested_players[index],
                "player_id": profile.get("player_id"),
                "faceit_elo": profile.get("games", {}).get("cs2", {}).get("faceit_elo"),
                "skill_level": profile.get("games", {}).get("cs2", {}).get("skill_level"),
            }
            for index, profile in enumerate(player_profiles)
        ],
        "strict_full_stack": strict_full_stack,
        "message": message,
        "suggestion": suggestion,
        "debug_metadata": discovery_metadata,
        "detected_stack_matches": detected_stack_matches,
        "analyzed_matches_with_stats": analyzed_matches_with_stats,
        "matches_analyzed": analyzed_matches_with_stats,
        "excluded_due_to_missing_stats": discovery_metadata.get("excluded_due_to_missing_stats", 0),
        "excluded_due_to_wrong_team": discovery_metadata.get("excluded_due_to_wrong_team", 0),
        "full_stack_detected": full_stack_detected,
        "four_stack_detected": four_stack_detected,
        "core_stack_detected": core_stack_detected,
        "stack_detection_mode": stack_detection_mode,
        "minimum_players_together": minimum_players_together,
        "full_stack_matches": full_stack_detected,
        "four_stack_matches": four_stack_detected,
        "core_stack_matches": core_stack_detected,
        "weighted_confidence": weighted_stack_confidence,
        "core_lineup_analysis": _build_core_lineup_analysis(parsed_matches, len(parsed_matches)),
        "wins": wins,
        "losses": losses,
        "winrate": round((wins / known_results) * 100, 2) if known_results else None,
        "current_streak": _recent_streak(result_sequence),
        "best_maps": best_maps,
        "worst_maps": worst_maps,
        "map_stats": map_stats,
        "team_map_breakdown": team_map_breakdown,
        "team_avg_kills": _average([match["team_kills"] for match in parsed_matches]),
        "team_avg_deaths": _average([match["team_deaths"] for match in parsed_matches]),
        "team_avg_assists": _average([match["team_assists"] for match in parsed_matches]),
        "team_avg_kd": _average([match["team_kd"] for match in parsed_matches]),
        "team_avg_adr": _average([match["team_adr"] for match in parsed_matches]),
        "team_avg_hs_percent": _average([match["team_hs_percent"] for match in parsed_matches]),
        "team_avg_entry_rate": _average([match["team_entry_rate"] for match in parsed_matches]),
        "team_avg_entry_success": _average([match["team_entry_success"] for match in parsed_matches]),
        "team_avg_flash_success": _average([match["team_flash_success"] for match in parsed_matches]),
        "team_avg_utility_damage": _average([match["team_utility_damage"] for match in parsed_matches]),
        "team_avg_enemies_flashed": _average([match["team_enemies_flashed"] for match in parsed_matches]),
        "team_avg_round_diff": _average([match["round_diff"] for match in parsed_matches]),
        "close_losses": sum(1 for match in parsed_matches if match.get("is_close_loss")),
        "stomp_losses": sum(1 for match in parsed_matches if match.get("is_stomp_loss")),
        "close_wins": sum(1 for match in parsed_matches if match.get("is_close_win")),
        "stomp_wins": sum(1 for match in parsed_matches if match.get("is_stomp_win")),
        "player_contributions": player_contributions,
        "recent_matches": parsed_matches,
    }


def _player_name(player: Optional[Dict[str, Any]]) -> Optional[str]:
    return player.get("nickname") if player else None


def _sort_players_by(contributions: List[Dict[str, Any]], key: str, reverse: bool = True) -> List[Dict[str, Any]]:
    return sorted(
        [player for player in contributions if player.get(key) is not None],
        key=lambda player: player.get(key) or 0,
        reverse=reverse,
    )


def _build_entry_analysis(
    contributions: List[Dict[str, Any]],
    team_avg_entry_rate: Optional[float],
    team_avg_entry_success: Optional[float],
    dedicated_entry_players: List[Dict[str, Any]],
) -> Dict[str, Any]:
    by_entry_rate = _sort_players_by(contributions, "avg_entry_rate")
    by_entry_success = _sort_players_by(contributions, "avg_entry_success_rate")
    weakest_entry_candidates = [
        player
        for player in contributions
        if player.get("avg_entry_rate") is not None and player.get("avg_entry_success_rate") is not None
    ]
    weakest_entry_candidates.sort(
        key=lambda player: (
            player.get("avg_entry_success_rate") or 100,
            -(player.get("avg_entry_rate") or 0),
        )
    )
    highest_entry_rate_player = by_entry_rate[0] if by_entry_rate else None
    best_entry_success_player = by_entry_success[0] if by_entry_success else None
    weakest_entry_player = weakest_entry_candidates[0] if weakest_entry_candidates else None
    primary_entry = dedicated_entry_players[0] if dedicated_entry_players else highest_entry_rate_player
    recommendations = []

    if not dedicated_entry_players:
        problem_summary = "Your stack has no dedicated entry fragger."
        recommendations.append("Assign one player to take first-contact routes and one player to trade immediately.")
    elif highest_entry_rate_player and _percent_number(highest_entry_rate_player.get("avg_entry_success_rate")) is not None:
        success = _percent_number(highest_entry_rate_player.get("avg_entry_success_rate"))
        if success < 45:
            problem_summary = (
                f"{highest_entry_rate_player['nickname']} takes the most first-contact roles "
                "but entry success needs improvement."
            )
            recommendations.append(
                f"Give {highest_entry_rate_player['nickname']} more flash support before opening duels."
            )
        else:
            problem_summary = "Your first-contact volume and success are reasonably aligned."
    else:
        problem_summary = "Entry data is limited for this stack."

    if best_entry_success_player and highest_entry_rate_player and best_entry_success_player != highest_entry_rate_player:
        best_success = _percent_number(best_entry_success_player.get("avg_entry_success_rate"))
        best_rate = _percent_number(best_entry_success_player.get("avg_entry_rate"))
        if best_success is not None and best_success >= 55 and (best_rate is None or best_rate < 28):
            recommendations.append(
                f"{best_entry_success_player['nickname']} has strong entry success but lower entry volume; "
                "use them as a secondary trade or second-wave entry."
            )

    team_success = _percent_number(team_avg_entry_success)
    if team_success is not None and team_success < 45:
        recommendations.append(
            "Low team entry success is likely hurting T-side openings; avoid dry peeks and pair every entry with a flash."
        )

    if weakest_entry_player and _percent_number(weakest_entry_player.get("avg_entry_success_rate")) is not None:
        weak_success = _percent_number(weakest_entry_player.get("avg_entry_success_rate"))
        weak_rate = _percent_number(weakest_entry_player.get("avg_entry_rate"))
        if weak_success < 40 and weak_rate is not None and weak_rate >= 20:
            recommendations.append(
                f"Reduce {weakest_entry_player['nickname']}'s first-contact volume until entry success improves."
            )

    if not recommendations:
        recommendations.append("Keep entry roles stable and review lost rounds where the opening duel was untraded.")

    return {
        "primary_entry": _player_name(primary_entry),
        "best_entry_success_player": _player_name(best_entry_success_player),
        "highest_entry_rate_player": _player_name(highest_entry_rate_player),
        "weakest_entry_player": _player_name(weakest_entry_player),
        "team_avg_entry_rate": team_avg_entry_rate,
        "team_avg_entry_success": team_avg_entry_success,
        "entry_problem_summary": problem_summary,
        "entry_recommendations": recommendations,
    }


def _build_team_adjustments(
    team_summary: Dict[str, Any],
    suggested_maps: List[Dict[str, Any]],
    avoid_maps: List[Dict[str, Any]],
    entry_players: List[Dict[str, Any]],
    support_players: List[Dict[str, Any]],
    clutch_players: List[Dict[str, Any]],
    awper_players: List[Dict[str, Any]],
    sample_quality: str,
) -> Dict[str, Any]:
    primary_entry = entry_players[0] if entry_players else None
    trade_partner = entry_players[1] if len(entry_players) > 1 else None
    primary_support = support_players[0] if support_players else None
    secondary_support = support_players[1] if len(support_players) > 1 else None
    clutch_player = clutch_players[0] if clutch_players else None
    awper = awper_players[0] if awper_players else None
    tactical_adjustments = []
    map_pool_adjustments = []
    queue_advice = []

    if primary_entry:
        tactical_adjustments.append(f"Let {primary_entry['nickname']} take first contact on planned T-side routes.")
    else:
        tactical_adjustments.append("Pick a dedicated primary entry before queueing; do not rotate entry duty round by round.")

    if trade_partner:
        tactical_adjustments.append(f"Pair {trade_partner['nickname']} as the immediate trade behind the entry.")
    elif primary_entry:
        tactical_adjustments.append("Assign a fixed trade partner behind the primary entry.")

    if primary_support:
        tactical_adjustments.append(f"Use {primary_support['nickname']} as primary flash/support caller.")
    else:
        tactical_adjustments.append("Assign one support player to call flashes and smoke refreshes.")

    if suggested_maps:
        map_pool_adjustments.append(
            "Prioritize " + ", ".join(_format_map_name(map_item["map"]) for map_item in suggested_maps[:2]) + "."
        )
    else:
        map_pool_adjustments.append("Do not hard-prioritize maps until at least 3 full-stack matches exist on a map.")

    if avoid_maps:
        map_pool_adjustments.append(
            "Avoid " + ", ".join(_format_map_name(map_item["map"]) for map_item in avoid_maps[:2]) + " for now."
        )

    current_streak = team_summary.get("current_streak", {})
    if current_streak.get("type") == "loss" and current_streak.get("count", 0) >= 2:
        queue_advice.append("Stop queueing for 15 minutes after two full-stack losses in a row.")
    elif sample_quality == "low_sample":
        queue_advice.append("Keep sessions short until you collect at least 3 full-stack matches.")
    else:
        queue_advice.append("Queue strongest maps first and keep role assignments fixed for the session.")

    return {
        "role_assignments": {
            "primary_entry": _player_name(primary_entry),
            "trade_partner": _player_name(trade_partner),
            "primary_support": _player_name(primary_support),
            "secondary_support": _player_name(secondary_support),
            "clutch_player": _player_name(clutch_player),
            "awper": _player_name(awper),
        },
        "tactical_adjustments": tactical_adjustments,
        "map_pool_adjustments": map_pool_adjustments,
        "queue_advice": queue_advice,
    }


def build_team_insights(team_summary: Dict[str, Any]) -> Dict[str, Any]:
    strengths = []
    weaknesses = []
    recommendations = []
    contributions = team_summary.get("player_contributions", [])
    matches = team_summary.get("matches_analyzed") or 0
    detected_stack_matches = team_summary.get("detected_stack_matches") or 0
    analyzed_matches_with_stats = team_summary.get("analyzed_matches_with_stats") or matches
    excluded_due_to_missing_stats = team_summary.get("excluded_due_to_missing_stats") or 0
    excluded_due_to_wrong_team = team_summary.get("excluded_due_to_wrong_team") or 0
    full_stack_matches = team_summary.get("full_stack_detected") or team_summary.get("full_stack_matches") or 0
    four_stack_matches = team_summary.get("four_stack_detected") or team_summary.get("four_stack_matches") or 0
    core_stack_matches = team_summary.get("core_stack_detected") or team_summary.get("core_stack_matches") or 0
    if detected_stack_matches and full_stack_matches == detected_stack_matches:
        analysis_basis = "full stack"
    elif detected_stack_matches and four_stack_matches >= detected_stack_matches:
        analysis_basis = "mixed stack"
    elif detected_stack_matches:
        analysis_basis = "core lineup"
    else:
        analysis_basis = "unknown"
    sample_quality = "low_sample" if matches < 3 else "medium_sample" if matches <= 5 else "reliable_sample"
    suggested_maps = [map_item for map_item in team_summary.get("best_maps", []) if map_item.get("matches", 0) >= 3][:3]
    avoid_maps = [map_item for map_item in team_summary.get("worst_maps", []) if map_item.get("matches", 0) >= 3][:3]
    winrate = team_summary.get("winrate")
    avg_adr = team_summary.get("team_avg_adr")
    avg_hs = _percent_number(team_summary.get("team_avg_hs_percent"))
    avg_entry_rate = team_summary.get("team_avg_entry_rate")
    avg_entry = _percent_number(team_summary.get("team_avg_entry_success"))
    avg_flash = _percent_number(team_summary.get("team_avg_flash_success"))
    avg_utility = team_summary.get("team_avg_utility_damage")
    avg_enemies_flashed = team_summary.get("team_avg_enemies_flashed")
    avg_round_diff = team_summary.get("team_avg_round_diff")
    close_losses = team_summary.get("close_losses") or 0
    stomp_losses = team_summary.get("stomp_losses") or 0

    if analysis_basis == "full stack":
        strengths.append("Analysis is based on full 5-player stack matches.")
    elif analysis_basis == "mixed stack":
        recommendations.append(
            f"Analysis is based on a mixed stack sample: {full_stack_matches} full-stack and {four_stack_matches} 4-player matches."
        )
    elif analysis_basis == "core lineup":
        recommendations.append(
            f"Analysis is based on core lineup data: {full_stack_matches} full-stack, {four_stack_matches} 4-player, and {core_stack_matches} 3-player matches."
        )

    if winrate is not None and winrate >= 60:
        strengths.append(f"Strong stack winrate at {format_ratio_as_percent(winrate)}.")
    elif winrate is not None and winrate <= 45:
        weaknesses.append(f"Low stack winrate at {format_ratio_as_percent(winrate)}.")

    if avg_adr is not None and avg_adr >= 80:
        strengths.append(f"Team damage output is strong at {avg_adr} average ADR.")
    elif avg_adr is not None and avg_adr < 70:
        weaknesses.append(f"Team damage output is low at {avg_adr} average ADR.")

    if avg_hs is not None and avg_hs >= 50 and avg_adr is not None and avg_adr >= 78:
        strengths.append(f"Rifle impact is strong: {format_ratio_as_percent(avg_hs)} HS with {avg_adr} ADR.")
    elif avg_hs is not None and avg_hs >= 50 and avg_adr is not None and avg_adr < 72:
        weaknesses.append(f"HS% is high at {format_ratio_as_percent(avg_hs)}, but ADR is not converting.")

    if avg_entry is not None and avg_entry >= 55:
        strengths.append(f"Entry success is reliable at {format_ratio_as_percent(avg_entry)}.")
    elif avg_entry is not None and avg_entry < 45:
        weaknesses.append(f"Entry success is weak at {format_ratio_as_percent(avg_entry)}.")
        recommendations.append("Use paired flashes and trade spacing before taking opening duels.")

    if avg_flash is not None and avg_flash >= 45:
        strengths.append(f"Flash success is solid at {format_ratio_as_percent(avg_flash)}.")
    elif avg_flash is not None and avg_flash < 35:
        weaknesses.append(f"Flash success is low at {format_ratio_as_percent(avg_flash)}.")
        recommendations.append("Assign one support player to call pop flashes for every planned entry route.")

    if avg_enemies_flashed is not None and avg_entry is not None:
        if avg_enemies_flashed >= 25 and avg_entry >= 50:
            strengths.append("Flash-to-entry conversion is working: flash volume is translating into opening success.")
        elif avg_enemies_flashed >= 25 and avg_entry < 45:
            weaknesses.append("Flash volume is high, but entry conversion is still weak.")
            recommendations.append("Review execute timing: entries may be peeking too early/late after support flashes.")
        elif avg_enemies_flashed < 18 and avg_entry < 45:
            weaknesses.append("Entry success is weak and flash volume is low.")

    if avg_utility is not None and avg_utility >= 450:
        strengths.append(f"Utility damage is high at {avg_utility} per full-stack match.")
    elif avg_utility is not None and avg_utility < 250:
        weaknesses.append(f"Utility damage is low at {avg_utility} per full-stack match.")
        recommendations.append("Add two repeatable nade routines on every queued map.")

    if avg_round_diff is not None:
        if avg_round_diff >= 2:
            strengths.append(f"Average round differential is positive at {avg_round_diff:+g}.")
        elif avg_round_diff <= -2:
            weaknesses.append(f"Average round differential is negative at {avg_round_diff:+g}.")
    if close_losses:
        recommendations.append(f"{close_losses} recent loss(es) were close; review late-round conversion before changing the map pool too aggressively.")
    if stomp_losses:
        weaknesses.append(f"{stomp_losses} recent loss(es) were heavy defeats; these maps/lineups need stronger veto weight.")

    if suggested_maps:
        top = suggested_maps[0]
        recommendations.append(
            f"Prioritize {_format_map_name(top['map'])}: {format_ratio_as_percent(top['winrate'])} winrate "
            f"over {top['matches']} full-stack matches."
        )

    if avoid_maps:
        weakest = avoid_maps[0]
        if weakest.get("winrate") is not None and weakest["winrate"] < 50:
            recommendations.append(
                f"Avoid {_format_map_name(weakest['map'])} until setups improve "
                f"({format_ratio_as_percent(weakest['winrate'])} winrate)."
            )

    roles = {}
    for contribution in contributions:
        role = contribution.get("estimated_role") or "hybrid"
        roles[role] = roles.get(role, 0) + 1

    entry_players = [
        player for player in contributions if _percent_number(player.get("avg_entry_rate")) is not None
    ]
    entry_players.sort(key=lambda item: item.get("avg_entry_rate") or 0, reverse=True)
    support_players = [
        player for player in contributions if player.get("avg_flash_success_rate") is not None or player.get("avg_utility_damage") is not None
    ]
    support_players.sort(
        key=lambda item: ((item.get("avg_flash_success_rate") or 0) + ((item.get("avg_utility_damage") or 0) / 10)),
        reverse=True,
    )
    clutch_players = [player for player in contributions if player.get("avg_clutch_kills") is not None]
    clutch_players.sort(key=lambda item: item.get("avg_clutch_kills") or 0, reverse=True)
    best_flash_success_players = _sort_players_by(contributions, "avg_flash_success_rate")
    most_enemies_flashed_players = _sort_players_by(contributions, "avg_enemies_flashed")
    best_hs_players = _sort_players_by(contributions, "avg_hs_percent")
    stable_players = sorted(
        [player for player in contributions if player.get("consistency_score") is not None],
        key=lambda item: item.get("consistency_score") or 0,
        reverse=True,
    )
    volatile_players = sorted(
        [player for player in contributions if player.get("consistency_label") == "volatile"],
        key=lambda item: item.get("consistency_score") or 100,
    )
    awper_players = [player for player in contributions if player.get("estimated_role") == "awper"]
    passive_players = [
        player
        for player in contributions
        if player.get("estimated_role") in ("awper", "lurker")
        or (
            _percent_number(player.get("avg_entry_rate")) is not None
            and _percent_number(player.get("avg_entry_rate")) < 18
        )
    ]
    dedicated_entry_players = [
        player
        for player in contributions
        if player.get("estimated_role") == "entry fragger"
        or (
            _percent_number(player.get("avg_entry_rate")) is not None
            and _percent_number(player.get("avg_entry_rate")) >= 28
        )
    ]
    strong_support_players = [
        player
        for player in contributions
        if player.get("estimated_role") == "support"
        or (_percent_number(player.get("avg_flash_success_rate")) or 0) >= 40
        or (player.get("avg_utility_damage") or 0) >= 120
    ]
    composition_warnings = []

    if len(awper_players) >= 3:
        composition_warnings.append("Three players have AWPer-heavy tendencies.")
        weaknesses.append("Too many AWPer-heavy profiles may reduce trading and execute pace.")
    elif len(awper_players) == 2:
        composition_warnings.append("Two players show AWPer-heavy tendencies; define AWP priority before queueing.")

    if not dedicated_entry_players:
        composition_warnings.append("Your stack has no dedicated entry fragger.")
        weaknesses.append("Your stack may struggle on fast T-side executes without a clear first-contact player.")
        recommendations.append("Assign one primary entry and one immediate trade partner before queueing.")

    if len(passive_players) >= 3:
        composition_warnings.append("Your stack has too many passive role profiles.")
        weaknesses.append("Too many passive roles can create slow defaults with weak map control.")
        recommendations.append("Give one passive player a proactive early-round task on each map.")

    if len(strong_support_players) < 1:
        composition_warnings.append("Support coverage is weak.")
        weaknesses.append("Support coverage is weak, so entries may be taking contact without enough flash or utility help.")
        recommendations.append("Assign a dedicated support caller for flashes, smoke refreshes, and execute utility.")

    role_balance = {
        "roles": roles,
        "primary_entry": entry_players[0]["nickname"] if entry_players else None,
        "primary_support": support_players[0]["nickname"] if support_players else None,
        "awper_count": len(awper_players),
        "passive_role_count": len(passive_players),
        "support_count": len(strong_support_players),
        "composition_warnings": composition_warnings,
        "note": "Balanced role spread." if len(roles) >= 3 and not composition_warnings else "Role spread needs clearer entry/support/passive responsibilities before queueing.",
    }
    utility_balance = {
        "best_utility_player": support_players[0]["nickname"] if support_players else None,
        "best_flash_success_player": best_flash_success_players[0]["nickname"] if best_flash_success_players else None,
        "most_enemies_flashed_player": most_enemies_flashed_players[0]["nickname"] if most_enemies_flashed_players else None,
        "team_avg_flash_success": team_summary.get("team_avg_flash_success"),
        "team_avg_enemies_flashed": team_summary.get("team_avg_enemies_flashed"),
        "team_avg_utility_damage": team_summary.get("team_avg_utility_damage"),
        "flash_impact": _flash_impact_profile(
            team_summary.get("team_avg_flash_success"),
            team_summary.get("team_avg_enemies_flashed"),
            team_summary.get("team_avg_entry_success"),
        ),
        "status": "strong" if avg_flash is not None and avg_flash >= 45 and avg_utility is not None and avg_utility >= 450 else "needs work",
    }
    aim_impact = {
        **_aim_impact_profile(
            team_summary.get("team_avg_hs_percent"),
            team_summary.get("team_avg_adr"),
            team_summary.get("team_avg_kd"),
            team_summary.get("team_avg_entry_success"),
        ),
        "team_avg_hs_percent": team_summary.get("team_avg_hs_percent"),
        "best_hs_player": best_hs_players[0]["nickname"] if best_hs_players else None,
    }
    round_differential = {
        "avg_round_diff": avg_round_diff,
        "close_losses": close_losses,
        "stomp_losses": stomp_losses,
        "close_wins": team_summary.get("close_wins") or 0,
        "stomp_wins": team_summary.get("stomp_wins") or 0,
        "status": "positive" if avg_round_diff is not None and avg_round_diff >= 2 else "negative" if avg_round_diff is not None and avg_round_diff <= -2 else "neutral",
    }
    player_consistency = {
        "most_stable_player": stable_players[0]["nickname"] if stable_players else None,
        "most_volatile_player": volatile_players[0]["nickname"] if volatile_players else None,
        "stable_players": [player["nickname"] for player in stable_players if player.get("consistency_label") == "stable"][:3],
        "volatile_players": [player["nickname"] for player in volatile_players][:3],
    }
    entry_balance = {
        "primary_entry": entry_players[0]["nickname"] if entry_players else None,
        "team_avg_entry_success": team_summary.get("team_avg_entry_success"),
        "status": "strong" if avg_entry is not None and avg_entry >= 55 else "needs work",
    }
    clutch_risk = {
        "best_clutch_player": clutch_players[0]["nickname"] if clutch_players else None,
        "risk": "high" if clutch_players and (clutch_players[0].get("avg_clutch_kills") or 0) < 1 else "medium" if not clutch_players else "low",
    }
    t_side_ct_side = {
        "available": False,
        "t_side": None,
        "ct_side": None,
        "note": "FACEIT match stats in this response do not expose reliable T-side / CT-side splits.",
    }

    role_score = 100
    if not dedicated_entry_players:
        role_score -= 25
    if len(awper_players) >= 3:
        role_score -= 20
    if len(passive_players) >= 3:
        role_score -= 20
    if len(strong_support_players) < 1:
        role_score -= 20

    utility_score = 50
    if avg_flash is not None:
        utility_score += min(max(avg_flash - 35, -20), 25)
    if avg_utility is not None:
        utility_score += min(max((avg_utility - 250) / 10, -20), 25)

    entry_score = 50
    if avg_entry is not None:
        entry_score += min(max(avg_entry - 45, -30), 30)
    if dedicated_entry_players:
        entry_score += 10

    recent_matches = team_summary.get("recent_matches", [])
    kd_values = [match.get("team_kd") for match in recent_matches if match.get("team_kd") is not None]
    adr_values = [match.get("team_adr") for match in recent_matches if match.get("team_adr") is not None]
    consistency_score = 50
    if len(kd_values) >= 3:
        kd_avg = sum(kd_values) / len(kd_values)
        kd_variance = sum((value - kd_avg) ** 2 for value in kd_values) / len(kd_values)
        consistency_score = max(0, 100 - ((kd_variance ** 0.5) * 55))
    if len(adr_values) >= 3:
        adr_avg = sum(adr_values) / len(adr_values)
        adr_variance = sum((value - adr_avg) ** 2 for value in adr_values) / len(adr_values)
        consistency_score = (consistency_score * 0.55) + (max(0, 100 - ((adr_variance ** 0.5) * 1.15)) * 0.45)

    stack_stability_score = round(
        max(0, min(100, (role_score * 0.3) + (utility_score * 0.25) + (entry_score * 0.25) + (consistency_score * 0.2))),
        2,
    )

    if avg_utility is not None and avg_utility >= 450 and avg_entry is not None and avg_entry < 50:
        team_playstyle = "utility-heavy"
    elif avg_enemies_flashed is not None and avg_enemies_flashed >= 25 and avg_entry is not None and avg_entry >= 50:
        team_playstyle = "flash-conversion"
    elif avg_hs is not None and avg_hs >= 50 and avg_adr is not None and avg_adr >= 78:
        team_playstyle = "aim-heavy"
    elif avg_entry is not None and avg_entry >= 55 and dedicated_entry_players:
        team_playstyle = "aggressive"
    elif len(passive_players) >= 3:
        team_playstyle = "passive"
    elif clutch_risk["risk"] == "low" and len(clutch_players) >= 2:
        team_playstyle = "clutch-oriented"
    else:
        team_playstyle = "slow default"

    identity_opening = {
        "utility-heavy": "performs best in structured utility-heavy games",
        "flash-conversion": "performs best when flashes convert directly into opening duels",
        "aim-heavy": "leans on rifle impact and aim conversion",
        "aggressive": "performs best when taking coordinated opening space",
        "passive": "leans toward passive defaults and late-round decisions",
        "clutch-oriented": "leans on late-round clutch conversion",
        "slow default": "leans toward slow default rounds",
    }[team_playstyle]
    if avg_entry is not None and avg_entry < 45:
        identity_weakness = "struggles in fast opening duels"
    elif avg_flash is not None and avg_flash < 35:
        identity_weakness = "needs stronger flash support"
    elif len(strong_support_players) < 1:
        identity_weakness = "lacks a clear support backbone"
    elif avoid_maps:
        identity_weakness = f"should avoid {_format_map_name(avoid_maps[0]['map'])} for now"
    else:
        identity_weakness = "has no single severe weakness in the current sample"
    team_identity_summary = f"This stack {identity_opening} and {identity_weakness}."

    if sample_quality == "low_sample":
        recommendations.append("Treat these team insights as directional only until at least 3 full-stack matches are found.")
    elif sample_quality == "medium_sample":
        recommendations.append("Sample is improving, but wait for 6+ full-stack matches before locking map pool decisions.")

    entry_analysis = _build_entry_analysis(
        contributions,
        avg_entry_rate,
        team_summary.get("team_avg_entry_success"),
        dedicated_entry_players,
    )
    team_adjustments = _build_team_adjustments(
        team_summary,
        suggested_maps,
        avoid_maps,
        entry_players,
        support_players,
        clutch_players,
        awper_players,
        sample_quality,
    )

    if not strengths:
        strengths.append("No dominant stack strength detected yet.")
    if not weaknesses:
        weaknesses.append("No major stack weakness detected yet.")
    if not recommendations:
        recommendations.append("Keep collecting full-stack matches; current signals are limited.")

    base_confidence = min(matches / 30, 1) * 70 + min(len(contributions) / 5, 1) * 30
    weighted_stack_confidence = team_summary.get("weighted_confidence")
    confidence_score = round(
        (base_confidence * 0.65) + ((weighted_stack_confidence or 0) * 0.35),
        2,
    )

    return {
        "team_name": team_summary.get("team_name"),
        "detected_stack_matches": detected_stack_matches,
        "analyzed_matches_with_stats": analyzed_matches_with_stats,
        "matches_analyzed": matches,
        "excluded_due_to_missing_stats": excluded_due_to_missing_stats,
        "excluded_due_to_wrong_team": excluded_due_to_wrong_team,
        "full_stack_detected": full_stack_matches,
        "four_stack_detected": four_stack_matches,
        "core_stack_detected": core_stack_matches,
        "debug_metadata": team_summary.get("debug_metadata", {}),
        "sample_quality": sample_quality,
        "analysis_basis": analysis_basis,
        "stack_detection_mode": team_summary.get("stack_detection_mode"),
        "weighted_confidence": weighted_stack_confidence,
        "stack_match_counts": {
            "full_stack_matches": full_stack_matches,
            "four_stack_matches": four_stack_matches,
            "core_stack_matches": core_stack_matches,
        },
        "strengths": strengths,
        "weaknesses": weaknesses,
        "recommendations": recommendations,
        "suggested_maps": suggested_maps,
        "avoid_maps": avoid_maps,
        "role_balance": role_balance,
        "utility_balance": utility_balance,
        "flash_impact": utility_balance["flash_impact"],
        "aim_impact": aim_impact,
        "round_differential": round_differential,
        "player_consistency": player_consistency,
        "entry_balance": entry_balance,
        "entry_analysis": entry_analysis,
        "clutch_risk": clutch_risk,
        "team_adjustments": team_adjustments,
        "t_side_ct_side": t_side_ct_side,
        "team_playstyle": team_playstyle,
        "team_identity_summary": team_identity_summary,
        "stack_stability_score": stack_stability_score,
        "confidence_score": confidence_score,
    }


def _map_sample_quality(matches: int) -> str:
    if matches < 3:
        return "low_sample"
    if matches <= 5:
        return "medium_sample"
    return "reliable_sample"


def _veto_map_item(map_stat: Dict[str, Any], score: float, reasons: List[str]) -> Dict[str, Any]:
    return {
        "map": map_stat.get("map"),
        "label": map_stat.get("label") or _format_map_name(map_stat.get("map")),
        "matches": map_stat.get("matches"),
        "winrate": map_stat.get("winrate"),
        "avg_kd": map_stat.get("avg_kd"),
        "avg_adr": map_stat.get("avg_adr"),
        "avg_team_entry_success": map_stat.get("avg_team_entry_success"),
        "sample_quality": _map_sample_quality(map_stat.get("matches") or 0),
        "score": round(score, 2),
        "reasons": reasons,
    }


def build_veto_assistant(team_summary: Dict[str, Any]) -> Dict[str, Any]:
    map_stats = team_summary.get("map_stats", [])
    recommended_picks = []
    recommended_bans = []
    comfort_maps = []
    risky_maps = []
    low_sample_maps = []
    neutral_maps = []
    map_confidence = []

    for map_stat in map_stats:
        matches = map_stat.get("matches") or 0
        confidence = min(matches / 6, 1) * 70
        available = sum(
            1
            for key in ("winrate", "avg_kd", "avg_adr", "avg_team_entry_success")
            if map_stat.get(key) is not None
        )
        confidence += (available / 4) * 30
        map_confidence.append(
            {
                "map": map_stat.get("map"),
                "label": map_stat.get("label") or _format_map_name(map_stat.get("map")),
                "matches": matches,
                "sample_quality": _map_sample_quality(matches),
                "confidence": round(confidence, 2),
            }
        )

    for map_stat in map_stats:
        matches = map_stat.get("matches") or 0
        winrate = _percent_number(map_stat.get("winrate"))
        avg_kd = map_stat.get("avg_kd")
        avg_adr = map_stat.get("avg_adr")
        entry_success = _percent_number(map_stat.get("avg_team_entry_success"))
        good_damage = (avg_adr is not None and avg_adr >= 80) or (avg_kd is not None and avg_kd >= 1.08)
        poor_conversion = winrate is not None and winrate < 50
        score = 0.0
        reasons = []

        if matches < 3:
            low_sample_maps.append(_veto_map_item(map_stat, 0, ["not enough data"]))
            continue

        if winrate is not None and winrate <= 40:
            score = (40 - winrate) * 1.5
            reasons.append(f"low winrate at {format_ratio_as_percent(winrate)}")
            if avg_kd is not None and avg_kd < 0.95:
                score += (0.95 - avg_kd) * 55
                reasons.append("strong ban: low winrate + low KD")
            elif good_damage:
                reasons.append("good damage, poor conversion")
            if entry_success is not None and entry_success < 45:
                score += (45 - entry_success) * 0.6
                reasons.append(f"low team entry success at {format_ratio_as_percent(entry_success)}")
            recommended_bans.append(_veto_map_item(map_stat, score, reasons or ["strong ban"]))
            continue

        if winrate is not None and winrate >= 60:
            score = (winrate - 50) * 1.4
            reasons.append(f"high winrate at {format_ratio_as_percent(winrate)}")
            if avg_kd is not None and avg_kd >= 1.0:
                score += (avg_kd - 1.0) * 45
                reasons.append("strong pick: high winrate + good KD")
            if avg_adr is not None and avg_adr >= 75:
                score += (avg_adr - 75) * 0.8
                reasons.append("strong pick: high winrate + good ADR")
            if entry_success is not None and entry_success >= 55:
                score += (entry_success - 50) * 0.5
                reasons.append(f"strong entry success at {format_ratio_as_percent(entry_success)}")
            recommended_picks.append(_veto_map_item(map_stat, score, reasons or ["strong pick"]))
            continue

        if good_damage and poor_conversion:
            score = 20
            if avg_adr is not None and avg_adr >= 80:
                score += avg_adr - 75
            if avg_kd is not None and avg_kd >= 1.08:
                score += (avg_kd - 1.0) * 35
            risky_maps.append(_veto_map_item(map_stat, score, ["good damage, poor conversion"]))
            continue

        if winrate is not None and winrate >= 50 and (avg_kd is None or avg_kd >= 1.0):
            score = max(1, (winrate - 45) + ((avg_kd or 1) - 1) * 30)
            comfort_maps.append(_veto_map_item(map_stat, score, ["comfortable but not a priority pick"]))
            continue

        neutral_maps.append(_veto_map_item(map_stat, 0, ["neutral map profile"]))

    recommended_picks.sort(key=lambda item: item["score"], reverse=True)
    recommended_bans.sort(key=lambda item: item["score"], reverse=True)
    comfort_maps.sort(key=lambda item: (item["winrate"] or 0, item["matches"] or 0), reverse=True)
    risky_maps.sort(key=lambda item: (item["winrate"] if item["winrate"] is not None else 100, -(item["matches"] or 0)))
    low_sample_maps.sort(key=lambda item: item["matches"] or 0, reverse=True)
    neutral_maps.sort(key=lambda item: item["matches"] or 0, reverse=True)
    map_confidence.sort(key=lambda item: item["confidence"], reverse=True)

    if not any((recommended_picks, recommended_bans, comfort_maps, risky_maps, neutral_maps)):
        veto_summary = "Not enough reliable map sample for veto recommendations. Avoid over-reading 1-match maps."
    elif recommended_picks:
        veto_summary = f"Best pick candidate is {recommended_picks[0]['label']} based on reliable stack map stats."
        if recommended_bans:
            veto_summary += f" Strongest ban candidate is {recommended_bans[0]['label']}."
    elif recommended_bans:
        veto_summary = f"Strongest ban candidate is {recommended_bans[0]['label']} based on low conversion signals."
    else:
        veto_summary = "No strong pick map detected yet; use comfort or neutral maps and avoid low-sample overreactions."

    if low_sample_maps:
        veto_summary += " Low-sample maps are shown only as caution signals and are not over-recommended."

    return {
        "team_name": team_summary.get("team_name"),
        "matches_analyzed": team_summary.get("matches_analyzed"),
        "recommended_bans": recommended_bans[:3],
        "recommended_picks": recommended_picks[:3],
        "comfort_maps": comfort_maps[:4],
        "risky_maps": risky_maps[:4],
        "low_sample_maps": low_sample_maps,
        "neutral_maps": neutral_maps,
        "veto_summary": veto_summary,
        "map_confidence": map_confidence,
    }


def summarize_recent_matches(
    player: Dict[str, Any],
    match_history: Dict[str, Any],
    match_stats_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    player_id = player.get("player_id")
    nickname = player.get("nickname", "")
    matches = match_history.get("items", [])
    match_stats_by_id = match_stats_by_id or {}

    wins = 0
    losses = 0
    parsed_matches = []
    map_buckets: Dict[str, Dict[str, Any]] = {}
    result_sequence = []

    for match in matches:
        match_id = match.get("match_id")
        match_stats = match_stats_by_id.get(match_id)
        player_faction = _player_faction(match, player_id, nickname)
        result = _match_result(match, player_faction)
        player_match_stats = _find_player_match_stats(match_stats, player_id, nickname) if match_stats else None
        player_numbers = _extract_player_numbers(player_match_stats)
        map_name = _extract_map(match, match_stats)

        if result == "win":
            wins += 1
        elif result == "loss":
            losses += 1

        result_sequence.append(result or "unknown")
        parsed_match = {
            "match_id": match_id,
            "date": _date_from_finished_at(match.get("finished_at")),
            "map": map_name,
            "result": result or "unknown",
            "score": match.get("results", {}).get("score"),
            "kills": player_numbers["kills"],
            "deaths": player_numbers["deaths"],
            "assists": player_numbers["assists"],
            "kd": player_numbers["kd"],
            "adr": player_numbers["adr"],
            "hs_percent": player_numbers["hs_percent"],
            "faceit_url": _faceit_url(match),
        }
        parsed_matches.append(parsed_match)

        if is_valid_map_name(map_name):
            if map_name not in map_buckets:
                map_buckets[map_name] = {
                    "map": map_name,
                    "matches": 0,
                    "wins": 0,
                    "losses": 0,
                    "kills": [],
                    "deaths": [],
                    "kd": [],
                    "adr": [],
                    "hs_percent": [],
                }

            bucket = map_buckets[map_name]
            bucket["matches"] += 1
            if result == "win":
                bucket["wins"] += 1
            elif result == "loss":
                bucket["losses"] += 1

            bucket["kills"].append(player_numbers["kills"])
            bucket["deaths"].append(player_numbers["deaths"])
            bucket["kd"].append(player_numbers["kd"])
            bucket["adr"].append(player_numbers["adr"])
            bucket["hs_percent"].append(player_numbers["hs_percent"])

    known_results = wins + losses
    winrate = round((wins / known_results) * 100, 2) if known_results else None

    map_stats = []
    for bucket in map_buckets.values():
        map_known_results = bucket["wins"] + bucket["losses"]
        map_stats.append(
            {
                "map": bucket["map"],
                "matches": bucket["matches"],
                "wins": bucket["wins"],
                "losses": bucket["losses"],
                "winrate": round((bucket["wins"] / map_known_results) * 100, 2) if map_known_results else None,
                "avg_kills": _average(bucket["kills"]),
                "avg_deaths": _average(bucket["deaths"]),
                "avg_kd": _average(bucket["kd"]),
                "avg_adr": _average(bucket["adr"]),
                "avg_hs_percent": _average(bucket["hs_percent"]),
            }
        )

    map_stats.sort(key=lambda item: item["matches"], reverse=True)

    return {
        "nickname": nickname,
        "player_id": player_id,
        "faceit_elo": player.get("games", {}).get("cs2", {}).get("faceit_elo"),
        "skill_level": player.get("games", {}).get("cs2", {}).get("skill_level"),
        "region": _player_region(player),
        "matches_analyzed": len(matches),
        "wins": wins,
        "losses": losses,
        "winrate": winrate,
        "current_streak": _recent_streak(result_sequence),
        "avg_kills": _average([match["kills"] for match in parsed_matches]),
        "avg_deaths": _average([match["deaths"] for match in parsed_matches]),
        "avg_assists": _average([match["assists"] for match in parsed_matches]),
        "avg_kd": _average([match["kd"] for match in parsed_matches]),
        "avg_hs_percent": _average([match["hs_percent"] for match in parsed_matches]),
        "avg_kr_ratio": _average(
            [
                _extract_player_numbers(
                    _find_player_match_stats(match_stats_by_id.get(match.get("match_id")), player_id, nickname)
                    if match_stats_by_id.get(match.get("match_id"))
                    else None
                )["kr_ratio"]
                for match in matches
            ]
        ),
        "avg_adr": _average(
            [
                _extract_player_numbers(
                    _find_player_match_stats(match_stats_by_id.get(match.get("match_id")), player_id, nickname)
                    if match_stats_by_id.get(match.get("match_id"))
                    else None
                )["adr"]
                for match in matches
            ]
        ),
        "map_stats": map_stats,
        "recent_matches": parsed_matches,
    }


def build_advanced_summary(
    player: Dict[str, Any],
    match_history: Dict[str, Any],
    match_stats_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    summary = summarize_recent_matches(player, match_history, match_stats_by_id)
    player_id = player.get("player_id")
    nickname = player.get("nickname", "")
    match_stats_by_id = match_stats_by_id or {}
    advanced_matches = []

    for match in match_history.get("items", []):
        match_id = match.get("match_id")
        match_stats = match_stats_by_id.get(match_id)
        player_match_stats = _find_player_match_stats(match_stats, player_id, nickname) if match_stats else None
        advanced_numbers = _extract_advanced_numbers(player_match_stats)
        base_match = next(
            (recent_match for recent_match in summary["recent_matches"] if recent_match["match_id"] == match_id),
            {},
        )

        advanced_matches.append(
            {
                "match_id": match_id,
                "date": base_match.get("date"),
                "map": base_match.get("map"),
                "result": base_match.get("result"),
                "adr": base_match.get("adr"),
                **advanced_numbers,
            }
        )

    advanced = {
        "avg_entry_rate": _average([match["entry_rate"] for match in advanced_matches]),
        "avg_entry_success_rate": _average([match["entry_success_rate"] for match in advanced_matches]),
        "avg_first_kills": _average([match["first_kills"] for match in advanced_matches]),
        "avg_flash_success_rate": _average([match["flash_success_rate"] for match in advanced_matches]),
        "avg_utility_damage": _average([match["utility_damage"] for match in advanced_matches]),
        "avg_utility_damage_per_round": _average(
            [match["utility_damage_per_round"] for match in advanced_matches]
        ),
        "avg_utility_usage_per_round": _average(
            [match["utility_usage_per_round"] for match in advanced_matches]
        ),
        "avg_enemies_flashed": _average([match["enemies_flashed"] for match in advanced_matches]),
        "avg_clutch_kills": _average([match["clutch_kills"] for match in advanced_matches]),
        "avg_sniper_kills": _average([match["sniper_kills"] for match in advanced_matches]),
        "avg_mvp_count": _average([match["mvp_count"] for match in advanced_matches]),
        "avg_pistol_kills": _average([match["pistol_kills"] for match in advanced_matches]),
        "avg_1v1_win_rate": _average([match["one_v_one_win_rate"] for match in advanced_matches]),
        "avg_1v2_win_rate": _average([match["one_v_two_win_rate"] for match in advanced_matches]),
    }
    role_scores = _role_scores(summary, advanced)
    estimated_role = _estimate_role(role_scores)

    return {
        **summary,
        **advanced,
        "estimated_role": estimated_role,
        "role_confidence": _role_confidence(role_scores, estimated_role),
        "role_scores": role_scores,
        "strengths": _build_strengths(summary, advanced),
        "weaknesses": _build_weaknesses(summary, advanced),
        "advanced_recent_matches": advanced_matches,
    }
