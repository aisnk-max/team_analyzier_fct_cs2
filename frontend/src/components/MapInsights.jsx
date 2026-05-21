import React from "react";

function formatValue(value, suffix = "") {
  return value == null ? "N/A" : `${value}${suffix}`;
}

function adrStatus(value) {
  if (value == null) return "unknown";
  if (value >= 85) return "high";
  if (value >= 75) return "solid";
  if (value >= 65) return "low";
  return "problem";
}

function badgeTone(badge) {
  if (badge === "Strong map") return "green";
  if (badge === "Weak map") return "red";
  if (badge === "Low sample") return "neutral";
  return "stable";
}

function TextList({ title, items = [], tone }) {
  return (
    <details className={`map-card-list map-card-list-${tone}`} open>
      <summary>{title}</summary>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      ) : (
        <p>No signal yet.</p>
      )}
    </details>
  );
}

export default function MapInsights({ mapInsights }) {
  const maps = mapInsights?.maps || [];

  return (
    <section className="panel map-breakdown-panel">
      <div className="section-heading">
        <p className="eyebrow">Maps</p>
        <h3>Map Breakdown</h3>
      </div>

      {maps.length === 0 ? (
        <p className="muted-copy">No valid map insights available yet.</p>
      ) : (
        <div className="map-breakdown-grid">
          {maps.map((map) => (
            <article key={map.map} className="map-breakdown-card">
              <div className="map-breakdown-head">
                <div>
                  <h4>{map.label || map.map}</h4>
                  <span>{formatValue(map.matches)} matches</span>
                </div>
                <div className="map-badges">
                  {(map.badges || []).map((badge) => (
                    <span key={badge} className={`map-badge map-badge-${badgeTone(badge)}`}>
                      {badge}
                    </span>
                  ))}
                </div>
              </div>

              <div className="map-metrics">
                <div>
                  <span>Winrate</span>
                  <strong>{formatValue(map.winrate, "%")}</strong>
                </div>
                <div>
                  <span>Avg KD</span>
                  <strong>{formatValue(map.avg_kd)}</strong>
                </div>
                <div>
                  <span
                    title="ADR = average damage per round. It shows how much damage you create, even when you don’t get kills."
                  >
                    Avg ADR
                  </span>
                  <strong className={`adr-text adr-${adrStatus(map.avg_adr)}`}>{formatValue(map.avg_adr)}</strong>
                </div>
                <div>
                  <span>HS%</span>
                  <strong>{formatValue(map.avg_hs_percent, "%")}</strong>
                </div>
                <div>
                  <span>Confidence</span>
                  <strong>{formatValue(map.confidence_score)}</strong>
                </div>
              </div>

              <div className="map-card-copy">
                <TextList title="Strengths" items={map.strengths} tone="green" />
                <TextList title="Weaknesses" items={map.weaknesses} tone="red" />
                <TextList title="Recommendations" items={map.recommendations} tone="blue" />
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
