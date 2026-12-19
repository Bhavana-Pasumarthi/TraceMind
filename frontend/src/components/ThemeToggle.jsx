/** Light bulb switch: bulb on = light mode, bulb off = dark mode. */
export default function ThemeToggle({ theme, onToggle }) {
  const light = theme === "light";
  return (
    <button
      type="button"
      role="switch"
      aria-checked={light}
      aria-label="Light mode"
      className={`bulb-switch ${light ? "is-lit" : ""}`}
      title={light ? "Light is on — click to switch to dark mode" : "Light is off — click to switch to light mode"}
      onClick={onToggle}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <g className="bulb-rays" strokeLinecap="round">
          <path d="M12 .8v1.7M3.6 4.2l1.2 1.2M20.4 4.2l-1.2 1.2M1 11.5h1.7M21.3 11.5H23" />
        </g>
        <path className="bulb-glass" d="M12 3.6a6 6 0 0 0-3.7 10.7c.7.6 1.1 1.3 1.1 2.1v.6h5.2v-.6c0-.8.4-1.5 1.1-2.1A6 6 0 0 0 12 3.6Z" />
        <path className="bulb-base" strokeLinecap="round" d="M9.6 19.2h4.8M10.6 21.4h2.8" />
        <path className="bulb-filament" strokeLinecap="round" strokeLinejoin="round" d="M10.4 12.4 12 10l1.6 2.4" />
      </svg>
    </button>
  );
}
