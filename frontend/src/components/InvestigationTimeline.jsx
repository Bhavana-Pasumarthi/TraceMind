import { buildTimeline, formatDuration } from "../utils/insights";

const stageNames = {
  scope_window: "Scope time window",
  collect_operational_facts: "Collect telemetry facts",
  retrieve_runbook_context: "Retrieve runbook context",
  rank_root_cause_hypotheses: "Rank hypotheses",
};

function clock(ms) {
  return new Date(ms).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", second: "2-digit" });
}

export default function InvestigationTimeline({ incident, investigation }) {
  const timeline = buildTimeline(incident, investigation);
  return (
    <section className="timeline-section" aria-label="Investigation timeline">
      <div className="finding-header">
        <div><h3>Investigation timeline</h3><p>When each stored signal occurred relative to the incident start</p></div>
        <span className="subtle-count">run took {formatDuration(timeline.runDurationMs)}</span>
      </div>
      {timeline.stages.length > 0 && (
        <ol className="stage-list">
          {timeline.stages.map((stage, index) => (
            <li key={stage}><i>{index + 1}</i>{stageNames[stage] || stage}</li>
          ))}
        </ol>
      )}
      {timeline.events.length === 0 ? (
        <p className="muted-copy">No timestamped telemetry was stored for this investigation.</p>
      ) : (
        <div className="lanes">
          {timeline.lanes.map((lane) => (
            <div className="lane" key={lane}>
              <span className="lane-name">{lane}</span>
              <div className="lane-track">
                {timeline.incidentMarker !== null && (
                  <span className="incident-marker" style={{ left: `${timeline.incidentMarker}%` }} title="Incident started" />
                )}
                {timeline.events.filter((event) => event.lane === lane).map((event) => (
                  <span
                    key={event.id}
                    className={`lane-dot ${event.failing ? "dot-fail" : ""}`}
                    style={{ left: `${event.position}%` }}
                    title={`${clock(event.time)} · ${event.label}`}
                  />
                ))}
              </div>
            </div>
          ))}
          <div className="lane-axis"><span>{clock(timeline.start)}</span><span>{clock(timeline.end)}</span></div>
        </div>
      )}
    </section>
  );
}
