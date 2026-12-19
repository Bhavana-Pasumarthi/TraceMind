import { useCallback, useState } from "react";

export const THEME_KEY = "tracemind_theme";

function readTheme() {
  try {
    const stored = globalThis.localStorage?.getItem(THEME_KEY);
    if (stored === "light" || stored === "dark") return stored;
  } catch { /* storage blocked: fall back to the system preference */ }
  return globalThis.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyTheme(theme) {
  globalThis.document?.documentElement.setAttribute("data-theme", theme);
}

/** Light/dark theme. Only an explicit choice is saved, so the system preference still applies by default. */
export function useTheme() {
  const [theme, setTheme] = useState(() => {
    const initial = readTheme();
    applyTheme(initial);
    return initial;
  });
  const toggle = useCallback(() => {
    setTheme((current) => {
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next);
      try { globalThis.localStorage?.setItem(THEME_KEY, next); } catch { /* ignore */ }
      return next;
    });
  }, []);
  return [theme, toggle];
}
