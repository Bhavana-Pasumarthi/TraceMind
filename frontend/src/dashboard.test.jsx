import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import App from "./App";
import EvidenceExplorer from "./components/EvidenceExplorer";
import IncidentFilters from "./components/IncidentFilters";
import { evidence, hypotheses } from "./testData";

const incident = {
  id: 7, title: "Payment pool pressure", severity: "critical", service: "payment-service",
  environment: "simulated", status: "open", started_at: "2026-03-01T14:02:00Z",
  description: "Connection timeouts under load", investigations: [{ id: 31 }],
};
const investigation = {
  id: 31, incident_id: 7, status: "completed", started_at: "2026-03-01T14:10:00Z",
  finished_at: "2026-03-01T14:10:01Z", plan: { stages: ["scope_window", "rank_root_cause_hypotheses"] },
  evidence,
  hypotheses: [{
    ...hypotheses[0], reasoning_summary: "Queue and timeouts", contradicting_evidence_ids: [2],
    remediations: [],
  }],
};

vi.mock("./services/api", () => ({
  approveRemediation: vi.fn(),
  checkHealth: vi.fn().mockResolvedValue({ status: "ok", database: "connected" }),
  getIncident: vi.fn(async () => incident),
  getInvestigation: vi.fn(async () => investigation),
  getSimilarIncidents: vi.fn().mockResolvedValue([{
    id: 9, title: "Earlier pool incident", service: "payment-service", severity: "high",
    shared_action: "increase_db_pool_size",
  }]),
  getSummary: vi.fn().mockResolvedValue({ counts: { investigations: 1, evidence: 5 } }),
  listIncidents: vi.fn().mockResolvedValue([{
    id: 7, title: "Payment pool pressure", severity: "critical", service: "payment-service",
    status: "open", started_at: "2026-03-01T14:02:00Z",
  }]),
  listRunbooks: vi.fn().mockResolvedValue([]),
  listValidations: vi.fn().mockResolvedValue([]),
  runInvestigation: vi.fn(), runSimulation: vi.fn(), saveAccessToken: vi.fn(),
  seedKnowledge: vi.fn(), updateIncidentStatus: vi.fn(), validateRemediation: vi.fn(),
}));

afterEach(() => { cleanup(); vi.useRealTimers(); });

describe("investigation dashboard", () => {
  it("shows the timeline, charts, similar incidents and evidence for an investigated incident", async () => {
    render(<App />);

    expect(await screen.findByRole("region", { name: "Investigation timeline" })).toBeTruthy();
    expect(screen.getByText("Scope time window")).toBeTruthy();
    expect(screen.getByText("Rank hypotheses")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Evidence by source" })).toBeTruthy();
    expect(screen.getByRole("list", { name: "Slowest span per operation" })).toBeTruthy();
    expect(screen.getByRole("list", { name: /Hypothesis scores/ })).toBeTruthy();
    expect(await screen.findByText("Earlier pool incident")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Evidence explorer" })).toBeTruthy();
  });
});

describe("EvidenceExplorer", () => {
  it("filters by kind, source and text and shows what cites each record", () => {
    render(<EvidenceExplorer evidence={evidence} hypotheses={hypotheses} />);
    expect(screen.getByText("5 of 5 records")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Evidence kind"), { target: { value: "evidence" } });
    expect(screen.getByText("1 of 5 records")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Evidence kind"), { target: { value: "all" } });

    fireEvent.change(screen.getByLabelText("Evidence source"), { target: { value: "traces" } });
    expect(screen.getByText("2 of 5 records")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search evidence"), { target: { value: "nothing matches" } });
    expect(screen.getByText("No evidence matches these filters.")).toBeTruthy();
  });

  it("expands a record to show its stored payload and citing hypotheses", () => {
    render(<EvidenceExplorer evidence={evidence} hypotheses={hypotheses} />);
    const row = screen.getByRole("button", { name: /Timed out/ });
    expect(row.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(row);
    expect(row.getAttribute("aria-expanded")).toBe("true");
    const detail = row.parentElement;
    expect(within(detail).getByText(/hypothesis #1 \(supports\)/)).toBeTruthy();
    expect(within(detail).getByText(/DatabaseConnectionTimeout/)).toBeTruthy();
  });
});

describe("IncidentFilters", () => {
  it("reports select changes immediately and debounces text search", () => {
    vi.useFakeTimers();
    const onChange = vi.fn();
    render(<IncidentFilters filters={{ q: "", status: "", severity: "", service: "" }} onChange={onChange} total={3} />);

    fireEvent.change(screen.getByLabelText("Any severity"), { target: { value: "critical" } });
    expect(onChange).toHaveBeenCalledWith({ severity: "critical" });

    fireEvent.change(screen.getByLabelText("Search incidents"), { target: { value: "pool" } });
    expect(onChange).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(350);
    expect(onChange).toHaveBeenLastCalledWith({ q: "pool" });
  });

  it("offers a Clear button only while a filter is active", () => {
    const onChange = vi.fn();
    const { rerender } = render(<IncidentFilters filters={{ q: "", status: "", severity: "", service: "" }} onChange={onChange} total={0} />);
    expect(screen.queryByRole("button", { name: "Clear" })).toBeNull();
    rerender(<IncidentFilters filters={{ q: "", status: "open", severity: "", service: "" }} onChange={onChange} total={1} />);
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(onChange).toHaveBeenCalledWith({ q: "", status: "", severity: "", service: "" });
  });
});
