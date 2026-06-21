from __future__ import annotations

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.demo_analyzer import (
    DemoTeamCreate,
    build_team_map_demo_summary,
    build_demo_validation,
    build_team_dashboard,
    build_team_demo_summary,
    build_team_objective_demo_summary,
    build_team_player_demo_summary,
    build_team_recommendations,
    build_team_rounds_demo_summary,
    build_team_tactics_demo_summary,
    demo_store,
    ingest_uploaded_demo,
    parse_and_store_demo_file,
    sha256_file,
)


app = FastAPI(
    title="CS2 Demo Analyzer Prototype",
    description="Standalone demo ingestion and extracted-data analytics prototype.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "demo-analyzer"}


@app.post("/demo-teams")
async def create_demo_team(payload: DemoTeamCreate) -> dict:
    return await demo_store.create_team(payload)


@app.get("/demo-teams")
async def list_demo_teams() -> list[dict]:
    return await demo_store.list_teams()


@app.get("/demo-teams/{team_id}")
async def get_demo_team(team_id: str) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Demo team not found.")
    return team


@app.post("/teams")
async def create_team(payload: DemoTeamCreate) -> dict:
    return await demo_store.create_team(payload)


@app.get("/teams")
async def list_teams() -> list[dict]:
    return await demo_store.list_teams()


@app.get("/teams/{team_id}")
async def get_team(team_id: str) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    return team


@app.get("/teams/{team_id}/demo-summary")
async def get_team_demo_summary(team_id: str) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_demo_summary(team, demos)


@app.get("/teams/{team_id}/dashboard")
async def get_team_dashboard(
    team_id: str,
    trade_window_ticks: int = Query(default=320, ge=1, le=2000),
    problem_rounds_limit: int = Query(default=12, ge=1, le=50),
) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_dashboard(
        team,
        demos,
        trade_window_ticks=trade_window_ticks,
        problem_rounds_limit=problem_rounds_limit,
    )


@app.get("/teams/{team_id}/players/demo-summary")
async def get_team_players_demo_summary(team_id: str) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_player_demo_summary(team, demos)


@app.get("/teams/{team_id}/maps/demo-summary")
async def get_team_maps_demo_summary(team_id: str) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_map_demo_summary(team, demos)


@app.get("/teams/{team_id}/tactics/demo-summary")
async def get_team_tactics_demo_summary(
    team_id: str,
    trade_window_ticks: int = Query(default=320, ge=1, le=2000),
) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_tactics_demo_summary(team, demos, trade_window_ticks=trade_window_ticks)


@app.get("/teams/{team_id}/rounds/demo-summary")
async def get_team_rounds_demo_summary(
    team_id: str,
    map: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    player: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    trade_window_ticks: int = Query(default=320, ge=1, le=2000),
) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_rounds_demo_summary(
        team,
        demos,
        map_filter=map,
        tag_filter=tag,
        player_filter=player,
        limit=limit,
        trade_window_ticks=trade_window_ticks,
    )


@app.get("/teams/{team_id}/objective/demo-summary")
async def get_team_objective_demo_summary(team_id: str) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_objective_demo_summary(team, demos)


@app.get("/teams/{team_id}/recommendations")
async def get_team_recommendations(
    team_id: str,
    trade_window_ticks: int = Query(default=320, ge=1, le=2000),
    limit: int = Query(default=10, ge=1, le=50),
) -> dict:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Team not found.")
    demos = await demo_store.list_team_demos(team_id)
    return build_team_recommendations(
        team,
        demos,
        trade_window_ticks=trade_window_ticks,
        limit=limit,
    )


@app.post("/teams/{team_id}/demos/upload")
async def upload_team_demo(
    team_id: str,
    file: UploadFile = File(...),
) -> dict:
    parser_command = getattr(settings, "demo_parser_command", None)
    return await ingest_uploaded_demo(file, parser_command=parser_command, team_id=team_id)


@app.post("/demos/upload")
async def upload_demo(
    team_id: str | None = Query(default=None, description="Optional demo team ID for team-only analysis."),
    file: UploadFile = File(...),
) -> dict:
    parser_command = getattr(settings, "demo_parser_command", None)
    return await ingest_uploaded_demo(file, parser_command=parser_command, team_id=team_id)


@app.get("/demos")
async def list_demos(limit: int = Query(default=50, ge=1, le=200)) -> list[dict]:
    return await demo_store.list_demos(limit=limit)


@app.get("/demos/{demo_id}")
async def get_demo(demo_id: str) -> dict:
    demo = await demo_store.get_demo(demo_id)
    if demo is None:
        raise HTTPException(status_code=404, detail="Demo not found.")
    return demo


@app.delete("/demos/{demo_id}")
async def delete_demo(demo_id: str) -> dict:
    deleted = await demo_store.delete_demo(demo_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Demo not found.")
    return {"demo_id": demo_id, "deleted": True}


@app.post("/demos/{demo_id}/reparse")
async def reparse_demo(demo_id: str) -> dict:
    demo = await demo_store.get_demo(demo_id)
    if demo is None:
        raise HTTPException(status_code=404, detail="Demo not found.")
    if not demo.get("file_path"):
        raise HTTPException(status_code=409, detail="Demo file path is not stored.")

    file_path = demo["file_path"]
    parser_command = getattr(settings, "demo_parser_command", None)
    try:
        file_hash = await sha256_file_async(file_path)
    except FileNotFoundError:
        raise HTTPException(status_code=409, detail="Demo file is missing on disk.") from None

    reparsed = await parse_and_store_demo_file(
        file_path=file_path,
        file_name=demo.get("file_name") or demo_id,
        file_hash=file_hash,
        parser_command=parser_command,
        team_id=demo.get("team_id"),
    )
    return {**reparsed, "reparsed": True}


async def sha256_file_async(file_path: str) -> str:
    import asyncio
    from pathlib import Path

    return await asyncio.to_thread(sha256_file, Path(file_path))


@app.get("/demos/{demo_id}/validation")
async def get_demo_validation(demo_id: str) -> dict:
    demo = await demo_store.get_demo(demo_id)
    if demo is None:
        raise HTTPException(status_code=404, detail="Demo not found.")
    return build_demo_validation(demo)


@app.get("/demos/{demo_id}/analysis")
async def get_demo_analysis(demo_id: str) -> dict:
    demo = await demo_store.get_demo(demo_id)
    if demo is None:
        raise HTTPException(status_code=404, detail="Demo not found.")
    if demo.get("analysis") is None:
        raise HTTPException(status_code=409, detail="Demo has not been parsed yet.")
    return demo["analysis"]


@app.get("/demos/{demo_id}/tables")
async def get_demo_tables(demo_id: str) -> dict:
    demo = await demo_store.get_demo(demo_id)
    if demo is None:
        raise HTTPException(status_code=404, detail="Demo not found.")
    return await demo_store.get_normalized_tables(demo_id)
