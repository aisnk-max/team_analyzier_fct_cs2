import React, { useState } from "react";

import { fetchTeamAnalytics } from "../api";
import TeamMapPool from "./TeamMapPool";
import TeamVetoAssistant from "./TeamVetoAssistant";

function value(value, suffix = "") {
  return value == null || value === "" ? "N/A" : `${value}${suffix}`;
}

function percent(value) {
  if (value == null || value === "") {
    return "N/A";
  }

  const number = Number(value);
  if (Number.isNaN(number)) {
    return `${value}%`;
  }

  const normalized = number >= 0 && number <= 1 ? number * 100 : number;
  return `${Number(normalized.toFixed(2))}%`;
}

function roleLabel(player) {
  const confidence = player.role_confidence == null ? "" : ` (${Math.round(Number(player.role_confidence) * 100)}%)`;
  return `${player.estimated_role || "N/A"}${confidence}`;
}

function roleScoreTitle(player) {
  return Object.entries(player.role_scores || {})
    .map(([role, score]) => `${role}: ${score}`)
    .join("\n") || undefined;
}

function scoreLabel(score) {
  if (!score) {
    return "N/A";
  }

  if (typeof score === "string") {
    return score;
  }

  if (Array.isArray(score)) {
    return score.join("-");
  }

  if (typeof score === "object") {
    return Object.values(score).join("-");
  }

  return String(score);
}

function listItems(items = []) {
  return items.length ? (
    <ul>
      {items.map((item, index) => (
        <li key={`${item}-${index}`}>{item}</li>
      ))}
    </ul>
  ) : (
    <p className="muted-copy">No signal yet.</p>
  );
}

function playerList(players = []) {
  return players.length ? players.join(" + ") : "N/A";
}

function profileText(profile) {
  if (!profile) {
    return "N/A";
  }

  return profile.note || profile.profile || "N/A";
}

function synergyBadgeClass(badge) {
  const normalized = String(badge || "").toLowerCase();
  if (normalized.includes("strong")) {
    return "synergy-badge-green";
  }
  if (normalized.includes("stable")) {
    return "synergy-badge-blue";
  }
  if (normalized.includes("risky")) {
    return "synergy-badge-red";
  }
  return "synergy-badge-orange";
}

function SynergyBadges({ badges = [] }) {
  if (!badges.length) {
    return null;
  }

  return (
    <div className="synergy-badges">
      {badges.map((badge) => (
        <span className={`synergy-badge ${synergyBadgeClass(badge)}`} key={badge}>
          {badge}
        </span>
      ))}
    </div>
  );
}

function SynergySummaryCard({ title, item }) {
  return (
    <article>
      <span>{title}</span>
      <strong>{playerList(item?.players)}</strong>
      <small>
        {value(item?.matches)} matches - {percent(item?.winrate)} WR - score {value(item?.synergy_score)}
      </small>
      <SynergyBadges badges={item?.badges || []} />
    </article>
  );
}

function SynergyTable({ title, rows = [] }) {
  return (
    <section className="panel synergy-table-panel">
      <div className="section-heading">
        <p className="eyebrow">Team Synergy</p>
        <h3>{title}</h3>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Players</th>
              <th>Matches</th>
              <th>Winrate</th>
              <th>KD</th>
              <th>ADR</th>
              <th>Entry</th>
              <th>Utility</th>
              <th>Score</th>
            </tr>
          </thead>
          <tbody>
            {rows.length ? (
              rows.map((row) => (
                <tr key={row.players?.join("-") || row.matches}>
                  <td>
                    <strong className="synergy-player-list">{playerList(row.players)}</strong>
                    <SynergyBadges badges={row.badges || []} />
                  </td>
                  <td>{value(row.matches)}</td>
                  <td>{percent(row.winrate)}</td>
                  <td>{value(row.avg_team_kd)}</td>
                  <td>{value(row.avg_team_adr)}</td>
                  <td>{percent(row.avg_entry_success)}</td>
                  <td>{value(row.avg_utility_damage)}</td>
                  <td>{value(row.synergy_score)}</td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan="8">No qualified samples yet.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function TeamSynergy({ synergy }) {
  const summaries = synergy?.summaries || {};
  const insights = synergy?.insights || {};
  const fullStack = summaries.full_stack_summary;

  return (
    <>
      <section className="panel team-synergy-panel">
        <div className="section-heading">
          <p className="eyebrow">Team Synergy</p>
          <h3>Lineup Chemistry</h3>
        </div>
        <div className="synergy-summary-grid">
          <SynergySummaryCard title="Best Duo" item={summaries.best_duos?.[0]} />
          <SynergySummaryCard title="Best Trio" item={summaries.best_trios?.[0]} />
          <SynergySummaryCard title="Best 4-Man Core" item={summaries.best_4man_lineups?.[0]} />
          <SynergySummaryCard title="Full Stack Performance" item={fullStack} />
        </div>
        <div className="synergy-risk-block">
          <span>Risky Lineups</span>
          {(insights.risky_lineups || []).length ? (
            <div className="synergy-risk-list">
              {insights.risky_lineups.map((lineup) => (
                <article key={lineup.players?.join("-")}>
                  <strong>{playerList(lineup.players)}</strong>
                  <small>
                    {value(lineup.matches)} matches - {percent(lineup.winrate)} WR - score {value(lineup.synergy_score)}
                  </small>
                  <SynergyBadges badges={lineup.badges || []} />
                </article>
              ))}
            </div>
          ) : (
            <p className="muted-copy">No risky qualified lineups detected.</p>
          )}
        </div>
        <div className="insight-list insight-green">
          {listItems(insights.synergy_recommendations || [])}
        </div>
        <p className="muted-copy">
          FACEIT requests {value(synergy?.api_usage?.faceit_requests_used)} - match cache hits{" "}
          {value(synergy?.api_usage?.match_cache_hits)} - served from cache{" "}
          {synergy?.api_usage?.served_from_cache ? "yes" : "no"}
        </p>
      </section>
      <SynergyTable title="Duo Synergy" rows={synergy?.duos || []} />
      <SynergyTable title="Trio Synergy" rows={synergy?.trios || []} />
      <SynergyTable title="4-Man Lineups" rows={synergy?.four_player_lineups || []} />
    </>
  );
}

function TeamForm({ onSubmit, loading }) {
  const [teamName, setTeamName] = useState("My Stack");
  const [players, setPlayers] = useState(["", "", "", "", ""]);
  const [perPlayerLimit, setPerPlayerLimit] = useState(100);
  const [maxMatches, setMaxMatches] = useState(100);
  const [stackDetectionMode, setStackDetectionMode] = useState("relaxed_stack");

  function updatePlayer(index, nextValue) {
    setPlayers((current) => current.map((player, playerIndex) => (playerIndex === index ? nextValue : player)));
  }

  function handleSubmit(event) {
    event.preventDefault();
    const forceRefresh = event.nativeEvent?.submitter?.value === "refresh";
    onSubmit({
      team_name: teamName.trim() || "My Stack",
      players: players.map((player) => player.trim()),
      per_player_limit: Number(perPlayerLimit),
      max_matches_to_analyze: Number(maxMatches),
      stack_detection_mode: stackDetectionMode,
      minimum_players_together:
        stackDetectionMode === "strict_full_stack" ? 5 : stackDetectionMode === "core_stack" ? 3 : 4,
      strict_full_stack: stackDetectionMode === "strict_full_stack",
    }, forceRefresh);
  }

  return (
    <form className="team-form panel" onSubmit={handleSubmit}>
      <div className="section-heading">
        <p className="eyebrow">Team Analytics</p>
        <h3>Analyze 5-Stack</h3>
      </div>
      <div className="team-form-grid">
        <label>
          <span>Team Name</span>
          <input value={teamName} onChange={(event) => setTeamName(event.target.value)} />
        </label>
        {players.map((player, index) => (
          <label key={index}>
            <span>Player {index + 1}</span>
            <input
              value={player}
              onChange={(event) => updatePlayer(index, event.target.value)}
              placeholder={`FACEIT nickname ${index + 1}`}
              required
            />
          </label>
        ))}
        <label>
          <span>History Window</span>
          <select value={perPlayerLimit} onChange={(event) => setPerPlayerLimit(event.target.value)}>
            <option value="100">100 per player</option>
            <option value="200">200 per player</option>
            <option value="300">300 per player</option>
          </select>
        </label>
        <label>
          <span>Analyze Limit</span>
          <select value={maxMatches} onChange={(event) => setMaxMatches(event.target.value)}>
            <option value="25">25 matches</option>
            <option value="50">50 matches</option>
            <option value="100">100 matches</option>
          </select>
        </label>
        <label>
          <span>Stack Detection</span>
          <select value={stackDetectionMode} onChange={(event) => setStackDetectionMode(event.target.value)}>
            <option value="strict_full_stack">Full stack only</option>
            <option value="relaxed_stack">Relaxed (4/5)</option>
            <option value="core_stack">Core lineup (3/5)</option>
          </select>
        </label>
      </div>
      <div className="team-form-actions">
      <button type="submit" value="analyze" disabled={loading}>
        {loading ? "Analyzing..." : "Analyze Team"}
      </button>
      <button type="submit" value="refresh" disabled={loading}>
        Refresh
      </button>
      </div>
    </form>
  );
}

function TeamDashboard({ summary, insights, veto, synergy }) {
  const roleAssignments = insights?.team_adjustments?.role_assignments || {};
  const metadata = summary?.debug_metadata || {};
  const cacheMetadata = summary?.team_cache_metadata || {};
  const servedFromCache = Boolean(cacheMetadata.served_from_team_cache);
  const partialWarning = cacheMetadata.partial_data_warning || metadata?.api_usage?.partial_data_warning;

  return (
    <div className="dashboard team-dashboard">
      {summary?.message && (
        <section className="alert">
          {summary.message} {summary.suggestion}
        </section>
      )}

      <section className="panel">
        <div className="section-heading">
          <p className="eyebrow">Team Overview</p>
          <h3>{summary?.team_name || "Team"}</h3>
        </div>
        <div className={`team-cache-badge ${servedFromCache ? "team-cache-hit" : "team-cache-fresh"}`}>
          {servedFromCache ? "Cached team analysis" : "Fresh team analysis"}
          <span>
            Age {value(cacheMetadata.team_cache_age_seconds)}s - FACEIT requests {value(cacheMetadata.faceit_requests_used)}
            {" "} - Match cache hits {value(cacheMetadata.match_cache_hits)}
            {" "} - Missing stats {value(cacheMetadata.match_stats_missing_count)}
          </span>
        </div>
        {partialWarning && <p className="muted-copy warning-copy">{partialWarning}</p>}
        <div className="team-stat-grid">
          <article>
            <span>Winrate</span>
            <strong>{percent(summary?.winrate)}</strong>
          </article>
          <article>
            <span>Detected Stack Games</span>
            <strong>{value(summary?.detected_stack_matches)}</strong>
          </article>
          <article>
            <span>Fully Analyzed Games</span>
            <strong>{value(summary?.analyzed_matches_with_stats ?? summary?.matches_analyzed)}</strong>
          </article>
          <article>
            <span>Missing FACEIT Stats</span>
            <strong>{value(summary?.excluded_due_to_missing_stats)}</strong>
          </article>
          <article>
            <span>Team KD</span>
            <strong>{value(summary?.team_avg_kd)}</strong>
          </article>
          <article>
            <span>Team ADR</span>
            <strong>{value(summary?.team_avg_adr)}</strong>
          </article>
          <article>
            <span>Team HS%</span>
            <strong>{percent(summary?.team_avg_hs_percent)}</strong>
          </article>
          <article>
            <span>Round Diff</span>
            <strong>{value(summary?.team_avg_round_diff)}</strong>
          </article>
          <article>
            <span>Sample</span>
            <strong>{value(insights?.sample_quality)}</strong>
          </article>
          <article>
            <span>Confidence</span>
            <strong>{value(insights?.confidence_score)}</strong>
          </article>
          <article>
            <span>Full Stack</span>
            <strong>{value(summary?.full_stack_detected ?? summary?.full_stack_matches)}</strong>
          </article>
          <article>
            <span>4-Stack</span>
            <strong>{value(summary?.four_stack_detected ?? summary?.four_stack_matches)}</strong>
          </article>
          <article>
            <span>Core Stack</span>
            <strong>{value(summary?.core_stack_detected ?? summary?.core_stack_matches)}</strong>
          </article>
        </div>
        <p className="muted-copy">
          Detected games are counted from match rosters. Fully analyzed games require FACEIT match stats, which are not
          always available through the public API.
        </p>
        <p className="muted-copy">
          Discovery: {value(metadata.discovery_method)} - mode {value(summary?.stack_detection_mode)} - minimum{" "}
          {value(summary?.minimum_players_together)} together - candidates {value(metadata.total_candidate_match_ids)} -
          detected {value(metadata.detected_stack_matches ?? metadata.flexible_stack_match_ids_found)}
        </p>
      </section>

      <section className="panel">
        <div className="section-heading">
          <p className="eyebrow">Identity</p>
          <h3>Team Identity</h3>
        </div>
        <div className="team-identity">
          <strong>{value(insights?.team_playstyle)}</strong>
          <p>{value(insights?.team_identity_summary)}</p>
          <p className="muted-copy">
            Basis: {value(insights?.analysis_basis)} - weighted confidence {value(insights?.weighted_confidence)}%
          </p>
          <span className="risk-badge risk-orange">Stability {value(insights?.stack_stability_score)}</span>
        </div>
      </section>

      <div className="content-grid">
        <section className="panel">
          <div className="section-heading">
            <p className="eyebrow">Utility</p>
            <h3>Flash Impact</h3>
          </div>
          <div className="team-stat-grid team-stat-grid-small">
            <article>
              <span>Flash Success</span>
              <strong>{percent(insights?.utility_balance?.team_avg_flash_success)}</strong>
            </article>
            <article>
              <span>Enemies Flashed</span>
              <strong>{value(insights?.utility_balance?.team_avg_enemies_flashed)}</strong>
            </article>
            <article>
              <span>Best Success</span>
              <strong>{value(insights?.utility_balance?.best_flash_success_player)}</strong>
            </article>
            <article>
              <span>Most Flashed</span>
              <strong>{value(insights?.utility_balance?.most_enemies_flashed_player)}</strong>
            </article>
          </div>
          <p className="muted-copy">{profileText(insights?.flash_impact)}</p>
        </section>

        <section className="panel">
          <div className="section-heading">
            <p className="eyebrow">Aim</p>
            <h3>Aim And Rounds</h3>
          </div>
          <div className="team-stat-grid team-stat-grid-small">
            <article>
              <span>Team HS%</span>
              <strong>{percent(insights?.aim_impact?.team_avg_hs_percent)}</strong>
            </article>
            <article>
              <span>Best HS%</span>
              <strong>{value(insights?.aim_impact?.best_hs_player)}</strong>
            </article>
            <article>
              <span>Close Losses</span>
              <strong>{value(insights?.round_differential?.close_losses)}</strong>
            </article>
            <article>
              <span>Heavy Losses</span>
              <strong>{value(insights?.round_differential?.stomp_losses)}</strong>
            </article>
          </div>
          <p className="muted-copy">{profileText(insights?.aim_impact)}</p>
        </section>
      </div>

      <div className="content-grid">
        <section className="panel">
          <div className="section-heading">
            <p className="eyebrow">Roles</p>
            <h3>Role Balance</h3>
          </div>
          <div className="team-role-grid">
            {Object.entries(insights?.role_balance?.roles || {}).map(([role, count]) => (
              <article key={role}>
                <span>{role}</span>
                <strong>{count}</strong>
              </article>
            ))}
          </div>
          {listItems(insights?.role_balance?.composition_warnings || [])}
        </section>

        <section className="panel">
          <div className="section-heading">
            <p className="eyebrow">Entry</p>
            <h3>Entry Analysis</h3>
          </div>
          <div className="team-stat-grid team-stat-grid-small">
            <article>
              <span>Primary Entry</span>
              <strong>{value(insights?.entry_analysis?.primary_entry)}</strong>
            </article>
            <article>
              <span>Best Success</span>
              <strong>{value(insights?.entry_analysis?.best_entry_success_player)}</strong>
            </article>
            <article>
              <span>Highest Volume</span>
              <strong>{value(insights?.entry_analysis?.highest_entry_rate_player)}</strong>
            </article>
            <article>
              <span>Weakest Entry</span>
              <strong>{value(insights?.entry_analysis?.weakest_entry_player)}</strong>
            </article>
          </div>
          <p className="muted-copy">{value(insights?.entry_analysis?.entry_problem_summary)}</p>
          {listItems(insights?.entry_analysis?.entry_recommendations || [])}
        </section>
      </div>

      <section className="panel">
        <div className="section-heading">
          <p className="eyebrow">Consistency</p>
          <h3>Player Stability</h3>
        </div>
        <div className="team-stat-grid team-stat-grid-small">
          <article>
            <span>Most Stable</span>
            <strong>{value(insights?.player_consistency?.most_stable_player)}</strong>
          </article>
          <article>
            <span>Most Volatile</span>
            <strong>{value(insights?.player_consistency?.most_volatile_player)}</strong>
          </article>
          <article>
            <span>Stable Players</span>
            <strong>{playerList(insights?.player_consistency?.stable_players || [])}</strong>
          </article>
          <article>
            <span>Volatile Players</span>
            <strong>{playerList(insights?.player_consistency?.volatile_players || [])}</strong>
          </article>
        </div>
      </section>

      <section className="panel">
        <div className="section-heading">
          <p className="eyebrow">Contributions</p>
          <h3>Player Contributions</h3>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Player</th>
                <th>Role</th>
                <th>KD</th>
                <th>ADR</th>
                <th>HS%</th>
                <th>Entry Rate</th>
                <th>Entry Success</th>
                <th>Flash Success</th>
                <th>Enemies Flashed</th>
                <th>Utility</th>
                <th>Consistency</th>
              </tr>
            </thead>
            <tbody>
              {(summary?.player_contributions || []).map((player) => (
                <tr key={player.player_id || player.nickname}>
                  <td>{player.nickname}</td>
                  <td title={roleScoreTitle(player)}>{roleLabel(player)}</td>
                  <td>{value(player.avg_kd)}</td>
                  <td>{value(player.avg_adr)}</td>
                  <td title={profileText(player.aim_impact)}>{percent(player.avg_hs_percent)}</td>
                  <td>{percent(player.avg_entry_rate)}</td>
                  <td>{percent(player.avg_entry_success_rate)}</td>
                  <td title={profileText(player.flash_impact)}>{percent(player.avg_flash_success_rate)}</td>
                  <td>{value(player.avg_enemies_flashed)}</td>
                  <td>{value(player.avg_utility_damage)}</td>
                  <td>{value(player.consistency_label)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <TeamMapPool maps={summary?.team_map_breakdown || summary?.map_stats || []} />

      <TeamSynergy synergy={synergy} />

      <TeamVetoAssistant veto={veto} />

      <section className="panel">
        <div className="section-heading">
          <p className="eyebrow">Adjustments</p>
          <h3>Suggested Team Adjustments</h3>
        </div>
        <div className="team-adjustment-grid">
          {Object.entries(roleAssignments).map(([role, player]) => (
            <article key={role}>
              <span>{role.replaceAll("_", " ")}</span>
              <strong>{value(player)}</strong>
            </article>
          ))}
        </div>
        <div className="insight-copy-grid">
          <div className="insight-list insight-blue">{listItems(insights?.team_adjustments?.tactical_adjustments || [])}</div>
          <div className="insight-list insight-green">{listItems(insights?.team_adjustments?.map_pool_adjustments || [])}</div>
          <div className="insight-list insight-red">{listItems(insights?.team_adjustments?.queue_advice || [])}</div>
        </div>
      </section>

      <section className="panel">
        <div className="section-heading">
          <p className="eyebrow">Recent</p>
          <h3>Recent Stack Matches</h3>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Map</th>
                <th>Result</th>
                <th>Stack</th>
                <th>Score</th>
                <th>Round Diff</th>
                <th>Team K-D-A</th>
                <th>KD</th>
                <th>ADR</th>
              </tr>
            </thead>
            <tbody>
              {(summary?.recent_matches || []).map((match) => (
                <tr key={match.match_id}>
                  <td>{match.date ? new Date(match.date).toLocaleString() : "N/A"}</td>
                  <td>{match.map || "N/A"}</td>
                  <td>
                    <span className={`result-pill result-${match.result}`}>{match.result}</span>
                  </td>
                  <td>{value(match.detected_stack_size)}/5 {value(match.stack_quality)}</td>
                  <td>{scoreLabel(match.score)}</td>
                  <td>{value(match.round_diff)}</td>
                  <td>
                    {value(match.team_kills)}-{value(match.team_deaths)}-{value(match.team_assists)}
                  </td>
                  <td>{value(match.team_kd)}</td>
                  <td>{value(match.team_adr)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export default function TeamAnalytics() {
  const [teamData, setTeamData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function analyzeTeam(payload, forceRefresh = false) {
    setLoading(true);
    setError("");
    try {
      const data = await fetchTeamAnalytics(payload, forceRefresh);
      setTeamData(data);
    } catch (requestError) {
      setTeamData(null);
      setError(requestError.message || "Could not analyze this team.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <TeamForm onSubmit={analyzeTeam} loading={loading} />
      {error && <div className="alert">{error}</div>}
      {loading && (
        <section className="loading-state panel">
          <div className="loader" />
          <p>Finding full-stack matches and building team analytics...</p>
        </section>
      )}
      {teamData && !loading && (
        <TeamDashboard
          summary={teamData.summary}
          insights={teamData.insights}
          veto={teamData.veto}
          synergy={teamData.synergy}
        />
      )}
    </>
  );
}
