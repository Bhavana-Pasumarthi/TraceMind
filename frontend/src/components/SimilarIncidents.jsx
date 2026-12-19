import { useEffect, useState } from "react";
import { getSimilarIncidents } from "../services/api";
import { incidentLabel } from "../utils/format";

export default function SimilarIncidents({ incidentId, refreshKey, onSelect }) {
  const [items, setItems] = useState(null);
  useEffect(() => {
    let alive = true;
    setItems(null);
    getSimilarIncidents(incidentId)
      .then((data) => { if (alive) setItems(data); })
      .catch(() => { if (alive) setItems([]); });
    return () => { alive = false; };
  }, [incidentId, refreshKey]);
  if (items === null) return null;
  return (
    <section className="similar-section" aria-label="Similar incidents">
      <div className="finding-header">
        <div><h3>Similar incidents</h3><p>Earlier incidents whose investigation ranked the same fix first</p></div>
        <span className="subtle-count">{items.length} found</span>
      </div>
      {items.length === 0 ? <p className="muted-copy">No earlier incident was diagnosed with the same fix.</p> : (
        <ul className="similar-list">
          {items.map((item) => {
            const label = incidentLabel(item.title);
            return (
            <li key={item.id}>
              <button onClick={() => onSelect(item.id)} title={item.title}>
                <strong>{label.name}{label.seed ? ` · seed ${label.seed}` : ""}</strong>
                <small>{item.service} · {item.severity} · shared fix: {item.shared_action}</small>
              </button>
            </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
