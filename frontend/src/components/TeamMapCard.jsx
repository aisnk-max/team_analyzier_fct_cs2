import React from "react";

import TeamPlayerMapInsights from "./TeamPlayerMapInsights";

function value(input) {
  return input == null || input === "" ? "N/A" : input;
}

function percent(input) {
  if (input == null || input === "") {
    return "N/A";
  }

  const number = Number(input);
  if (Number.isNaN(number)) {
    return `${input}%`;
  }

  const normalized = number >= 0 && number <= 1 ? number * 100 : number;
  return `${Number(normalized.toFixed(2))}%`;
}

function titleCase(input) {
  if (!input) {
    return "N/A";
  }

  return String(input)
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function badgeTone(status) {
  const normalized = String(status || "").toLowerCase();
  if (normalized.includes("strong")) return "green";
  if (normalized.includes("weak")) return "red";
  if (normalized.includes("low")) return "neutral";
  return "stable";
}

function sampleLabel(sampleQuality) {
  if (sampleQuality === "reliable_sample") return "Reliable";
  if (sampleQuality === "medium_sample") return "Medium sample";
  if (sampleQuality === "low_sample") return "Low sample";
  return value(sampleQuality);
}

function list(items = [], fallback) {
  const normalized = items.length ? items : [fallback];
  return (
    <ul>
      {normalized.map((item, index) => (
        <li key={`${item}-${index}`}>{item}</li>
      ))}
    </ul>
  );
}

export default function TeamMapCard({ map }) {
  const status = map.status || "Stable";
  const statusTone = badgeTone(status);
  const metrics = [
    ["Avg KD", value(map.avg_kd)],
    ["Avg ADR", value(map.avg_adr)],
    ["HS%", percent(map.avg_hs_percent)],
    ["Entry Success", percent(map.avg_entry_success ?? map.avg_team_entry_success)],
    ["Flash Success", percent(map.avg_flash_success ?? map.avg_team_flash_success)],
    ["Round Diff", value(map.avg_round_diff)],
    ["Utility Damage", value(map.avg_utility_damage ?? map.avg_team_utility_damage)],
    ["Enemies Flashed", value(map.avg_enemies_flashed ?? map.avg_team_enemies_flashed)],
  ];
  const roleSummary = map.role_summary || {};

  return (
    <article className="team-map-card-wide">
      <aside className="team-map-identity">
        <div>
          <p className="eyebrow">Map</p>
          <h4>{map.label || map.map || "Unknown Map"}</h4>
        </div>
        <div className="map-badges team-map-badges">
          <span className={`map-badge map-badge-${statusTone}`}>{status}</span>
          <span className="map-badge map-badge-neutral">{sampleLabel(map.sample_quality)}</span>
        </div>
        <div className="team-map-record-grid">
          <div>
            <span>Matches</span>
            <strong>{value(map.matches)}</strong>
          </div>
          <div>
            <span>W-L</span>
            <strong>
              {value(map.wins)}-{value(map.losses)}
            </strong>
          </div>
          <div>
            <span>Winrate</span>
            <strong>{percent(map.winrate)}</strong>
          </div>
          <div>
            <span>Weighted WR</span>
            <strong>{percent(map.weighted_winrate)}</strong>
          </div>
          <div>
            <span>Confidence</span>
            <strong>{map.confidence_score == null ? "N/A" : `${map.confidence_score}%`}</strong>
          </div>
        </div>
        <div className="team-map-style">
          <span>Playstyle hint</span>
          <strong>{titleCase(map.playstyle_hint)}</strong>
        </div>
        <div className="team-map-style">
          <span>Role shape</span>
          <strong>
            Entry {value(roleSummary.primary_entry)} / Support {value(roleSummary.primary_support)}
          </strong>
        </div>
      </aside>

      <section className="team-map-performance">
        <div className="team-map-metrics">
          {metrics.map(([label, metricValue]) => (
            <div key={label}>
              <span>{label}</span>
              <strong>{metricValue}</strong>
            </div>
          ))}
        </div>

        <div className="team-map-copy-grid">
          <div className="team-map-copy team-map-copy-green">
            <h5>Strengths</h5>
            {list(map.strengths, "No major strength detected yet.")}
          </div>
          <div className="team-map-copy team-map-copy-red">
            <h5>Weaknesses</h5>
            {list(map.weaknesses, "No major weakness detected yet.")}
          </div>
          <div className="team-map-copy team-map-copy-blue">
            <h5>Recommendations</h5>
            {list(map.recommendations, "Collect more full-stack games before making map-pool decisions.")}
          </div>
        </div>
      </section>

      <aside className="team-map-player-panel">
        <div className="team-map-player-heading">
          <span>Per-player map insights</span>
          <strong>{value(map.player_insights?.length)} players</strong>
        </div>
        <TeamPlayerMapInsights players={map.player_insights || []} />
      </aside>
    </article>
  );
}
