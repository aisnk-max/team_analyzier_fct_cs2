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

function bestValue(players, key) {
  const values = players.map((player) => Number(player[key])).filter((item) => !Number.isNaN(item));
  return values.length ? Math.max(...values) : null;
}

function bestClass(player, key, best) {
  if (best == null || player[key] == null) {
    return "";
  }

  return Number(player[key]) === best ? "team-player-best" : "";
}

function roleLabel(player) {
  const confidence = player.role_confidence == null ? "" : ` (${Math.round(Number(player.role_confidence) * 100)}%)`;
  return `${value(player.estimated_role)}${confidence}`;
}

function roleScoreTitle(player) {
  return Object.entries(player.role_scores || {})
    .map(([role, score]) => `${role}: ${score}`)
    .join("\n") || undefined;
}

function profileText(profile) {
  if (!profile) {
    return undefined;
  }

  return profile.note || profile.profile;
}

export default function TeamPlayerMapInsights({ players = [] }) {
  const bestKd = bestValue(players, "avg_kd");
  const bestAdr = bestValue(players, "avg_adr");
  const bestHs = bestValue(players, "avg_hs_percent");
  const bestEntry = bestValue(players, "avg_entry_success_rate");
  const bestUtility = bestValue(players, "avg_utility_damage");

  if (!players.length) {
    return <p className="muted-copy">No per-player map data yet.</p>;
  }

  return (
    <div className="team-player-map-table-wrap">
      <table className="team-player-map-table">
        <thead>
          <tr>
            <th>Player</th>
            <th>Role</th>
            <th>KD</th>
            <th>ADR</th>
            <th>HS%</th>
            <th>Entry</th>
            <th>Utility</th>
            <th>Flash</th>
            <th>Flashed</th>
          </tr>
        </thead>
        <tbody>
          {players.map((player) => (
            <tr key={player.player_id || player.nickname}>
              <td className="team-player-name">{value(player.nickname)}</td>
              <td title={roleScoreTitle(player)}>{roleLabel(player)}</td>
              <td className={bestClass(player, "avg_kd", bestKd)}>{value(player.avg_kd)}</td>
              <td className={bestClass(player, "avg_adr", bestAdr)}>{value(player.avg_adr)}</td>
              <td className={bestClass(player, "avg_hs_percent", bestHs)} title={profileText(player.aim_impact)}>
                {percent(player.avg_hs_percent)}
              </td>
              <td className={bestClass(player, "avg_entry_success_rate", bestEntry)}>
                {percent(player.avg_entry_success_rate)}
              </td>
              <td className={bestClass(player, "avg_utility_damage", bestUtility)}>
                {value(player.avg_utility_damage)}
              </td>
              <td title={profileText(player.flash_impact)}>{percent(player.avg_flash_success_rate)}</td>
              <td>{value(player.avg_enemies_flashed)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
