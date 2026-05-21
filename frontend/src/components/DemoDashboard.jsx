import React, { useEffect, useMemo, useState } from "react";

import {
  createDemoTeam,
  deleteDemo,
  fetchDemoTeamDashboard,
  fetchDemoTeams,
  fetchTeamDemos,
  reparseDemo,
  uploadTeamDemo,
} from "../api";

function value(input, suffix = "") {
  return input == null || input === "" ? "N/A" : `${input}${suffix}`;
}

function percent(input) {
  return input == null || input === "" ? "N/A" : `${input}%`;
}

function severityClass(severity) {
  if (severity === "high" || severity === "critical") {
    return "demo-rec-high";
  }
  if (severity === "medium") {
    return "demo-rec-medium";
  }
  return "demo-rec-low";
}

function formatDate(input) {
  if (!input) {
    return "N/A";
  }

  return new Date(input).toLocaleString();
}

function tagLabel(tags = []) {
  return tags.length ? tags.join(", ") : "none";
}

function TeamCreateForm({ onCreate, loading }) {
  const [name, setName] = useState("My Demo Stack");
  const [players, setPlayers] = useState(["", "", "", "", ""]);

  function updatePlayer(index, nextValue) {
    setPlayers((current) => current.map((player, playerIndex) => (playerIndex === index ? nextValue : player)));
  }

  function handleSubmit(event) {
    event.preventDefault();
    const nicknames = players.map((player) => player.trim()).filter(Boolean);
    if (!nicknames.length) {
      return;
    }
    onCreate({ name: name.trim() || "My Demo Stack", nicknames });
  }

  return (
    <form className="demo-control-panel panel" onSubmit={handleSubmit}>
      <div className="section-heading">
        <p className="eyebrow">Demo Teams</p>
        <h3>Create Team</h3>
      </div>
      <div className="demo-form-grid">
        <label>
          <span>Team Name</span>
          <input value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        {players.map((player, index) => (
          <label key={index}>
            <span>Player {index + 1}</span>
            <input
              value={player}
              onChange={(event) => updatePlayer(index, event.target.value)}
              placeholder="Nickname"
            />
          </label>
        ))}
      </div>
      <button type="submit" disabled={loading || players.every((player) => !player.trim())}>
        {loading ? "Creating..." : "Create Team"}
      </button>
    </form>
  );
}

function TeamPicker({ teams, selectedTeamId, onSelect, onRefresh }) {
  return (
    <section className="demo-control-panel panel">
      <div className="section-heading">
        <p className="eyebrow">Workspace</p>
        <h3>Team Selector</h3>
      </div>
      <div className="demo-picker-row">
        <select value={selectedTeamId || ""} onChange={(event) => onSelect(event.target.value)}>
          <option value="">Select team</option>
          {teams.map((team) => (
            <option key={team.team_id} value={team.team_id}>
              {team.name}
            </option>
          ))}
        </select>
        <button type="button" onClick={onRefresh}>
          Refresh
        </button>
      </div>
      <p className="muted-copy">{teams.length} team(s) available from the demo analyzer service.</p>
    </section>
  );
}

function DemoUpload({ selectedTeamId, onUpload, loading }) {
  const [file, setFile] = useState(null);

  function handleSubmit(event) {
    event.preventDefault();
    if (!file || !selectedTeamId) {
      return;
    }
    onUpload(file);
    setFile(null);
    event.currentTarget.reset();
  }

  return (
    <form className="demo-control-panel panel" onSubmit={handleSubmit}>
      <div className="section-heading">
        <p className="eyebrow">Ingestion</p>
        <h3>Upload Demo</h3>
      </div>
      <input
        type="file"
        accept=".dem,.json,application/json"
        disabled={!selectedTeamId || loading}
        onChange={(event) => setFile(event.target.files?.[0] || null)}
      />
      {file && (
        <p className="muted-copy">
          Selected {file.name} ({Math.round(file.size / 1024 / 1024)} MB)
        </p>
      )}
      <button type="submit" disabled={!selectedTeamId || !file || loading}>
        {loading ? "Uploading and parsing..." : "Upload"}
      </button>
      {loading && <p className="muted-copy">Large `.dem` files can take a little while to upload and parse.</p>}
    </form>
  );
}

function UploadNotice({ result }) {
  if (!result) {
    return null;
  }

  if (result.duplicate) {
    return (
      <section className="alert demo-upload-notice">
        This file already exists as demo {result.duplicate_of_demo_id}. It was not added again.
        {result.team_id ? "" : " The existing demo is not attached to the selected team."}
      </section>
    );
  }

  if (result.status === "needs_parser") {
    return (
      <section className="alert demo-upload-notice">
        Demo was saved, but parsing failed. Status: needs_parser. {result.parser_error || "Check parser diagnostics."}
      </section>
    );
  }

  return (
    <section className="demo-success demo-upload-notice">
      Uploaded {result.file_name || result.demo_id}. Status: {result.status || "parsed"}.
    </section>
  );
}

function RecommendationPanel({ recommendations = [] }) {
  return (
    <section className="panel demo-recommendations">
      <div className="section-heading">
        <p className="eyebrow">Coach Brain</p>
        <h3>Top Recommendations</h3>
      </div>
      <div className="demo-recommendation-grid">
        {recommendations.length ? (
          recommendations.map((item) => (
            <article className={severityClass(item.severity)} key={item.id}>
              <div>
                <span>{value(item.category)} - {value(item.severity)}</span>
                <strong>{item.title}</strong>
              </div>
              <p>{item.detail}</p>
              <small>{item.action}</small>
            </article>
          ))
        ) : (
          <p className="muted-copy">No coaching signals yet.</p>
        )}
      </div>
    </section>
  );
}

function DashboardCards({ dashboard }) {
  const demoSummary = dashboard?.demo_summary || {};
  const tactics = dashboard?.tactics_summary?.team || {};
  const objectives = dashboard?.objective_summary?.team || {};
  const quality = dashboard?.data_quality || {};

  return (
    <section className="team-stat-grid demo-stat-grid" aria-label="Demo dashboard stats">
      <article>
        <span>Demos</span>
        <strong>{value(demoSummary.demos_analyzed)}</strong>
      </article>
      <article>
        <span>Winrate</span>
        <strong>{percent(demoSummary.winrate)}</strong>
      </article>
      <article>
        <span>Rounds</span>
        <strong>{value(demoSummary.total_rounds)}</strong>
      </article>
      <article>
        <span>Trade Rate</span>
        <strong>{percent(tactics.traded_death_rate)}</strong>
      </article>
      <article>
        <span>Post-Plant</span>
        <strong>{percent(objectives.postplant_conversion)}</strong>
      </article>
      <article>
        <span>Retakes</span>
        <strong>{percent(objectives.retake_success)}</strong>
      </article>
      <article>
        <span>Warnings</span>
        <strong>{value(quality.health_counts?.warning || 0)}</strong>
      </article>
      <article>
        <span>Errors</span>
        <strong>{value(quality.health_counts?.error || 0)}</strong>
      </article>
    </section>
  );
}

function PlayersTable({ players = [], tacticsPlayers = [] }) {
  const tacticsByNickname = new Map(tacticsPlayers.map((player) => [player.nickname, player]));

  return (
    <section className="panel">
      <div className="section-heading">
        <p className="eyebrow">Players</p>
        <h3>Demo Player Summary</h3>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Player</th>
              <th>Demos</th>
              <th>KD</th>
              <th>ADR</th>
              <th>HS%</th>
              <th>Opening</th>
              <th>Traded Deaths</th>
              <th>Untraded</th>
            </tr>
          </thead>
          <tbody>
            {players.length ? (
              players.map((player) => {
                const tactics = tacticsByNickname.get(player.nickname) || {};
                return (
                  <tr key={player.nickname}>
                    <td>{player.nickname}</td>
                    <td>{value(player.demos_played)}</td>
                    <td>{value(player.kd)}</td>
                    <td>{value(player.avg_adr)}</td>
                    <td>{percent(player.avg_headshot_percent)}</td>
                    <td>{percent(tactics.opening_success)}</td>
                    <td>{percent(tactics.traded_death_rate)}</td>
                    <td>{value(tactics.untraded_deaths)}</td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan="8">No player demo data yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function MapsTable({ maps = [], tacticMaps = [], objectiveMaps = [] }) {
  const tacticsByMap = new Map(tacticMaps.map((map) => [map.map, map]));
  const objectivesByMap = new Map(objectiveMaps.map((map) => [map.map, map]));

  return (
    <section className="panel">
      <div className="section-heading">
        <p className="eyebrow">Maps</p>
        <h3>Map Pool</h3>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Map</th>
              <th>Demos</th>
              <th>WR</th>
              <th>KD</th>
              <th>ADR</th>
              <th>Opening</th>
              <th>Trade Rate</th>
              <th>Post-Plant</th>
              <th>Retake</th>
            </tr>
          </thead>
          <tbody>
            {maps.length ? (
              maps.map((map) => {
                const tactics = tacticsByMap.get(map.map) || {};
                const objectives = objectivesByMap.get(map.map) || {};
                return (
                  <tr key={map.map}>
                    <td>{map.map}</td>
                    <td>{value(map.demos)}</td>
                    <td>{percent(map.winrate)}</td>
                    <td>{value(map.kd)}</td>
                    <td>{value(map.avg_adr)}</td>
                    <td>{percent(tactics.opening_success)}</td>
                    <td>{percent(tactics.traded_death_rate)}</td>
                    <td>{percent(objectives.postplant_conversion)}</td>
                    <td>{percent(objectives.retake_success)}</td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan="9">No map demo data yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function RoundsTable({ rounds = [] }) {
  const [tagFilter, setTagFilter] = useState("all");
  const tags = useMemo(
    () => Array.from(new Set(rounds.flatMap((round) => round.problem_tags || []))).sort(),
    [rounds]
  );
  const filteredRounds = tagFilter === "all"
    ? rounds
    : rounds.filter((round) => (round.problem_tags || []).includes(tagFilter));

  return (
    <section className="panel">
      <div className="demo-table-heading">
        <div className="section-heading">
          <p className="eyebrow">Rounds</p>
          <h3>Recent Problem Rounds</h3>
        </div>
        <select value={tagFilter} onChange={(event) => setTagFilter(event.target.value)}>
          <option value="all">All tags</option>
          {tags.map((tag) => (
            <option key={tag} value={tag}>
              {tag}
            </option>
          ))}
        </select>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Map</th>
              <th>Round</th>
              <th>Side</th>
              <th>Result</th>
              <th>Tags</th>
              <th>Severity</th>
            </tr>
          </thead>
          <tbody>
            {filteredRounds.length ? (
              filteredRounds.map((round) => (
                <tr key={`${round.demo_id}-${round.round}-${round.team_side}`}>
                  <td>{round.map}</td>
                  <td>{value(round.round)}</td>
                  <td>{value(round.team_side)}</td>
                  <td>{value(round.team_result)}</td>
                  <td>{tagLabel(round.problem_tags)}</td>
                  <td>{value(round.severity)}</td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan="6">No matching problem rounds.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function DemosTable({ demos = [], onDelete, onReparse, busyDemoId }) {
  return (
    <section className="panel">
      <div className="section-heading">
        <p className="eyebrow">Demos</p>
        <h3>Uploaded Files</h3>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>File</th>
              <th>Status</th>
              <th>Map</th>
              <th>Created</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {demos.length ? (
              demos.map((demo) => (
                <tr key={demo.demo_id}>
                  <td>{demo.file_name}</td>
                  <td>{demo.status}</td>
                  <td>{demo.map_name || "N/A"}</td>
                  <td>{formatDate(demo.created_at)}</td>
                  <td>
                    <div className="demo-row-actions">
                      <button type="button" disabled={busyDemoId === demo.demo_id} onClick={() => onReparse(demo.demo_id)}>
                        Reparse
                      </button>
                      <button type="button" disabled={busyDemoId === demo.demo_id} onClick={() => onDelete(demo.demo_id)}>
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan="5">No demos uploaded for this team yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function DemoDashboard() {
  const [teams, setTeams] = useState([]);
  const [selectedTeamId, setSelectedTeamId] = useState("");
  const [dashboard, setDashboard] = useState(null);
  const [demos, setDemos] = useState([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [busyDemoId, setBusyDemoId] = useState("");
  const [uploadResult, setUploadResult] = useState(null);
  const [error, setError] = useState("");

  const selectedTeam = teams.find((team) => team.team_id === selectedTeamId);

  async function loadTeams(nextSelectedTeamId = selectedTeamId) {
    setError("");
    const nextTeams = await fetchDemoTeams();
    setTeams(nextTeams);
    if (!nextSelectedTeamId && nextTeams[0]) {
      setSelectedTeamId(nextTeams[0].team_id);
    }
  }

  async function loadDashboard(teamId = selectedTeamId) {
    if (!teamId) {
      setDashboard(null);
      setDemos([]);
      return;
    }

    setLoading(true);
    setError("");
    try {
      const [nextDashboard, nextDemos] = await Promise.all([
        fetchDemoTeamDashboard(teamId),
        fetchTeamDemos(teamId),
      ]);
      setDashboard(nextDashboard);
      setDemos(nextDemos);
    } catch (requestError) {
      setDashboard(null);
      setDemos([]);
      setError(requestError.message || "Could not load demo dashboard.");
    } finally {
      setLoading(false);
    }
  }

  async function handleCreate(payload) {
    setCreating(true);
    setError("");
    try {
      const team = await createDemoTeam(payload);
      await loadTeams(team.team_id);
      setSelectedTeamId(team.team_id);
      await loadDashboard(team.team_id);
    } catch (requestError) {
      setError(requestError.message || "Could not create team.");
    } finally {
      setCreating(false);
    }
  }

  async function handleUpload(file) {
    setUploading(true);
    setError("");
    setUploadResult(null);
    try {
      const result = await uploadTeamDemo(selectedTeamId, file);
      setUploadResult(result);
      await loadDashboard(selectedTeamId);
    } catch (requestError) {
      setError(requestError.message || "Could not upload demo.");
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(demoId) {
    setBusyDemoId(demoId);
    setError("");
    try {
      await deleteDemo(demoId);
      await loadDashboard(selectedTeamId);
    } catch (requestError) {
      setError(requestError.message || "Could not delete demo.");
    } finally {
      setBusyDemoId("");
    }
  }

  async function handleReparse(demoId) {
    setBusyDemoId(demoId);
    setError("");
    try {
      await reparseDemo(demoId);
      await loadDashboard(selectedTeamId);
    } catch (requestError) {
      setError(requestError.message || "Could not reparse demo.");
    } finally {
      setBusyDemoId("");
    }
  }

  useEffect(() => {
    loadTeams().catch((requestError) => {
      setError(requestError.message || "Could not load demo teams.");
    });
  }, []);

  useEffect(() => {
    loadDashboard(selectedTeamId);
  }, [selectedTeamId]);

  return (
    <div className="demo-dashboard">
      <div className="demo-controls">
        <TeamCreateForm onCreate={handleCreate} loading={creating} />
        <TeamPicker
          teams={teams}
          selectedTeamId={selectedTeamId}
          onSelect={setSelectedTeamId}
          onRefresh={() => loadTeams()}
        />
        <DemoUpload selectedTeamId={selectedTeamId} onUpload={handleUpload} loading={uploading} />
      </div>

      {error && <div className="alert">{error}</div>}
      <UploadNotice result={uploadResult} />

      {!selectedTeamId && !error && (
        <section className="empty-state">
          <h2>Create or select a demo team</h2>
          <p>Upload parsed JSON or CS2 demos to build tactical summaries, problem rounds, and coaching signals.</p>
        </section>
      )}

      {loading && (
        <section className="loading-state panel">
          <div className="loader" />
          <p>Loading demo dashboard...</p>
        </section>
      )}

      {selectedTeamId && dashboard && !loading && (
        <div className="dashboard team-dashboard">
          <section className="panel demo-team-header">
            <div className="section-heading">
              <p className="eyebrow">Demo Dashboard</p>
              <h3>{selectedTeam?.name || dashboard.team_name || "Demo Team"}</h3>
            </div>
            <p className="muted-copy">
              {value(dashboard.demo_summary?.demos_analyzed)} demo(s), {value(dashboard.rounds_summary?.rounds_matched)} tagged round(s),
              generated {formatDate(dashboard.generated_at)}.
            </p>
          </section>

          <DashboardCards dashboard={dashboard} />
          <RecommendationPanel recommendations={dashboard.top_recommendations || []} />

          <div className="content-grid">
            <PlayersTable
              players={dashboard.players_summary?.players || []}
              tacticsPlayers={dashboard.tactics_summary?.players || []}
            />
            <MapsTable
              maps={dashboard.maps_summary?.maps || []}
              tacticMaps={dashboard.tactics_summary?.maps || []}
              objectiveMaps={dashboard.objective_summary?.maps || []}
            />
          </div>

          <RoundsTable rounds={dashboard.recent_problem_rounds || []} />
          <DemosTable demos={demos} onDelete={handleDelete} onReparse={handleReparse} busyDemoId={busyDemoId} />
        </div>
      )}
    </div>
  );
}
