import { useCallback, useEffect, useMemo, useState } from "react";
import {
  approveRemediation,
  checkHealth,
  getIncident,
  getInvestigation,
  getSummary,
  listIncidents,
  listRunbooks,
  listValidations,
  runInvestigation,
  runSimulation,
  saveAccessToken,
  seedKnowledge,
  updateIncidentStatus,
  validateRemediation,
} from "./services/api";
import "./styles/app.css";
import BarChart from "./components/Charts";
import ConfidenceRing from "./components/ConfidenceRing";
import ThemeToggle from "./components/ThemeToggle";
import { useTheme } from "./hooks/useTheme";
import { formatDate, incidentLabel } from "./utils/format";
import EvidenceExplorer from "./components/EvidenceExplorer";
import IncidentFilters from "./components/IncidentFilters";
import InvestigationTimeline from "./components/InvestigationTimeline";
import SimilarIncidents from "./components/SimilarIncidents";
import { evidenceBySource, hypothesisScores, slowestSpans } from "./utils/insights";

const SCENARIOS = [
  ["db_pool_exhaustion", "Database pool exhaustion"],
  ["auth_config_failure", "Authentication config failure"],
  ["payment_latency", "Payment latency"],
  ["normal", "Healthy traffic"],
];

function Badge({ children, tone = "neutral" }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

function Icon({ name }) {
  const paths = {
    pulse: <><path d="M3 12h4l3-8 4 16 3-8h4" /></>,
    grid: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    search: <><circle cx="10.8" cy="10.8" r="6.3" /><path d="m16 16 4.5 4.5" /></>,
    book: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 1 4 17.5z" /><path d="M4 17.5A2.5 2.5 0 0 1 6.5 15H20M8 7h8M8 10h7" /></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6" /></>,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    check: <><path d="m5 12 4 4L19 6" /></>,
    shield: <><path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11" /><path d="m9 12 2 2 4-4" /></>,
    "chevron-left": <path d="m15 18-6-6 6-6" />,
    "chevron-right": <path d="m9 18 6-6-6-6" />,
  };
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.grid}</svg>;
}

export default function App() {
  const [theme, toggleTheme] = useTheme();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => globalThis.localStorage?.getItem("tracemind_sidebar_collapsed") === "true"
  );

  useEffect(() => {
    globalThis.localStorage?.setItem(
      "tracemind_sidebar_collapsed",
      String(sidebarCollapsed)
    );
  }, [sidebarCollapsed]);
  const [health, setHealth] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [summary, setSummary] = useState(null);
  const [runbooks, setRunbooks] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [incident, setIncident] = useState(null);
  const [investigation, setInvestigation] = useState(null);
  const [scenario, setScenario] = useState(SCENARIOS[0][0]);
  const [approver, setApprover] = useState("");
  const [tokenDraft, setTokenDraft] = useState(() => globalThis.localStorage?.getItem("tracemind_access_token") || "");
  const [validationRefresh, setValidationRefresh] = useState(0);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [filters, setFilters] = useState({ q: "", status: "", severity: "", service: "" });
  const updateFilters = useCallback((patch) => setFilters((previous) => ({ ...previous, ...patch })), []);

  const refresh = useCallback(async (selectId = selectedId) => {
    setError("");
    const healthData = await checkHealth();
    setHealth(healthData);
    const accessToken = globalThis.localStorage?.getItem("tracemind_access_token");
    if (healthData.auth_required && !accessToken) {
      setIncidents([]);
      setSummary(null);
      setRunbooks([]);
      setIncident(null);
      setInvestigation(null);
      return;
    }
    const [incidentData, summaryData, runbookData] = await Promise.all([
      listIncidents(filters), getSummary(), listRunbooks(),
    ]);
    setIncidents(incidentData);
    setSummary(summaryData);
    setRunbooks(runbookData);
    const nextId = selectId ?? incidentData[0]?.id ?? null;
    setSelectedId(nextId);
    if (nextId) {
      const selected = await getIncident(nextId);
      setIncident(selected);
      const last = selected.investigations?.[0];
      setInvestigation(last ? await getInvestigation(last.id) : null);
    } else {
      setIncident(null);
      setInvestigation(null);
    }
  }, [selectedId, filters]);

  useEffect(() => {
    refresh().catch((cause) => setError(cause.message));
  }, [refresh]);

  const runBusy = Boolean(busy);
  const apiLocked = Boolean(health?.auth_required && !globalThis.localStorage?.getItem("tracemind_access_token"));
  const findings = investigation?.hypotheses || [];
  const stats = useMemo(() => [
    { label: "Open incidents", value: incidents.filter((item) => ["open", "investigating"].includes(item.status)).length, note: "Across all monitored services", icon: "pulse", tone: "blue" },
    { label: "Investigations", value: summary?.counts?.investigations ?? "—", note: "Evidence-led analysis runs", icon: "search", tone: "violet" },
    { label: "Evidence records", value: summary?.counts?.evidence ?? "—", note: "Facts and retrieved references", icon: "grid", tone: "green" },
    { label: "Runbooks indexed", value: runbooks.length, note: "Available to retrieval", icon: "book", tone: "amber" },
  ], [incidents, summary, runbooks]);

  async function doAction(key, action, success) {
    setBusy(key);
    setError("");
    setNotice("");
    try {
      const result = await action();
      if (success) await success(result);
      setNotice("Done. TraceMind has saved the result.");
      return result;
    } catch (cause) {
      setError(cause.message);
      return null;
    } finally {
      setBusy("");
    }
  }

  async function chooseIncident(id) {
    setBusy("incident");
    setError("");
    try {
      const selected = await getIncident(id);
      setSelectedId(id);
      setIncident(selected);
      const last = selected.investigations?.[0];
      setInvestigation(last ? await getInvestigation(last.id) : null);
    } catch (cause) {
      setError(cause.message);
    } finally {
      setBusy("");
    }
  }

  async function createSimulation() {
    const result = await doAction("simulation", () => runSimulation(scenario), async (data) => {
      await refresh(data.incident_id ?? selectedId);
    });
    if (result && !result.incident_id) setNotice("Healthy traffic was recorded without creating an incident.");
  }

  async function investigateSelected() {
    if (!incident) return;
    await doAction("investigation", () => runInvestigation(incident.id), async (result) => {
      setInvestigation(result);
      await refresh(incident.id);
    });
  }

  async function seedGuides() {
    await doAction("knowledge", seedKnowledge, async () => refresh(incident?.id ?? null));
  }

  async function saveToken() {
    saveAccessToken(tokenDraft.trim());
    setNotice("Access token saved in this browser.");
    await refresh();
  }

  async function approve(item) {
    if (!approver.trim()) {
      setError("Enter your name to record who approved this change.");
      return;
    }
    await doAction(`approve-${item.id}`, () => approveRemediation(item.id, approver.trim()), async () => {
      if (incident) await refresh(incident.id);
    });
  }

  async function validate(item) {
    await doAction(`validate-${item.id}`, () => validateRemediation(item.id), async () => {
      setValidationRefresh((value) => value + 1);
      if (investigation) setInvestigation(await getInvestigation(investigation.id));
      if (incident) await refresh(incident.id);
    });
  }

  async function resolveIncident() {
    if (!incident) return;
    await doAction("resolve", () => updateIncidentStatus(incident.id, "resolved"), async () => refresh(incident.id));
  }

  const isActive = (item) => ["open", "investigating"].includes(item.status);
  const sideCounts = {
    critical: incidents.filter((item) => item.severity === "critical" && isActive(item)).length,
    active: incidents.filter(isActive).length,
    resolved: incidents.filter((item) => ["resolved", "closed"].includes(item.status)).length,
  };

  const serviceColor = { "payment-service": "violet", "user-service": "blue", "inventory-service": "green", "order-service": "amber" };

  return (
    <div className="app-shell">
      {runBusy && <div className="busy-bar" role="progressbar" aria-label="Working" />}
      <aside className={`sidebar ${sidebarCollapsed ? "is-collapsed" : ""}`}>
  <div className="brand">
    <div className="brand-mark">
      <Icon name="pulse" />
    </div>

    <span className="brand-name">
      Trace<span className="brand-light">Mind</span>
    </span>

    <span className="brand-tag">OPS</span>

    <button
      className="sidebar-toggle"
      type="button"
      onClick={() => setSidebarCollapsed((value) => !value)}
      aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
      aria-expanded={!sidebarCollapsed}
      title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
    >
      <Icon name={sidebarCollapsed ? "chevron-right" : "chevron-left"} />
    </button>
  </div>
        <div className="side-summary" aria-label="Incident summary">
          <div className="side-stat tone-danger"><strong>{sideCounts.critical}</strong><span>Critical</span></div>
          <div className="side-stat tone-accent"><strong>{sideCounts.active}</strong><span>Active</span></div>
          <div className="side-stat tone-ok"><strong>{sideCounts.resolved}</strong><span>Resolved</span></div>
        </div>
        <div className="workspace-label">Workspace</div>
        <button className="nav-item active"><Icon name="grid" /><span>Overview</span><span className="nav-count">{incidents.length}</span></button>
        <div className="side-section"><span>Incidents</span><button onClick={() => refresh()}>View all <Icon name="arrow" /></button></div>
        <div className="side-list">
          {incidents.slice(0, 8).map((item) => {
            const label = incidentLabel(item.title);
            return (
              <button key={item.id} className={`side-incident ${selectedId === item.id ? "selected" : ""}`} onClick={() => chooseIncident(item.id)} title={item.title}>
                <span className={`severity-dot severity-${item.severity}`} />
                <span className="side-incident-copy"><strong>{label.short}</strong><small>{item.service} · {formatDate(item.started_at)}</small></span>
              </button>
            );
          })}
          {!incidents.length && <p className="empty-side">No incidents yet</p>}
        </div>
        <div className="sidebar-bottom"><div className="engine-state"><span className={`status-light ${health?.status === "ok" ? "online" : ""}`} /><span>{health?.status === "ok" ? "All systems operational" : "Connecting to backend"}</span></div><div className="workspace-foot">DEVELOPMENT WORKSPACE <span>LOCAL</span></div></div>
      </aside>

      <main className="main-area">
        <header className="topbar"><div className="breadcrumb">TraceMind <span>/</span> <b>Overview</b></div><div className="top-actions">{health?.auth_required && <div className="token-entry"><input type="password" aria-label="API access token" placeholder="API access token" value={tokenDraft} onChange={(event) => setTokenDraft(event.target.value)} /><button onClick={() => saveToken().catch((cause) => setError(cause.message))}>Save</button></div>}<ThemeToggle theme={theme} onToggle={toggleTheme} /><div className="connection-pill"><span className={`status-light ${health?.status === "ok" ? "online" : ""}`} />{health?.database || "checking"}</div><button className="button button-quiet" onClick={seedGuides} disabled={runBusy || apiLocked}><Icon name="book" />{runbooks.length ? `${runbooks.length} runbooks` : "Index starter runbooks"}</button><div className="avatar">TM</div></div></header>

        <div className="page-content">
          <section className="hero"><div><div className="eyebrow">Reliability command center</div><h1>Incident overview</h1><p>Correlate service signals, build evidence, and validate safe remediation.</p></div><div className="simulate-control"><label htmlFor="scenario-select">Simulate a scenario</label><select id="scenario-select" value={scenario} onChange={(event) => setScenario(event.target.value)}>{SCENARIOS.map(([id, title]) => <option key={id} value={id}>{title}</option>)}</select><button className="button button-primary" onClick={createSimulation} disabled={runBusy || apiLocked}><span>{busy === "simulation" ? "Running…" : "Run simulation"}</span><Icon name="arrow" /></button></div></section>

          {error && <div className="alert alert-error" role="alert"><strong>Action failed</strong><span>{error}</span><button onClick={() => setError("")}>Dismiss</button></div>}
          {notice && <div className="alert alert-success" role="status"><Icon name="check" /><span>{notice}</span><button onClick={() => setNotice("")}>Dismiss</button></div>}

          <section className="stats-grid" aria-label="Workspace summary">
            {stats.map((item) => <div className={`stat-card tone-${item.tone}`} key={item.label}><div className="stat-top"><span>{item.label}</span><div className="stat-icon"><Icon name={item.icon} /></div></div><div className="stat-value">{item.value}</div><div className="stat-note">{item.note}</div></div>)}
          </section>

          <section className="work-grid">
            <div className="panel incident-panel">
              <div className="panel-heading"><div><div className="eyebrow">Live signals</div><h2>Incident queue</h2></div><span className="subtle-count">{incidents.length} total</span></div>
              <IncidentFilters filters={filters} onChange={updateFilters} total={incidents.length} />
              <div className="incident-table-head"><span>INCIDENT</span><span>SEVERITY</span></div>
              <div className="incident-rows">
                {incidents.map((item) => {
                  const label = incidentLabel(item.title);
                  return <button key={item.id} title={item.title} className={`incident-row sev-${item.severity} ${selectedId === item.id ? "row-selected" : ""}`} onClick={() => chooseIncident(item.id)}>
                    <span className="incident-title-cell"><span className={`severity-dot severity-${item.severity}`} /><span><span className="row-name"><strong>{label.short}</strong>{label.seed && <span className="seed-chip">#{label.seed}</span>}</span><small><span className={`service-marker ${serviceColor[item.service] || "blue"}`} />{item.service}<i>·</i>{formatDate(item.started_at)}</small></span></span>
                    <span className="severity-cell"><Badge tone={item.severity}>{item.severity}</Badge></span>
                  </button>;
                })}
                {!incidents.length && <div className="empty-state"><div className="empty-icon"><Icon name="pulse" /></div><strong>No incidents in this workspace</strong><p>Run a simulator scenario to create the first incident and start an investigation.</p></div>}
              </div>
              <div className="panel-footer"><span>Showing latest {Math.min(incidents.length, 100)} incidents</span><button onClick={() => refresh()}>Refresh <Icon name="arrow" /></button></div>
            </div>

            <div className="panel detail-panel">
              {!incident ? <div className="empty-detail"><div className="empty-icon"><Icon name="search" /></div><h2>Select an incident</h2><p>Choose one from the queue, or run a simulation to begin.</p></div> : <>
                <div className="panel-heading detail-heading"><div><div className="eyebrow">INCIDENT #{incident.id} · {incident.service.toUpperCase()}</div><h2 title={incident.title}>{incidentLabel(incident.title).name}{incidentLabel(incident.title).seed && <span className="seed-chip">seed {incidentLabel(incident.title).seed}</span>}</h2><p>{incident.description || "Operational event captured by TraceMind."}</p></div><Badge tone={incident.status}>{incident.status}</Badge></div>
                <div className="detail-meta"><span><small>SEVERITY</small><Badge tone={incident.severity}>{incident.severity}</Badge></span><span><small>STARTED</small><strong>{formatDate(incident.started_at)}</strong></span><span><small>ENVIRONMENT</small><strong>{incident.environment}</strong></span></div>
                <div className="analysis-toolbar"><div><h3>Investigation</h3><p>{investigation ? `Completed ${formatDate(investigation.finished_at)}` : "Collect operational evidence and rank likely causes."}</p></div><button className="button button-primary" onClick={investigateSelected} disabled={runBusy}><Icon name="search" />{busy === "investigation" ? "Investigating…" : investigation ? "Run again" : "Investigate incident"}</button></div>

                {investigation && <>
                  <div className="workflow-strip"><span className="workflow-step done"><i>1</i> Collect evidence</span><span className="workflow-line" /><span className="workflow-step done"><i>2</i> Correlate signals</span><span className="workflow-line" /><span className="workflow-step done"><i>3</i> Rank causes</span></div>
                  <InvestigationTimeline incident={incident} investigation={investigation} />
                  <div className="finding-header"><div><h3>Root-cause hypotheses</h3><p>Ranked using observed telemetry and cited references</p></div><span className="subtle-count">{findings.length} candidates</span></div>
                  <div className="hypothesis-list">
                    {findings.map((hypothesis) => <article className="hypothesis-card" key={hypothesis.id}>
                      <div className="hypothesis-title"><span className="rank-badge">{String(hypothesis.rank).padStart(2, "0")}</span><div><h4>{hypothesis.hypothesis_text}</h4><p>{hypothesis.reasoning_summary}</p></div><div className="confidence"><ConfidenceRing value={hypothesis.confidence} /><small>system score · uncalibrated</small></div></div>
                      <div className="cited-evidence"><span className="mini-label">CITED EVIDENCE</span><div>{hypothesis.supporting_evidence_ids.map((id) => {
                        const cited = investigation.evidence.find((item) => item.id === id);
                        return cited ? <span key={id} className={`evidence-chip ${cited.category === "evidence" ? "reference-chip" : ""}`} title={cited.payload_json?.message || cited.payload_json?.content || cited.label}>E-{id} · {cited.label}</span> : null;
                      })}</div></div>
                      {hypothesis.contradicting_evidence_ids?.length > 0 && <div className="cited-evidence contradicting-evidence"><span className="mini-label">CONTRADICTING SIGNALS</span><div>{hypothesis.contradicting_evidence_ids.map((id) => {
                        const cited = investigation.evidence.find((item) => item.id === id);
                        return cited ? <span key={id} className="evidence-chip" title={cited.label}>E-{id} · {cited.label}</span> : null;
                      })}</div></div>}
                      {hypothesis.remediations.map((item) => <div className="remediation-box" key={item.id}>
                        <div className="remediation-main"><div className="remediation-icon"><Icon name="shield" /></div><div><div className="mini-label">FIXED CATALOG ACTION · {item.risk_level} RISK</div><h5>{item.rationale.split(". Suggested")[0]}</h5><p>Rollback: {item.rollback_plan}</p></div></div>
                        {!item.approved ? <div className="approval-row"><input aria-label="Approver name" placeholder="Your name" value={approver} onChange={(event) => setApprover(event.target.value)} /><button className="button button-dark" onClick={() => approve(item)} disabled={runBusy}>{busy === `approve-${item.id}` ? "Saving…" : "Approve remediation"}</button></div> : <div className="approved-row"><Badge tone="success">Approved</Badge><span>Human approval recorded</span><button className="button button-outline" onClick={() => validate(item)} disabled={runBusy}>{busy === `validate-${item.id}` ? "Validating…" : "Validate in simulator"}</button></div>}
                        {item.approved && <ValidationHistory remediation={item} refreshToken={validationRefresh} />}
                      </div>)}
                    </article>)}
                  </div>
                  <div className="insight-grid">
                    <BarChart title="Evidence by source" data={evidenceBySource(investigation.evidence)} tone="blue" />
                    <BarChart title="Slowest span per operation" unit=" ms" data={slowestSpans(investigation.evidence)} tone="amber" empty="No trace spans were stored" />
                    <BarChart title="Hypothesis scores (uncalibrated)" unit="%" data={hypothesisScores(findings)} tone="green" />
                  </div>
                  <SimilarIncidents incidentId={incident.id} refreshKey={investigation.id} onSelect={chooseIncident} />
                  <EvidenceExplorer evidence={investigation.evidence} hypotheses={findings} />
                  {incident.status !== "resolved" && incident.status !== "closed" && <div className="resolve-row"><div><Icon name="check" /><span>After you review the validation results, close the incident.</span></div><button className="button button-outline" onClick={resolveIncident} disabled={runBusy}>Mark resolved</button></div>}
                </>}
              </>}
            </div>
          </section>

          <footer className="page-footer"><span>TraceMind · deterministic investigation workflow</span><span>{health?.status === "ok" ? "API connected" : "API unavailable"} · Local development</span></footer>
        </div>
      </main>
    </div>
  );
}

function ValidationHistory({ remediation, refreshToken }) {
  const [results, setResults] = useState([]);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let alive = true;
    listValidations(remediation.id)
      .then((data) => { if (alive) { setResults(data); setLoaded(true); } })
      .catch(() => { if (alive) setLoaded(true); });
    return () => { alive = false; };
  }, [remediation.id, refreshToken]);
  if (!loaded || !results.length) return null;
  const latest = results[0];
  return <div className="validation-result"><span className={`result-mark ${latest.status === "passed" ? "passed" : "failed"}`}><Icon name={latest.status === "passed" ? "check" : "pulse"} /></span><div><strong>Validation {latest.status}</strong><p>{latest.summary}</p><small>Before: {latest.results?.baseline_failures ?? "—"} failed · After: {latest.results?.fixed_failures ?? "—"} failed · Latency {latest.results?.payment_latency_before_ms ?? "—"} → {latest.results?.payment_latency_after_ms ?? "—"} ms</small></div></div>;
}
