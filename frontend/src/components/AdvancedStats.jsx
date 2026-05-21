import React from "react";

import StatCard from "./StatCard";

function format(value, suffix = "") {
  return value == null ? "N/A" : `${value}${suffix}`;
}

function humanRole(role) {
  return role || "N/A";
}

function confidence(value) {
  return value == null ? "" : ` (${Math.round(Number(value) * 100)}%)`;
}

export default function AdvancedStats({ data }) {
  const roleScores = data.role_scores || {};
  const roleTitle = Object.entries(roleScores)
    .map(([role, score]) => `${role}: ${score}`)
    .join("\n");

  return (
    <section className="panel advanced-panel">
      <div className="section-heading">
        <p className="eyebrow">Advanced</p>
        <h3>Performance Signals</h3>
      </div>

      <div className="mini-grid">
        <StatCard label="Entry Rate" value={format(data.avg_entry_rate, "%")} />
        <StatCard label="Entry Success" value={format(data.avg_entry_success_rate, "%")} accent="green" />
        <StatCard label="First Kills" value={format(data.avg_first_kills)} />
        <StatCard label="Flash Success" value={format(data.avg_flash_success_rate, "%")} />
        <StatCard label="Utility DPR" value={format(data.avg_utility_damage_per_round)} />
        <StatCard label="Enemies Flashed" value={format(data.avg_enemies_flashed)} />
        <StatCard label="Sniper Kills" value={format(data.avg_sniper_kills)} />
        <StatCard label="1v1 Win Rate" value={format(data.avg_1v1_win_rate, "%")} />
      </div>

      <div className="role-block">
        <div title={roleTitle || undefined}>
          <span className="label">Estimated Role</span>
          <strong>{humanRole(data.estimated_role)}{confidence(data.role_confidence)}</strong>
        </div>
        <details className="role-scores">
          <summary>Role scores</summary>
          {Object.entries(roleScores).map(([role, score]) => (
            <div key={role}>
              <span>{role}</span>
              <meter min="0" max="100" value={score} />
              <b>{score}</b>
            </div>
          ))}
        </details>
      </div>

      <div className="insights">
        <div>
          <h4>Strengths</h4>
          {data.strengths?.length ? (
            <ul>
              {data.strengths.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          ) : (
            <p>No clear strengths detected yet.</p>
          )}
        </div>
        <div>
          <h4>Weaknesses</h4>
          {data.weaknesses?.length ? (
            <ul>
              {data.weaknesses.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          ) : (
            <p>No clear weaknesses detected yet.</p>
          )}
        </div>
      </div>
    </section>
  );
}
