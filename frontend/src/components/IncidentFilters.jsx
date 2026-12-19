import { useEffect, useState } from "react";

const STATUSES = ["open", "investigating", "resolved", "closed"];
const SEVERITIES = ["critical", "high", "medium", "low"];
const SERVICES = ["user-service", "order-service", "payment-service", "inventory-service"];

export default function IncidentFilters({ filters, onChange, total }) {
  const [draft, setDraft] = useState(filters.q || "");
  useEffect(() => {
    if (draft === (filters.q || "")) return undefined;
    const timer = setTimeout(() => onChange({ q: draft.trim() }), 300);
    return () => clearTimeout(timer);
  }, [draft, filters.q, onChange]);
  const active = Object.values(filters).some(Boolean);
  const select = (key, label, options) => (
    <select aria-label={label} value={filters[key] || ""} onChange={(event) => onChange({ [key]: event.target.value })}>
      <option value="">{label}</option>
      {options.map((option) => <option key={option} value={option}>{option}</option>)}
    </select>
  );
  return (
    <div className="filter-bar" role="search">
      <input
        type="search" aria-label="Search incidents" placeholder="Search title…"
        value={draft} onChange={(event) => setDraft(event.target.value)}
      />
      {select("status", "Any status", STATUSES)}
      {select("severity", "Any severity", SEVERITIES)}
      {select("service", "Any service", SERVICES)}
      {active && <button onClick={() => { setDraft(""); onChange({ q: "", status: "", severity: "", service: "" }); }}>Clear</button>}
      <span className="filter-count">{total} shown</span>
    </div>
  );
}
