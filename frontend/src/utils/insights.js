// Pure helpers that turn a stored investigation into chart and timeline data.

const LANES = ["logs", "metrics", "traces", "deployments"];

export function evidenceTime(item) {
  const payload = item.payload_json || {};
  const value = payload.timestamp || payload.start_time;
  const time = value ? Date.parse(value) : NaN;
  return Number.isNaN(time) ? null : time;
}

export function buildTimeline(incident, investigation) {
  const events = [];
  (investigation?.evidence || []).forEach((item) => {
    const time = evidenceTime(item);
    if (item.category !== "fact" || time === null) return;
    const payload = item.payload_json || {};
    const failing = payload.level === "ERROR" || payload.status === "error" || payload.error_type;
    events.push({
      id: item.id, lane: item.source_type, time, label: item.label, failing: Boolean(failing),
    });
  });
  const incidentStart = incident?.started_at ? Date.parse(incident.started_at) : null;
  const times = events.map((event) => event.time);
  if (incidentStart !== null && !Number.isNaN(incidentStart)) times.push(incidentStart);
  const start = times.length ? Math.min(...times) : null;
  const end = times.length ? Math.max(...times) : null;
  const span = start === null ? 0 : Math.max(end - start, 1);
  const positioned = events
    .map((event) => ({ ...event, position: span ? ((event.time - start) / span) * 100 : 0 }))
    .sort((a, b) => a.time - b.time);
  const lanes = LANES.filter((lane) => positioned.some((event) => event.lane === lane));
  const marker = incidentStart !== null && start !== null && !Number.isNaN(incidentStart)
    ? ((incidentStart - start) / span) * 100 : null;
  const started = investigation?.started_at ? Date.parse(investigation.started_at) : null;
  const finished = investigation?.finished_at ? Date.parse(investigation.finished_at) : null;
  return {
    events: positioned,
    lanes,
    start,
    end,
    incidentMarker: marker,
    stages: investigation?.plan?.stages || [],
    runDurationMs: started !== null && finished !== null ? Math.max(0, finished - started) : null,
  };
}

export function evidenceBySource(evidence = []) {
  const counts = new Map();
  evidence.forEach((item) => {
    const key = item.category === "fact" ? item.source_type : "runbook / history";
    counts.set(key, (counts.get(key) || 0) + 1);
  });
  return [...counts.entries()]
    .map(([label, value]) => ({ label, value }))
    .sort((a, b) => b.value - a.value || a.label.localeCompare(b.label));
}

export function slowestSpans(evidence = [], limit = 6) {
  const byOperation = new Map();
  evidence.forEach((item) => {
    const payload = item.payload_json || {};
    if (item.source_type !== "traces" || typeof payload.duration_ms !== "number") return;
    const current = byOperation.get(payload.operation);
    if (!current || payload.duration_ms > current.value) {
      byOperation.set(payload.operation, { label: payload.operation, value: payload.duration_ms });
    }
  });
  return [...byOperation.values()].sort((a, b) => b.value - a.value).slice(0, limit);
}

export function hypothesisScores(hypotheses = []) {
  return hypotheses.map((item) => ({
    label: `#${item.rank} ${item.hypothesis_text}`,
    value: Math.round(item.confidence * 100),
  }));
}

export function citationMap(hypotheses = []) {
  const map = new Map();
  const add = (id, rank, kind) => {
    const entry = map.get(id) || { supports: [], contradicts: [] };
    entry[kind].push(rank);
    map.set(id, entry);
  };
  hypotheses.forEach((item) => {
    (item.supporting_evidence_ids || []).forEach((id) => add(id, item.rank, "supports"));
    (item.contradicting_evidence_ids || []).forEach((id) => add(id, item.rank, "contradicts"));
  });
  return map;
}

export function formatDuration(ms) {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(ms < 10_000 ? 2 : 1)} s`;
}
