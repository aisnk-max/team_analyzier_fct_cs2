import React from "react";

import TeamMapCard from "./TeamMapCard";

export default function TeamMapPool({ maps = [] }) {
  return (
    <section className="panel team-map-pool-panel">
      <div className="section-heading">
        <p className="eyebrow">Maps</p>
        <h3>Map Pool</h3>
      </div>
      {maps.length ? (
        <div className="team-map-wide-list">
          {maps.map((map) => (
            <TeamMapCard key={map.map} map={map} />
          ))}
        </div>
      ) : (
        <p className="muted-copy">No valid full-stack map stats found yet.</p>
      )}
    </section>
  );
}
