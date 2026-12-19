import { useMemo, useState } from "react";
import { citationMap, evidenceTime } from "../utils/insights";

export default function EvidenceExplorer({ evidence, hypotheses = [] }) {
  const [category, setCategory] = useState("all");
  const [source, setSource] = useState("all");
  const [query, setQuery] = useState("");
  const [openId, setOpenId] = useState(null);
  const [showAll, setShowAll] = useState(false);
  const citations = useMemo(() => citationMap(hypotheses), [hypotheses]);
  const sources = useMemo(() => [...new Set(evidence.map((item) => item.source_type))].sort(), [evidence]);
  const needle = query.trim().toLowerCase();
  const filtered = evidence.filter((item) => (
    (category === "all" || item.category === category)
    && (source === "all" || item.source_type === source)
    && (!needle || item.label.toLowerCase().includes(needle))
  ));
  const visible = showAll ? filtered : filtered.slice(0, 12);

  return (
    <section className="evidence-section" aria-label="Evidence explorer">
      <div className="finding-header">
        <div><h3>Evidence explorer</h3><p>Filter stored facts and references; open a record to see exactly what was captured</p></div>
        <span className="subtle-count">{filtered.length} of {evidence.length} records</span>
      </div>
      <div className="evidence-filters">
        <input type="search" aria-label="Search evidence" placeholder="Search evidence…" value={query} onChange={(event) => setQuery(event.target.value)} />
        <select aria-label="Evidence kind" value={category} onChange={(event) => setCategory(event.target.value)}>
          <option value="all">All kinds</option><option value="fact">Facts</option><option value="evidence">References</option>
        </select>
        <select aria-label="Evidence source" value={source} onChange={(event) => setSource(event.target.value)}>
          <option value="all">All sources</option>
          {sources.map((name) => <option key={name} value={name}>{name}</option>)}
        </select>
      </div>
      <div className="evidence-list">
        {visible.map((item) => {
          const open = openId === item.id;
          const cited = citations.get(item.id);
          const time = evidenceTime(item);
          return (
            <div className="evidence-item" key={item.id}>
              <button className="evidence-row" aria-expanded={open} onClick={() => setOpenId(open ? null : item.id)}>
                <span className={`evidence-type ${item.category === "fact" ? "fact-type" : "reference-type"}`}>{item.category === "fact" ? "FACT" : "REFERENCE"}</span>
                <div>
                  <strong>{item.label}</strong>
                  <small>{item.source_type} · source #{item.source_ref_id} · E-{item.id}{cited?.supports.length ? ` · supports ${cited.supports.map((rank) => `#${rank}`).join(", ")}` : ""}{cited?.contradicts.length ? ` · contradicts ${cited.contradicts.map((rank) => `#${rank}`).join(", ")}` : ""}</small>
                </div>
              </button>
              {open && (
                <div className="evidence-detail">
                  {time !== null && <p><b>Observed</b> {new Date(time).toISOString()}</p>}
                  <p><b>Cited by</b> {cited ? [...cited.supports.map((rank) => `hypothesis #${rank} (supports)`), ...cited.contradicts.map((rank) => `hypothesis #${rank} (contradicts)`)].join(", ") : "no hypothesis"}</p>
                  <pre>{JSON.stringify(item.payload_json, null, 2).slice(0, 2400)}</pre>
                </div>
              )}
            </div>
          );
        })}
        {!filtered.length && <p className="muted-copy">{evidence.length ? "No evidence matches these filters." : "No telemetry was found inside the incident window."}</p>}
      </div>
      {filtered.length > 12 && <button className="show-more" onClick={() => setShowAll(!showAll)}>{showAll ? "Show fewer" : `Show all ${filtered.length} records`}</button>}
    </section>
  );
}
