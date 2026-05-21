import React from "react";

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

function confidence(veto) {
  const scores = (veto?.map_confidence || [])
    .map((map) => Number(map.confidence))
    .filter((score) => !Number.isNaN(score));

  if (!scores.length) {
    return null;
  }

  return Number((scores.reduce((sum, score) => sum + score, 0) / scores.length).toFixed(2));
}

function VetoMapCard({ map, tone }) {
  return (
    <article className={`team-veto-map-card team-veto-${tone}`}>
      <div>
        <strong>{map.label || map.map || "N/A"}</strong>
        <span>
          {value(map.matches)} matches - {percent(map.winrate)} winrate
        </span>
      </div>
      <dl>
        <div>
          <dt>KD</dt>
          <dd>{value(map.avg_kd)}</dd>
        </div>
        <div>
          <dt>ADR</dt>
          <dd>{value(map.avg_adr)}</dd>
        </div>
        <div>
          <dt>Score</dt>
          <dd>{value(map.score)}</dd>
        </div>
      </dl>
      {(map.reasons || []).length > 0 && (
        <ul>
          {map.reasons.map((reason, index) => (
            <li key={`${reason}-${index}`}>{reason}</li>
          ))}
        </ul>
      )}
    </article>
  );
}

function VetoGroup({ title, maps = [], tone }) {
  return (
    <section className="team-veto-group">
      <h4>{title}</h4>
      {maps.length ? (
        <div className="team-veto-map-grid">
          {maps.map((map) => (
            <VetoMapCard key={`${title}-${map.map}`} map={map} tone={tone} />
          ))}
        </div>
      ) : (
        <p className="muted-copy">No reliable maps in this group yet.</p>
      )}
    </section>
  );
}

export default function TeamVetoAssistant({ veto }) {
  const confidenceScore = confidence(veto);

  return (
    <section className="panel team-veto-panel">
      <div className="team-veto-head">
        <div className="section-heading">
          <p className="eyebrow">Veto</p>
          <h3>Veto Assistant</h3>
        </div>
        <div className="team-veto-confidence">
          <span>Confidence</span>
          <strong>{confidenceScore == null ? "N/A" : `${confidenceScore}%`}</strong>
        </div>
      </div>
      <p className="team-veto-summary">{value(veto?.veto_summary)}</p>
      <div className="team-veto-layout">
        <VetoGroup title="Recommended Picks" maps={veto?.recommended_picks || []} tone="green" />
        <VetoGroup title="Recommended Bans" maps={veto?.recommended_bans || []} tone="red" />
        <VetoGroup title="Risky Maps" maps={veto?.risky_maps || []} tone="orange" />
        <VetoGroup title="Low Sample" maps={veto?.low_sample_maps || []} tone="orange" />
        <VetoGroup title="Neutral" maps={veto?.neutral_maps || []} tone="blue" />
        <VetoGroup title="Comfort Maps" maps={veto?.comfort_maps || []} tone="blue" />
      </div>
    </section>
  );
}
