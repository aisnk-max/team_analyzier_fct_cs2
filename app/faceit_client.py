from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status

from app.cache import api_request_log, cache, match_cache
from app.config import settings


PLAYER_PROFILE_TTL_SECONDS = 24 * 60 * 60
MATCH_HISTORY_TTL_SECONDS = 30 * 60
MATCH_STATS_TTL_SECONDS = 7 * 24 * 60 * 60
MATCH_DETAILS_TTL_SECONDS = 7 * 24 * 60 * 60
FORCE_REFRESH_BLOCK_THRESHOLD_PER_HOUR = 8000
ALL_REQUEST_BLOCK_THRESHOLD_PER_HOUR = 9000
RATE_LIMIT_COOLDOWN_SECONDS = 10 * 60
MATCH_STATS_MISSING_RETRY_SECONDS = 24 * 60 * 60


class AnalysisRequestTracker:
    def __init__(self, max_faceit_requests: int = 75) -> None:
        self.max_faceit_requests = max_faceit_requests
        self.faceit_requests_used = 0
        self.match_cache_hits = 0
        self.match_cache_misses = 0
        self.match_details_cache_hits = 0
        self.match_stats_cache_hits = 0
        self.match_stats_missing_count = 0
        self.requests_saved_by_match_cache = 0
        self.partial_data_warning = None
        self.cooldown_active = False

    def can_request(self) -> bool:
        return self.faceit_requests_used < self.max_faceit_requests and not self.cooldown_active

    def reserve_request(self) -> bool:
        if not self.can_request():
            self.partial_data_warning = "FACEIT request budget exceeded. Results may be partial."
            return False
        self.faceit_requests_used += 1
        return True

    def summary(self) -> Dict[str, Any]:
        return {
            "faceit_requests_used": self.faceit_requests_used,
            "match_cache_hits": self.match_cache_hits,
            "match_cache_misses": self.match_cache_misses,
            "match_details_cache_hits": self.match_details_cache_hits,
            "match_stats_cache_hits": self.match_stats_cache_hits,
            "match_stats_missing_count": self.match_stats_missing_count,
            "requests_saved_by_match_cache": self.requests_saved_by_match_cache,
            "partial_data_warning": self.partial_data_warning,
        }


class FaceitClient:
    def __init__(
        self,
        api_key: str = settings.faceit_api_key,
        base_url: str = settings.faceit_base_url,
        timeout: float = settings.request_timeout_seconds,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        if not self.api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="FACEIT_API_KEY is not configured.",
            )

        return {"Authorization": f"Bearer {self.api_key}"}

    def _cache_key(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        if not params:
            return path

        query = urlencode(sorted(params.items()))
        return f"{path}?{query}"

    async def _get(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        cache_ttl_seconds: Optional[int] = None,
        force_refresh: bool = False,
        tracker: Optional[AnalysisRequestTracker] = None,
    ) -> Dict[str, Any]:
        cache_key = self._cache_key(path, params)

        if cache_ttl_seconds is not None and not force_refresh:
            cached_response = await cache.get(cache_key)
            if cached_response is not None:
                print(f"FACEIT cache hit: {cache_key}")
                await api_request_log.log(
                    endpoint=cache_key,
                    status_code=200,
                    cache_hit=True,
                    force_refresh=force_refresh,
                    response_time_ms=0,
                )
                return cached_response

            print(f"FACEIT cache miss: {cache_key}")

        cached_fallback = None
        if cache_ttl_seconds is not None:
            cached_fallback = await cache.get(cache_key)

        real_requests_last_hour = await api_request_log.real_requests_last_hour()
        last_429_at = await api_request_log.last_429_at()
        cooldown_active = (
            last_429_at is not None
            and datetime.now(timezone.utc) - last_429_at < timedelta(seconds=RATE_LIMIT_COOLDOWN_SECONDS)
        )

        if cooldown_active:
            print(f"FACEIT cooldown enabled after 429: {cache_key}")
            if cached_fallback is not None:
                await api_request_log.log(
                    endpoint=cache_key,
                    status_code=200,
                    cache_hit=True,
                    force_refresh=force_refresh,
                    response_time_ms=0,
                    error_message="FACEIT API cooldown active after 429. Served cached data.",
                )
                return cached_fallback

            await api_request_log.log(
                endpoint=cache_key,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=0,
                error_message="FACEIT API cooldown active after 429. No cached data available.",
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="FACEIT API usage is too high. Serving cached data only.",
            )

        if real_requests_last_hour > ALL_REQUEST_BLOCK_THRESHOLD_PER_HOUR:
            print(f"FACEIT safety guard blocked all new requests: {cache_key}")
            if cached_fallback is not None:
                await api_request_log.log(
                    endpoint=cache_key,
                    status_code=200,
                    cache_hit=True,
                    force_refresh=force_refresh,
                    response_time_ms=0,
                    error_message="FACEIT API usage is too high. Served cached data only.",
                )
                return cached_fallback

            await api_request_log.log(
                endpoint=cache_key,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=0,
                error_message="FACEIT API usage is too high. No cached data available.",
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="FACEIT API usage is too high. Serving cached data only.",
            )

        if force_refresh and real_requests_last_hour > FORCE_REFRESH_BLOCK_THRESHOLD_PER_HOUR:
            print(f"FACEIT safety guard blocked force_refresh: {cache_key}")
            if cached_fallback is not None:
                await api_request_log.log(
                    endpoint=cache_key,
                    status_code=200,
                    cache_hit=True,
                    force_refresh=force_refresh,
                    response_time_ms=0,
                    error_message="FACEIT force_refresh blocked by API usage safety guard. Served cached data.",
                )
                return cached_fallback

            await api_request_log.log(
                endpoint=cache_key,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=0,
                error_message="FACEIT force_refresh blocked by API usage safety guard. No cached data available.",
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="FACEIT API usage is too high. Serving cached data only.",
            )

        url = f"{self.base_url}{path}"
        start_time = time.perf_counter()
        response_status_code = None

        try:
            if tracker is not None and not tracker.reserve_request():
                await api_request_log.log(
                    endpoint=cache_key,
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    cache_hit=False,
                    force_refresh=force_refresh,
                    response_time_ms=0,
                    error_message="FACEIT request budget exceeded. Results may be partial.",
                )
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="FACEIT request budget exceeded. Results may be partial.",
                )
            print(f"FACEIT real API request: {cache_key}")
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, headers=self._headers(), params=params)
                response_status_code = response.status_code
        except httpx.TimeoutException as exc:
            await api_request_log.log(
                endpoint=cache_key,
                status_code=response_status_code,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=(time.perf_counter() - start_time) * 1000,
                error_message="FACEIT API request timed out.",
            )
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="FACEIT API request timed out.",
            ) from exc
        except httpx.HTTPError as exc:
            await api_request_log.log(
                endpoint=cache_key,
                status_code=response_status_code,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=(time.perf_counter() - start_time) * 1000,
                error_message="Could not reach FACEIT API.",
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not reach FACEIT API.",
            ) from exc

        response_time_ms = (time.perf_counter() - start_time) * 1000

        if response.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
            print(f"FACEIT 429 rate limit: {cache_key}")
            print("FACEIT cooldown enabled for 10 minutes.")
            if tracker is not None:
                tracker.cooldown_active = True
                tracker.partial_data_warning = "FACEIT API rate limit reached. Serving cached data only where possible."
            await api_request_log.log(
                endpoint=cache_key,
                status_code=response.status_code,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=response_time_ms,
                error_message="FACEIT API returned 429 Too Many Requests.",
            )

            if cached_fallback is not None:
                return cached_fallback

            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="FACEIT API usage is too high. Serving cached data only.",
            )

        if response.status_code == status.HTTP_401_UNAUTHORIZED:
            await api_request_log.log(
                endpoint=cache_key,
                status_code=response.status_code,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=response_time_ms,
                error_message="FACEIT API authentication failed.",
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="FACEIT API authentication failed.",
            )

        if response.status_code == status.HTTP_404_NOT_FOUND:
            await api_request_log.log(
                endpoint=cache_key,
                status_code=response.status_code,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=response_time_ms,
                error_message="FACEIT resource not found.",
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="FACEIT resource not found.",
            )

        if response.status_code >= 400:
            await api_request_log.log(
                endpoint=cache_key,
                status_code=response.status_code,
                cache_hit=False,
                force_refresh=force_refresh,
                response_time_ms=response_time_ms,
                error_message="FACEIT API returned an error.",
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={
                    "message": "FACEIT API returned an error.",
                    "status_code": response.status_code,
                },
            )

        response_json = response.json()
        await api_request_log.log(
            endpoint=cache_key,
            status_code=response.status_code,
            cache_hit=False,
            force_refresh=force_refresh,
            response_time_ms=response_time_ms,
        )

        if cache_ttl_seconds is not None:
            await cache.set(cache_key, response_json, cache_ttl_seconds)

        return response_json

    async def get_player_by_nickname(
        self,
        nickname: str,
        force_refresh: bool = False,
        tracker: Optional[AnalysisRequestTracker] = None,
    ) -> Dict[str, Any]:
        return await self._get(
            "/players",
            params={"nickname": nickname, "game": "cs2"},
            cache_ttl_seconds=PLAYER_PROFILE_TTL_SECONDS,
            force_refresh=force_refresh,
            tracker=tracker,
        )

    async def get_recent_cs2_matches(
        self,
        player_id: str,
        limit: int,
        force_refresh: bool = False,
        tracker: Optional[AnalysisRequestTracker] = None,
    ) -> Dict[str, Any]:
        return await self._get(
            f"/players/{player_id}/history",
            params={"game": "cs2", "limit": limit},
            cache_ttl_seconds=MATCH_HISTORY_TTL_SECONDS,
            force_refresh=force_refresh,
            tracker=tracker,
        )

    async def get_match_stats(
        self,
        match_id: str,
        force_refresh: bool = False,
        force_refresh_match: bool = False,
        tracker: Optional[AnalysisRequestTracker] = None,
    ) -> Dict[str, Any]:
        cached_match = await match_cache.get(match_id)
        now = datetime.now(timezone.utc)

        if cached_match and cached_match.get("stats_available") and not force_refresh_match:
            if tracker is not None:
                tracker.match_cache_hits += 1
                tracker.match_stats_cache_hits += 1
                tracker.requests_saved_by_match_cache += 1
            return cached_match["match_stats_json"]

        if cached_match and cached_match.get("stats_missing") and not force_refresh_match:
            fetched_at = cached_match.get("stats_fetched_at") or cached_match.get("updated_at")
            fetched_at_dt = datetime.fromisoformat(fetched_at) if fetched_at else None
            if fetched_at_dt and now - fetched_at_dt < timedelta(seconds=MATCH_STATS_MISSING_RETRY_SECONDS):
                if tracker is not None:
                    tracker.match_cache_hits += 1
                    tracker.match_stats_missing_count += 1
                    tracker.requests_saved_by_match_cache += 1
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="FACEIT match stats not available.")

        if tracker is not None:
            tracker.match_cache_misses += 1

        try:
            response = await self._get(
                f"/matches/{match_id}/stats",
                cache_ttl_seconds=MATCH_STATS_TTL_SECONDS,
                force_refresh=force_refresh_match,
                tracker=tracker,
            )
        except HTTPException as exc:
            if exc.status_code == status.HTTP_404_NOT_FOUND:
                await match_cache.mark_stats_missing(match_id, "FACEIT match stats not available.")
                if tracker is not None:
                    tracker.match_stats_missing_count += 1
            raise

        await match_cache.set_stats(match_id, response)
        return response

    async def get_match_details(
        self,
        match_id: str,
        force_refresh: bool = False,
        force_refresh_match: bool = False,
        tracker: Optional[AnalysisRequestTracker] = None,
    ) -> Dict[str, Any]:
        cached_match = await match_cache.get(match_id)

        if cached_match and cached_match.get("details_available") and not force_refresh_match:
            if tracker is not None:
                tracker.match_cache_hits += 1
                tracker.match_details_cache_hits += 1
                tracker.requests_saved_by_match_cache += 1
            return cached_match["match_details_json"]

        if tracker is not None:
            tracker.match_cache_misses += 1

        response = await self._get(
            f"/matches/{match_id}",
            cache_ttl_seconds=MATCH_DETAILS_TTL_SECONDS,
            force_refresh=force_refresh_match,
            tracker=tracker,
        )
        await match_cache.set_details(match_id, response)
        return response


faceit_client = FaceitClient()
