import React from "react";

function valueOrFallback(value, suffix = "") {
  return value == null || value === "" ? "N/A" : `${value}${suffix}`;
}

function adrStatus(value) {
  if (value == null) return "unknown";
  if (value >= 85) return "High impact";
  if (value >= 75) return "Solid";
  if (value >= 65) return "Low";
  return "Problem";
}

function adrTone(value) {
  if (value == null) return "unknown";
  if (value >= 85) return "high";
  if (value >= 75) return "solid";
  if (value >= 65) return "low";
  return "problem";
}

function formLabel(form) {
  if (!form) return "N/A";
  if (form.winrate == null) return `${form.wins ?? 0}-${form.losses ?? 0}`;
  return `${form.winrate}% (${form.wins ?? 0}-${form.losses ?? 0})`;
}

function trendLabel(trend) {
  if (!trend || trend.direction === "unknown") return "N/A";
  const delta = trend.delta == null ? "" : ` (${trend.delta > 0 ? "+" : ""}${trend.delta})`;
  return `${trend.direction}${delta}`;
}

function InsightList({ title, items = [], tone }) {
  return (
    <details className={`insight-list insight-${tone}`} open>
      <summary>{title}</summary>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      ) : (
        <p>No clear signals yet.</p>
      )}
    </details>
  );
}

function MapInsightCards({ title, maps = [], tone }) {
  return (
    <div className={`map-insight-group insight-${tone}`}>
      <h4>{title}</h4>
      {maps.length ? (
        <div className="map-insight-grid">
          {maps.map((map) => (
            <article key={map.map} className="map-insight-card">
              <strong>{map.label || map.map || "N/A"}</strong>
              <span>{valueOrFallback(map.winrate, "%")} winrate</span>
              <span>{valueOrFallback(map.matches)} matches</span>
              <span>Avg KD {valueOrFallback(map.avg_kd)}</span>
              <span>Avg ADR {valueOrFallback(map.avg_adr)}</span>
            </article>
          ))}
        </div>
      ) : (
        <p>No map signal yet.</p>
      )}
    </div>
  );
}

export default function InsightsPanel({ insights, advancedSummary }) {
  const context = insights?.context || {};

  if (!insights) {
    return (
      <section className="panel insights-panel">
        <div className="section-heading">
          <p className="eyebrow">Insights</p>
          <h3>Gameplay Recommendations</h3>
        </div>
        <p className="muted-copy">Insights are unavailable for this player.</p>
      </section>
    );
  }

  return (
    <section className="panel insights-panel">
      <div className="section-heading">
        <p className="eyebrow">Insights</p>
        <h3>Gameplay Recommendations</h3>
      </div>

      <div className="insight-summary-grid">
        <article>
          <span>Detected Playstyle</span>
          <strong>{valueOrFallback(insights.detected_playstyle)}</strong>
        </article>
        <article>
          <span>Consistency</span>
          <strong>{valueOrFallback(insights.consistency_score)}</strong>
        </article>
        <article>
          <span>Confidence</span>
          <strong>{valueOrFallback(insights.confidence_score)}</strong>
        </article>
        <article>
          <span>Recent Form</span>
          <strong>{formLabel(context.recent_form)}</strong>
        </article>
        <article>
          <span>ADR Trend</span>
          <strong>{trendLabel(context.adr_trend)}</strong>
        </article>
        <article
          className={`adr-signal adr-${adrTone(advancedSummary?.avg_adr)}`}
          title="ADR = average damage per round. It shows how much damage you create, even when you don’t get kills."
        >
          <span>Avg ADR</span>
          <strong>{valueOrFallback(advancedSummary?.avg_adr)}</strong>
          <small>{adrStatus(advancedSummary?.avg_adr)}</small>
        </article>
      </div>

      <div className="insight-map-row">
        <MapInsightCards title="Best Maps" maps={insights.best_maps} tone="green" />
        <MapInsightCards title="Avoid Maps" maps={insights.avoid_maps} tone="red" />
      </div>

      <div className="insight-copy-grid">
        <InsightList title="Strengths" items={insights.strengths} tone="green" />
        <InsightList title="Weaknesses" items={insights.weaknesses} tone="red" />
        <InsightList title="Recommendations" items={insights.recommendations} tone="blue" />
      </div>
    </section>
  );
}
