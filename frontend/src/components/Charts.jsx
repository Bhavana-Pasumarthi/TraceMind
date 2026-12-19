export default function BarChart({ title, data, unit = "", tone = "blue", empty = "No data" }) {
  const max = Math.max(...data.map((item) => item.value), 1);
  return (
    <figure className="chart-card">
      <figcaption>{title}</figcaption>
      {!data.length ? <p className="muted-copy">{empty}</p> : (
        <ul className="bar-chart" aria-label={title}>
          {data.map((item) => (
            <li key={item.label}>
              <span className="bar-label" title={item.label}>{item.label}</span>
              <span className="bar-track">
                <span className={`bar-fill bar-${tone}`} style={{ width: `${(item.value / max) * 100}%` }} />
              </span>
              <span className="bar-value">{Math.round(item.value * 10) / 10}{unit}</span>
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}
