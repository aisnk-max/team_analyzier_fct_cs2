import React from "react";

function formatValue(value, suffix = "") {
  return value == null || value === "" ? "N/A" : `${value}${suffix}`;
}

function riskTone(risk) {
  if (risk === "low") return "green";
  if (risk === "high") return "red";
  return "orange";
}

function PlanMapCards({ title, maps = [], tone }) {
  return (
    <div className={`plan-map-group plan-${tone}`}>
      <h4>{title}</h4>
      {maps.length ? (
        <div className="plan-map-grid">
          {maps.map((map) => (
            <article key={map.map} className="plan-map-card">
              <strong>{map.label || map.map}</strong>
              <span>{formatValue(map.winrate, "%")} winrate</span>
              <span>{formatValue(map.matches)} matches</span>
              <span>Avg KD {formatValue(map.avg_kd)}</span>
            </article>
          ))}
        </div>
      ) : (
        <p>No clear map signal yet.</p>
      )}
    </div>
  );
}

function Checklist({ title, items = [] }) {
  return (
    <div className="plan-checklist">
      <h4>{title}</h4>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item}>
              <span aria-hidden="true">✓</span>
              {item}
            </li>
          ))}
        </ul>
      ) : (
        <p>No priority actions yet.</p>
      )}
    </div>
  );
}

export default function ActionPlan({ actionPlan }) {
  if (!actionPlan) {
    return (
      <section className="panel action-plan-panel">
        <div className="section-heading">
          <p className="eyebrow">Action Plan</p>
          <h3>Pre-game Recommendations</h3>
        </div>
        <p className="muted-copy">Action plan is unavailable for this player.</p>
      </section>
    );
  }

  const risk = actionPlan.risk_level || "medium";

  return (
    <section className="panel action-plan-panel">
      <div className="section-heading">
        <p className="eyebrow">Action Plan</p>
        <h3>Pre-game Recommendations</h3>
      </div>

      <div className={`plan-hero plan-${riskTone(risk)}`}>
        <div>
          <span>Top Recommendation</span>
          <strong>{formatValue(actionPlan.summary)}</strong>
        </div>
        <span className={`risk-badge risk-${riskTone(risk)}`}>{risk} risk</span>
      </div>

      <div className="plan-map-row">
        <PlanMapCards title="🗺️ Recommended Maps" maps={actionPlan.recommended_maps} tone="green" />
        <PlanMapCards title="⛔ Avoid Maps" maps={actionPlan.avoid_maps} tone="red" />
      </div>

      <div className="plan-advice-grid">
        <article>
          <h4>🎯 Role</h4>
          <p>{formatValue(actionPlan.role_recommendation)}</p>
        </article>
        <article>
          <h4>⏱️ Session</h4>
          <p>{formatValue(actionPlan.session_advice)}</p>
        </article>
        <article>
          <h4>💥 Utility</h4>
          <p>{formatValue(actionPlan.utility_focus)}</p>
        </article>
        <article>
          <h4>📈 Consistency</h4>
          <p>{formatValue(actionPlan.consistency_advice)}</p>
        </article>
      </div>

      <div className="plan-bottom-grid">
        <Checklist title="Priority Actions" items={actionPlan.priority_actions} />
        <Checklist title="Quick Tips" items={actionPlan.quick_tips} />
      </div>
    </section>
  );
}
