import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import ConfidenceRing from "./components/ConfidenceRing";
import ThemeToggle from "./components/ThemeToggle";
import { THEME_KEY, useTheme } from "./hooks/useTheme";
import { incidentLabel } from "./utils/format";

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});
afterEach(() => cleanup());

describe("useTheme", () => {
  it("starts light when nothing is saved and there is no dark system preference", () => {
    const { result } = renderHook(() => useTheme());
    expect(result.current[0]).toBe("light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem(THEME_KEY)).toBeNull(); // only explicit choices are saved
  });

  it("follows the system dark preference until the user chooses", () => {
    const original = globalThis.matchMedia;
    globalThis.matchMedia = () => ({ matches: true });
    try {
      const { result } = renderHook(() => useTheme());
      expect(result.current[0]).toBe("dark");
    } finally {
      globalThis.matchMedia = original;
    }
  });

  it("restores a saved choice and persists each toggle", () => {
    localStorage.setItem(THEME_KEY, "dark");
    const { result } = renderHook(() => useTheme());
    expect(result.current[0]).toBe("dark");

    act(() => result.current[1]());
    expect(result.current[0]).toBe("light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem(THEME_KEY)).toBe("light");

    act(() => result.current[1]());
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
  });

  it("ignores a corrupt saved value", () => {
    localStorage.setItem(THEME_KEY, "purple");
    const { result } = renderHook(() => useTheme());
    expect(result.current[0]).toBe("light");
  });
});

describe("ThemeToggle", () => {
  it("is a switch where the lit bulb means light mode", () => {
    const calls = [];
    const { rerender } = render(<ThemeToggle theme="light" onToggle={() => calls.push(1)} />);
    const bulb = screen.getByRole("switch", { name: "Light mode" });
    expect(bulb.getAttribute("aria-checked")).toBe("true");
    expect(bulb.className).toContain("is-lit");

    fireEvent.click(bulb);
    expect(calls).toHaveLength(1);

    rerender(<ThemeToggle theme="dark" onToggle={() => calls.push(1)} />);
    expect(bulb.getAttribute("aria-checked")).toBe("false");
    expect(bulb.className).not.toContain("is-lit");
  });
});

describe("ConfidenceRing", () => {
  it("describes the score to assistive technology and clamps out-of-range values", () => {
    const { rerender } = render(<ConfidenceRing value={0.92} />);
    expect(screen.getByRole("img", { name: /System score 92 out of 100/ })).toBeTruthy();
    rerender(<ConfidenceRing value={1.7} />);
    expect(screen.getByText("100")).toBeTruthy();
  });
});

describe("incidentLabel", () => {
  it("turns simulator titles into readable names and keeps the seed", () => {
    expect(incidentLabel("Simulated incident: db_pool_exhaustion (seed=63102)")).toEqual({
      name: "Database pool exhaustion", short: "DB pool exhaustion", seed: "63102", simulated: true,
    });
    expect(incidentLabel("Simulated incident: payment_latency").seed).toBeNull();
  });

  it("leaves real incident titles alone and handles unknown scenarios", () => {
    expect(incidentLabel("Checkout 500s after deploy")).toMatchObject({
      name: "Checkout 500s after deploy", seed: null, simulated: false,
    });
    expect(incidentLabel("Simulated incident: disk_full (seed=1)").name).toBe("Disk full");
    expect(incidentLabel("").name).toBe("");
  });
});
