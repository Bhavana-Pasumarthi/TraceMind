import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import App from "./App";

vi.mock("./services/api", () => ({
  approveRemediation: vi.fn(),
  checkHealth: vi.fn().mockResolvedValue({ status: "ok", database: "connected" }),
  getIncident: vi.fn().mockResolvedValue({
    id: 7,
    title: "Payment pool pressure",
    severity: "critical",
    service: "payment-service",
    environment: "simulated",
    status: "open",
    started_at: "2026-03-01T14:00:00Z",
    description: "Connection timeouts under load",
    investigations: [],
  }),
  getInvestigation: vi.fn(),
  getSimilarIncidents: vi.fn().mockResolvedValue([]),
  listValidations: vi.fn().mockResolvedValue([]),
  getSummary: vi.fn().mockResolvedValue({ counts: { investigations: 0, evidence: 0 } }),
  listIncidents: vi.fn().mockResolvedValue([{
    id: 7,
    title: "Payment pool pressure",
    severity: "critical",
    service: "payment-service",
    status: "open",
    started_at: "2026-03-01T14:00:00Z",
  }]),
  listRunbooks: vi.fn().mockResolvedValue([]),
  runInvestigation: vi.fn(),
  runSimulation: vi.fn(),
  saveAccessToken: vi.fn(),
  seedKnowledge: vi.fn(),
  updateIncidentStatus: vi.fn(),
  validateRemediation: vi.fn(),
}));

afterEach(() => cleanup());

describe("TraceMind incident dashboard", () => {
  it("loads database health and selects the latest incident", async () => {
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Payment pool pressure" })).toBeTruthy();
    await waitFor(() => expect(screen.getByText("connected", { exact: true })).toBeTruthy());
    expect(screen.getByText("Connection timeouts under load")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Investigate incident/i })).toBeTruthy();
  });
});
