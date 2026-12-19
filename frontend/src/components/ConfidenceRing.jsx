/** Circular gauge for the system's (uncalibrated) hypothesis score. */
export default function ConfidenceRing({ value }) {
  const percent = Math.max(0, Math.min(100, Math.round(value * 100)));
  const radius = 21;
  const circumference = 2 * Math.PI * radius;
  return (
    <div className="ring" role="img" aria-label={`System score ${percent} out of 100, uncalibrated`}>
      <svg viewBox="0 0 52 52" aria-hidden="true">
        <circle className="ring-track" cx="26" cy="26" r={radius} />
        <circle
          className="ring-value" cx="26" cy="26" r={radius}
          strokeDasharray={`${(percent / 100) * circumference} ${circumference}`}
          transform="rotate(-90 26 26)"
        />
      </svg>
      <strong>{percent}</strong>
    </div>
  );
}
