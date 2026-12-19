const SCENARIO_NAMES = {
  db_pool_exhaustion: "Database pool exhaustion",
  auth_config_failure: "Authentication config failure",
  payment_latency: "Payment latency",
  normal: "Healthy traffic",
};

// Shorter names for tight spaces such as the sidebar and the queue.
const SHORT_NAMES = {
  db_pool_exhaustion: "DB pool exhaustion",
  auth_config_failure: "Auth config failure",
  payment_latency: "Payment latency",
  normal: "Healthy traffic",
};

/** Turn "Simulated incident: payment_latency (seed=42)" into { name, seed, simulated }. */
export function incidentLabel(title = "") {
  const seed = /\(seed=(\d+)\)/.exec(title)?.[1] ?? null;
  const stripped = title.replace(/^Simulated incident:\s*/i, "").replace(/\s*\(seed=\d+\)/, "").trim();
  const readable = SCENARIO_NAMES[stripped]
    || stripped.replace(/_/g, " ").replace(/^./, (letter) => letter.toUpperCase());
  return {
    name: readable || title,
    short: SHORT_NAMES[stripped] || readable || title,
    seed,
    simulated: /^Simulated incident/i.test(title),
  };
}

export function formatDate(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  });
}
