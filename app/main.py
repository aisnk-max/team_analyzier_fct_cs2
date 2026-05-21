from __future__ import annotations

import asyncio
import copy
import hashlib
import json

from fastapi import HTTPException
from fastapi import FastAPI, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from app.analyzer import (
    build_action_plan,
    build_advanced_summary,
    build_map_insights,
    build_player_insights,
    build_team_insights,
    build_team_summary,
    build_team_synergy,
    build_veto_assistant,
    summarize_recent_matches,
)
from app.config import settings
from app.cache import api_request_log, team_analysis_cache
from app.faceit_client import AnalysisRequestTracker, faceit_client


TEAM_ANALYSIS_TTL_SECONDS = 30 * 60
TEAM_CACHE_VERSION = "team-detection-v3-match-cache"


app = FastAPI(
    title="FACEIT CS2 Analyzer",
    description="Analyze FACEIT CS2 player profile and recent match history.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class TeamAnalyticsRequest(BaseModel):
    team_name: str = Field(default="My Stack", min_length=1, max_length=80)
    players: list[str] = Field(min_length=5, max_length=5)
    per_player_limit: int = Field(default=100, ge=20, le=300)
    max_matches_to_analyze: int = Field(default=100, ge=1, le=100)
    stack_detection_mode: str = Field(default="relaxed_stack")
    minimum_players_together: int = Field(default=4, ge=3, le=5)
    strict_full_stack: bool = False
    force_refresh: bool = False
    force_refresh_match: bool = False
    max_faceit_requests_per_analysis: int = Field(default=75, ge=1, le=500)

    @model_validator(mode="after")
    def validate_players(self) -> "TeamAnalyticsRequest":
        normalized_players = [player.strip() for player in self.players if player.strip()]
        if len(normalized_players) != 5:
            raise ValueError("Exactly 5 FACEIT nicknames are required.")
        if len({player.lower() for player in normalized_players}) != 5:
            raise ValueError("Player nicknames must be unique.")
        self.players = normalized_players

        mode_minimums = {
            "strict_full_stack": 5,
            "relaxed_stack": 4,
            "core_stack": 3,
        }
        if self.stack_detection_mode not in mode_minimums:
            raise ValueError("stack_detection_mode must be strict_full_stack, relaxed_stack, or core_stack.")

        mode_minimum = mode_minimums[self.stack_detection_mode]
        if self.minimum_players_together not in (3, 4, 5):
            raise ValueError("minimum_players_together must be 3, 4, or 5.")
        if self.strict_full_stack:
            self.stack_detection_mode = "strict_full_stack"
            self.minimum_players_together = 5
        elif self.minimum_players_together < mode_minimum:
            self.minimum_players_together = mode_minimum
        return self


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/api-usage")
async def get_api_usage() -> dict:
    return await api_request_log.usage_summary()


@app.get("/api-usage/recent")
async def get_recent_api_usage() -> list[dict]:
    return await api_request_log.recent(limit=100)


@app.get("/debug/match/{match_id}", include_in_schema=False)
async def debug_match(match_id: str, force_refresh: bool = False) -> Response:
    details_result, stats_result = await asyncio.gather(
        faceit_client.get_match_details(match_id, force_refresh=force_refresh),
        faceit_client.get_match_stats(match_id, force_refresh=force_refresh),
        return_exceptions=True,
    )

    if isinstance(details_result, HTTPException):
        raise details_result

    if isinstance(details_result, Exception):
        raise HTTPException(status_code=502, detail="Could not fetch FACEIT match details.")

    if isinstance(stats_result, HTTPException) and stats_result.status_code == 404:
        stats_result = None
    elif isinstance(stats_result, HTTPException):
        raise stats_result
    elif isinstance(stats_result, Exception):
        stats_result = None

    payload = {
        "match_details": details_result,
        "match_stats": stats_result,
    }

    return Response(
        content=json.dumps(payload, indent=2, ensure_ascii=False),
        media_type="application/json",
    )


@app.get("/player/{nickname}")
async def get_player(nickname: str) -> dict:
    return await faceit_client.get_player_by_nickname(nickname)


@app.get("/player/{nickname}/matches")
async def get_player_matches(
    nickname: str,
    limit: int = Query(
        default=settings.default_match_limit,
        ge=1,
        le=100,
        description="Number of recent CS2 matches to fetch.",
    ),
    force_refresh: bool = Query(
        default=False,
        description="Bypass SQLite cache and fetch fresh FACEIT data.",
    ),
) -> dict:
    player = await faceit_client.get_player_by_nickname(nickname, force_refresh=force_refresh)
    return await faceit_client.get_recent_cs2_matches(
        player["player_id"],
        limit,
        force_refresh=force_refresh,
    )


async def _fetch_player_match_data(nickname: str, limit: int, force_refresh: bool) -> tuple[dict, dict, dict]:
    player = await faceit_client.get_player_by_nickname(nickname, force_refresh=force_refresh)
    match_history = await faceit_client.get_recent_cs2_matches(
        player["player_id"],
        limit,
        force_refresh=force_refresh,
    )
    matches = match_history.get("items", [])
    match_ids = [match["match_id"] for match in matches if match.get("match_id")]
    match_stats_responses = await asyncio.gather(
        *(
            faceit_client.get_match_stats(match_id, force_refresh=force_refresh)
            for match_id in match_ids
        ),
        return_exceptions=True,
    )

    match_stats_by_id = {}

    for match_id, response in zip(match_ids, match_stats_responses):
        if isinstance(response, HTTPException):
            continue

        if isinstance(response, Exception):
            continue

        match_stats_by_id[match_id] = response

    return player, match_history, match_stats_by_id


def _detect_requested_stack(match_details: dict, requested_player_ids: set[str], minimum_players: int) -> dict | None:
    teams = match_details.get("teams", {})
    best_detection = None

    for faction_name, faction in teams.items():
        players = faction.get("players") or faction.get("roster") or [] if isinstance(faction, dict) else []
        faction_player_ids = [player.get("player_id") for player in players if player.get("player_id")]
        detected_player_ids = [player_id for player_id in faction_player_ids if player_id in requested_player_ids]
        detected_count = len(detected_player_ids)

        if detected_count >= minimum_players and (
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
                "players_detected_in_match": detected_player_ids,
                "detected_stack_size": detected_count,
                "stack_quality": stack_quality,
            }

    return best_detection


def _requested_players_by_faction(match_details: dict, requested_player_ids: set[str]) -> dict[str, list[str]]:
    teams = match_details.get("teams", {})
    by_faction = {}

    for faction_name, faction in teams.items():
        players = faction.get("players") or faction.get("roster") or [] if isinstance(faction, dict) else []
        by_faction[faction_name] = [
            player.get("player_id")
            for player in players
            if player.get("player_id") in requested_player_ids
        ]

    return by_faction


def _initial_roster_debug_counts(total_anchor_matches_checked: int) -> dict[str, int]:
    counts = {
        "total_anchor_matches_checked": total_anchor_matches_checked,
        "excluded_due_to_missing_stats": 0,
        "excluded_due_to_wrong_team": 0,
        "excluded_due_to_cache": 0,
    }

    for requested_count in range(0, 6):
        counts[f"matches_with_{requested_count}_requested_players"] = 0

    counts["matches_with_1_requested_player"] = counts["matches_with_1_requested_players"]
    return counts


def _increment_roster_debug_count(roster_debug_counts: dict[str, int], requested_count: int) -> None:
    key = f"matches_with_{requested_count}_requested_players"
    roster_debug_counts[key] = roster_debug_counts.get(key, 0) + 1

    if requested_count == 1:
        roster_debug_counts["matches_with_1_requested_player"] = roster_debug_counts[key]


def _team_cache_key(players: list[dict], payload: TeamAnalyticsRequest) -> str:
    player_ids = sorted(player["player_id"] for player in players if player.get("player_id"))
    raw_key = {
        "cache_version": TEAM_CACHE_VERSION,
        "player_ids": player_ids,
        "stack_detection_mode": payload.stack_detection_mode,
        "minimum_players_together": payload.minimum_players_together,
        "per_player_limit": payload.per_player_limit,
        "max_matches_to_analyze": payload.max_matches_to_analyze,
    }
    encoded = json.dumps(raw_key, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


async def _resolve_team_players(
    payload: TeamAnalyticsRequest,
    tracker: AnalysisRequestTracker | None = None,
) -> list[dict]:
    player_results = await asyncio.gather(
        *(
            faceit_client.get_player_by_nickname(
                nickname,
                force_refresh=payload.force_refresh,
                tracker=tracker,
            )
            for nickname in payload.players
        ),
        return_exceptions=True,
    )
    players = []

    for nickname, result in zip(payload.players, player_results):
        if isinstance(result, HTTPException):
            raise result
        if isinstance(result, Exception):
            raise HTTPException(status_code=502, detail=f"Could not resolve FACEIT player {nickname}.")
        players.append(result)

    return players


def _with_team_cache_metadata(
    response: dict,
    served_from_cache: bool,
    age_seconds: int | None,
    faceit_requests_used: int,
    cache_key: str,
    endpoint_type: str,
    team_name: str,
) -> dict:
    hydrated = copy.deepcopy(response)
    api_usage = {} if served_from_cache else hydrated.get("debug_metadata", {}).get("api_usage", {})
    hydrated["team_name"] = team_name
    hydrated["team_cache_metadata"] = {
        "served_from_team_cache": served_from_cache,
        "team_cache_age_seconds": age_seconds,
        "faceit_requests_used": faceit_requests_used,
        "match_cache_hits": api_usage.get("match_cache_hits", 0),
        "match_cache_misses": api_usage.get("match_cache_misses", 0),
        "match_details_cache_hits": api_usage.get("match_details_cache_hits", 0),
        "match_stats_cache_hits": api_usage.get("match_stats_cache_hits", 0),
        "match_stats_missing_count": api_usage.get("match_stats_missing_count", 0),
        "requests_saved_by_match_cache": api_usage.get("requests_saved_by_match_cache", 0),
        "partial_data_warning": api_usage.get("partial_data_warning"),
        "cache_key": cache_key,
        "endpoint_type": endpoint_type,
    }
    return hydrated


async def _get_cached_team_response(
    payload: TeamAnalyticsRequest,
    endpoint_type: str,
    tracker: AnalysisRequestTracker,
) -> tuple[dict | None, list[dict], str]:
    players = await _resolve_team_players(payload, tracker=tracker)
    cache_key = _team_cache_key(players, payload)

    if not payload.force_refresh:
        cached = await team_analysis_cache.get(cache_key, endpoint_type)
        if cached is not None:
            return (
                _with_team_cache_metadata(
                    cached["response"],
                    True,
                    cached["age_seconds"],
                    tracker.summary()["faceit_requests_used"],
                    cache_key,
                    endpoint_type,
                    payload.team_name,
                ),
                players,
                cache_key,
            )

    return None, players, cache_key


async def _fetch_team_data(
    payload: TeamAnalyticsRequest,
    resolved_players: list[dict] | None = None,
    tracker: AnalysisRequestTracker | None = None,
) -> tuple[list[dict], dict, dict, dict, dict]:
    tracker = tracker or AnalysisRequestTracker(payload.max_faceit_requests_per_analysis)
    players = resolved_players or await _resolve_team_players(payload, tracker=tracker)

    history_results = await asyncio.gather(
        *(
            faceit_client.get_recent_cs2_matches(
                player["player_id"],
                payload.per_player_limit,
                force_refresh=payload.force_refresh,
                tracker=tracker,
            )
            for player in players
        ),
        return_exceptions=True,
    )
    histories = []

    for player, result in zip(players, history_results):
        if isinstance(result, HTTPException):
            raise result
        if isinstance(result, Exception):
            raise HTTPException(
                status_code=502,
                detail=f"Could not fetch FACEIT match history for {player.get('nickname')}.",
            )
        histories.append(result)

    match_id_sets = []
    player_history_counts = {}

    for player, history in zip(players, histories):
        nickname = player.get("nickname")
        player_match_ids = set()

        for match in history.get("items", []):
            match_id = match.get("match_id")
            if not match_id:
                continue

            player_match_ids.add(match_id)

        match_id_sets.append(player_match_ids)
        player_history_counts[nickname] = len(player_match_ids)

    anchor_history = histories[0] if histories else {"items": []}
    anchor_matches_by_id = {
        match["match_id"]: match
        for match in anchor_history.get("items", [])
        if match.get("match_id")
    }
    sorted_candidate_matches = sorted(
        anchor_matches_by_id.values(),
        key=lambda match: match.get("finished_at") or 0,
        reverse=True,
    )
    candidate_match_ids_sorted = [match["match_id"] for match in sorted_candidate_matches if match.get("match_id")]
    detail_results = await asyncio.gather(
        *(
            faceit_client.get_match_details(
                match_id,
                force_refresh=payload.force_refresh,
                force_refresh_match=payload.force_refresh_match,
                tracker=tracker,
            )
            for match_id in candidate_match_ids_sorted
        ),
        return_exceptions=True,
    )
    requested_player_ids = {player["player_id"] for player in players if player.get("player_id")}
    match_details_by_id = {}
    detected_match_metadata = {}
    matches_to_analyze = []
    full_stack_match_ids = []
    four_stack_match_ids = []
    core_stack_match_ids = []
    roster_debug_counts = _initial_roster_debug_counts(len(candidate_match_ids_sorted))

    for match, result in zip(sorted_candidate_matches, detail_results):
        match_id = match.get("match_id")
        if not match_id or isinstance(result, Exception):
            continue

        players_by_faction = _requested_players_by_faction(result, requested_player_ids)
        best_count = max((len(player_ids) for player_ids in players_by_faction.values()), default=0)
        if 0 <= best_count <= 5:
            _increment_roster_debug_count(roster_debug_counts, best_count)

        detection = _detect_requested_stack(result, requested_player_ids, payload.minimum_players_together)
        if not detection:
            total_requested_in_match = len(
                {
                    player_id
                    for faction_player_ids in players_by_faction.values()
                    for player_id in faction_player_ids
                }
            )
            if total_requested_in_match >= payload.minimum_players_together:
                roster_debug_counts["excluded_due_to_wrong_team"] += 1
            continue

        enriched_match = {
            **match,
            "_stack_detection": detection,
        }
        matches_to_analyze.append(enriched_match)
        match_details_by_id[match_id] = result
        detected_match_metadata[match_id] = detection

        if detection["detected_stack_size"] == 5:
            full_stack_match_ids.append(match_id)
        elif detection["detected_stack_size"] == 4:
            four_stack_match_ids.append(match_id)
        elif detection["detected_stack_size"] == 3:
            core_stack_match_ids.append(match_id)

        if len(matches_to_analyze) >= payload.max_matches_to_analyze:
            break

    match_ids = [match["match_id"] for match in matches_to_analyze if match.get("match_id")]
    match_history = {"items": matches_to_analyze}
    discovery_metadata = {
        "discovery_method": "flexible_roster_detection",
        "stack_detection_mode": payload.stack_detection_mode,
        "cache_version": TEAM_CACHE_VERSION,
        "minimum_players_together": payload.minimum_players_together,
        "per_player_limit": payload.per_player_limit,
        "max_matches_to_analyze": payload.max_matches_to_analyze,
        "total_candidate_match_ids": len(candidate_match_ids_sorted),
        "full_stack_match_ids_found": len(full_stack_match_ids),
        "four_stack_match_ids_found": len(four_stack_match_ids),
        "core_stack_match_ids_found": len(core_stack_match_ids),
        "flexible_stack_match_ids_found": len(match_ids),
        "matches_analyzed": len(match_ids),
        "player_history_counts": player_history_counts,
        "detected_match_metadata": detected_match_metadata,
        **roster_debug_counts,
    }

    stats_results = await asyncio.gather(
            *(
                faceit_client.get_match_stats(
                    match_id,
                    force_refresh=payload.force_refresh,
                    force_refresh_match=payload.force_refresh_match,
                    tracker=tracker,
                )
                for match_id in match_ids
            ),
            return_exceptions=True,
    )
    match_stats_by_id = {}

    for match_id, result in zip(match_ids, stats_results):
        if not isinstance(result, Exception):
            match_stats_by_id[match_id] = result

    discovery_metadata["api_usage"] = tracker.summary()
    return players, match_history, match_details_by_id, match_stats_by_id, discovery_metadata


async def _build_team_summary(
    payload: TeamAnalyticsRequest,
    resolved_players: list[dict] | None = None,
    tracker: AnalysisRequestTracker | None = None,
) -> dict:
    tracker = tracker or AnalysisRequestTracker(payload.max_faceit_requests_per_analysis)
    players, match_history, match_details_by_id, match_stats_by_id, discovery_metadata = await _fetch_team_data(
        payload,
        resolved_players=resolved_players,
        tracker=tracker,
    )
    return build_team_summary(
        payload.team_name,
        payload.players,
        players,
        match_history,
        match_details_by_id,
        match_stats_by_id,
        strict_full_stack=payload.strict_full_stack,
        minimum_players_together=payload.minimum_players_together,
        stack_detection_mode=payload.stack_detection_mode,
        discovery_metadata=discovery_metadata,
    )


async def _build_player_summary(nickname: str, limit: int, force_refresh: bool) -> dict:
    player, match_history, match_stats_by_id = await _fetch_player_match_data(nickname, limit, force_refresh)
    return summarize_recent_matches(player, match_history, match_stats_by_id)


async def _build_player_analytics(nickname: str, limit: int, force_refresh: bool) -> dict:
    player, match_history, match_stats_by_id = await _fetch_player_match_data(nickname, limit, force_refresh)
    summary = summarize_recent_matches(player, match_history, match_stats_by_id)
    advanced_summary = build_advanced_summary(player, match_history, match_stats_by_id)
    insights = build_player_insights(advanced_summary)
    map_insights = build_map_insights(advanced_summary)
    action_plan = build_action_plan(advanced_summary, insights, map_insights)

    return {
        "summary": summary,
        "advancedSummary": advanced_summary,
        "insights": insights,
        "mapInsights": map_insights,
        "actionPlan": action_plan,
    }


async def _build_cached_team_endpoint(payload: TeamAnalyticsRequest, endpoint_type: str) -> dict:
    tracker = AnalysisRequestTracker(payload.max_faceit_requests_per_analysis)
    cached_response, players, cache_key = await _get_cached_team_response(payload, endpoint_type, tracker)
    if cached_response is not None:
        return cached_response

    cached_summary = None
    if endpoint_type != "summary" and not payload.force_refresh:
        cached_summary = await team_analysis_cache.get(cache_key, "summary")

    if cached_summary is not None:
        team_summary = _with_team_cache_metadata(
            cached_summary["response"],
            True,
            cached_summary["age_seconds"],
            tracker.summary()["faceit_requests_used"],
            cache_key,
            "summary",
            payload.team_name,
        )
    else:
        team_summary = await _build_team_summary(payload, resolved_players=players, tracker=tracker)

    if endpoint_type == "summary":
        response = team_summary
    elif endpoint_type == "insights":
        response = build_team_insights(team_summary)
    elif endpoint_type == "veto_assistant":
        response = build_veto_assistant(team_summary)
    elif endpoint_type == "synergy":
        response = build_team_synergy(team_summary)
    else:
        raise HTTPException(status_code=500, detail="Unknown team analysis endpoint type.")

    api_usage = team_summary.get("debug_metadata", {}).get("api_usage", {})
    faceit_requests_used = api_usage.get("faceit_requests_used", 0)
    if endpoint_type != "summary" and cached_summary is None:
        await team_analysis_cache.set(
            cache_key,
            "summary",
            team_summary,
            TEAM_ANALYSIS_TTL_SECONDS,
            metadata={
                "player_ids": sorted(player["player_id"] for player in players if player.get("player_id")),
                "stack_detection_mode": payload.stack_detection_mode,
                "minimum_players_together": payload.minimum_players_together,
                "per_player_limit": payload.per_player_limit,
                "max_matches_to_analyze": payload.max_matches_to_analyze,
                "faceit_requests_used": faceit_requests_used,
                "api_usage": api_usage,
            },
        )
    await team_analysis_cache.set(
        cache_key,
        endpoint_type,
        response,
        TEAM_ANALYSIS_TTL_SECONDS,
        metadata={
            "player_ids": sorted(player["player_id"] for player in players if player.get("player_id")),
            "stack_detection_mode": payload.stack_detection_mode,
            "minimum_players_together": payload.minimum_players_together,
            "per_player_limit": payload.per_player_limit,
            "max_matches_to_analyze": payload.max_matches_to_analyze,
            "faceit_requests_used": faceit_requests_used,
            "api_usage": api_usage,
        },
    )

    return _with_team_cache_metadata(
        response,
        False,
        0,
        faceit_requests_used,
        cache_key,
        endpoint_type,
        payload.team_name,
    )


@app.get("/player/{nickname}/summary")
async def get_player_summary(
    nickname: str,
    limit: int = Query(
        default=settings.default_match_limit,
        ge=1,
        le=100,
        description="Number of recent CS2 matches to analyze.",
    ),
    force_refresh: bool = Query(
        default=False,
        description="Bypass SQLite cache and fetch fresh FACEIT data.",
    ),
) -> dict:
    return await _build_player_summary(nickname, limit, force_refresh)


@app.get("/player/{nickname}/analytics")
async def get_player_analytics(
    nickname: str,
    limit: int = Query(
        default=settings.default_match_limit,
        ge=1,
        le=100,
        description="Number of recent CS2 matches to analyze.",
    ),
    force_refresh: bool = Query(
        default=False,
        description="Bypass SQLite cache and fetch fresh FACEIT data.",
    ),
) -> dict:
    return await _build_player_analytics(nickname, limit, force_refresh)


@app.get("/player/{nickname}/advanced-summary")
async def get_player_advanced_summary(
    nickname: str,
    limit: int = Query(
        default=settings.default_match_limit,
        ge=1,
        le=100,
        description="Number of recent CS2 matches to analyze.",
    ),
    force_refresh: bool = Query(
        default=False,
        description="Bypass SQLite cache and fetch fresh FACEIT data.",
    ),
) -> dict:
    player, match_history, match_stats_by_id = await _fetch_player_match_data(nickname, limit, force_refresh)
    return build_advanced_summary(player, match_history, match_stats_by_id)


@app.get("/player/{nickname}/insights")
async def get_player_insights(
    nickname: str,
    limit: int = Query(
        default=settings.default_match_limit,
        ge=1,
        le=100,
        description="Number of recent CS2 matches to analyze.",
    ),
    force_refresh: bool = Query(
        default=False,
        description="Bypass SQLite cache and fetch fresh FACEIT data.",
    ),
) -> dict:
    player, match_history, match_stats_by_id = await _fetch_player_match_data(nickname, limit, force_refresh)
    advanced_summary = build_advanced_summary(player, match_history, match_stats_by_id)
    return build_player_insights(advanced_summary)


@app.get("/player/{nickname}/map-insights")
async def get_player_map_insights(
    nickname: str,
    limit: int = Query(
        default=settings.default_match_limit,
        ge=1,
        le=100,
        description="Number of recent CS2 matches to analyze.",
    ),
    force_refresh: bool = Query(
        default=False,
        description="Bypass SQLite cache and fetch fresh FACEIT data.",
    ),
) -> dict:
    player, match_history, match_stats_by_id = await _fetch_player_match_data(nickname, limit, force_refresh)
    advanced_summary = build_advanced_summary(player, match_history, match_stats_by_id)
    return build_map_insights(advanced_summary)


@app.get("/player/{nickname}/action-plan")
async def get_player_action_plan(
    nickname: str,
    limit: int = Query(
        default=settings.default_match_limit,
        ge=1,
        le=100,
        description="Number of recent CS2 matches to analyze.",
    ),
    force_refresh: bool = Query(
        default=False,
        description="Bypass SQLite cache and fetch fresh FACEIT data.",
    ),
) -> dict:
    player, match_history, match_stats_by_id = await _fetch_player_match_data(nickname, limit, force_refresh)
    advanced_summary = build_advanced_summary(player, match_history, match_stats_by_id)
    gameplay_insights = build_player_insights(advanced_summary)
    map_insights = build_map_insights(advanced_summary)
    return build_action_plan(advanced_summary, gameplay_insights, map_insights)


@app.post("/team/summary")
async def get_team_summary(payload: TeamAnalyticsRequest) -> dict:
    return await _build_cached_team_endpoint(payload, "summary")


@app.post("/team/insights")
async def get_team_insights(payload: TeamAnalyticsRequest) -> dict:
    return await _build_cached_team_endpoint(payload, "insights")


@app.post("/team/veto-assistant")
async def get_team_veto_assistant(payload: TeamAnalyticsRequest) -> dict:
    return await _build_cached_team_endpoint(payload, "veto_assistant")


@app.post("/team/synergy")
async def get_team_synergy(payload: TeamAnalyticsRequest) -> dict:
    return await _build_cached_team_endpoint(payload, "synergy")
