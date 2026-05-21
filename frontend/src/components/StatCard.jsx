import React from "react";

export default function StatCard({ label, value, accent = "default" }) {
  return (
    <article className={`stat-card stat-card-${accent}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}
