import React from "react";

const LIMIT_OPTIONS = [
  { value: 20, label: "20 matches", description: "Current form" },
  { value: 50, label: "50 matches", description: "Balanced analysis" },
  { value: 100, label: "100 matches", description: "Long-term analysis" },
];

export default function PlayerSearch({
  nickname,
  limit,
  loading,
  onNicknameChange,
  onLimitChange,
  onSubmit,
}) {
  return (
    <form className="player-search" onSubmit={onSubmit}>
      <input
        type="text"
        value={nickname}
        onChange={(event) => onNicknameChange(event.target.value)}
        placeholder="FACEIT nickname"
        aria-label="FACEIT nickname"
      />
      <select
        value={limit}
        onChange={(event) => onLimitChange(Number(event.target.value))}
        aria-label="Match limit"
      >
        {LIMIT_OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label} = {option.description}
          </option>
        ))}
      </select>
      <button type="submit" disabled={loading}>
        {loading ? "Analyzing" : "Analyze"}
      </button>
    </form>
  );
}
