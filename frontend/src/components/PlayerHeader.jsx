import React from "react";

function fallback(value) {
  return value == null || value === "" ? "N/A" : value;
}

export default function PlayerHeader({ player }) {
  return (
    <section className="player-header">
      <div>
        <p className="eyebrow">Player</p>
        <h2>{fallback(player.nickname)}</h2>
      </div>
      <dl>
        <div>
          <dt>FACEIT ELO</dt>
          <dd>{fallback(player.faceit_elo)}</dd>
        </div>
        <div>
          <dt>Skill Level</dt>
          <dd>{fallback(player.skill_level)}</dd>
        </div>
        <div>
          <dt>Region</dt>
          <dd>{fallback(player.region)}</dd>
        </div>
      </dl>
    </section>
  );
}
