import { describe, expect, it } from "vitest";
import {
  buildTimeline, citationMap, evidenceBySource, formatDuration, hypothesisScores, slowestSpans,
} from "./insights";
import { evidence, hypotheses } from "../testData";

describe("buildTimeline", () => {
  const timeline = buildTimeline(
    { started_at: "2026-03-01T14:02:00Z" },
    { evidence, started_at: "2026-03-01T14:10:00Z", finished_at: "2026-03-01T14:10:00.250Z", plan: { stages: ["scope_window"] } },
  );

  it("positions only timestamped facts between the first and last signal", () => {
    expect(timeline.events.map((event) => event.id)).toEqual([2, 1, 3, 4]); // runbook excluded
    expect(timeline.events[0].position).toBe(0);
    expect(timeline.events.at(-1).position).toBe(100);
    expect(timeline.incidentMarker).toBeCloseTo(33.33, 1);
  });

  it("marks failing signals and orders lanes", () => {
    expect(timeline.events.filter((event) => event.failing).map((event) => event.id)).toEqual([3, 4]);
    expect(timeline.lanes).toEqual(["logs", "metrics", "traces"]);
    expect(timeline.runDurationMs).toBe(250);
  });

  it("copes with no evidence and with a single instant", () => {
    expect(buildTimeline(null, null).events).toEqual([]);
    const single = buildTimeline(null, { evidence: [evidence[0]] });
    expect(single.events[0].position).toBe(0);
  });
});

describe("chart data", () => {
  it("counts evidence by source and groups references together", () => {
    expect(evidenceBySource(evidence)).toEqual([
      { label: "traces", value: 2 }, { label: "logs", value: 1 },
      { label: "metrics", value: 1 }, { label: "runbook / history", value: 1 },
    ]);
  });

  it("keeps the slowest span per operation", () => {
    expect(slowestSpans(evidence)).toEqual([{ label: "charge", value: 1900 }]);
  });

  it("maps citations both ways and formats scores and durations", () => {
    const map = citationMap(hypotheses);
    expect(map.get(4)).toEqual({ supports: [1], contradicts: [] });
    expect(map.get(2)).toEqual({ supports: [], contradicts: [1] });
    expect(hypothesisScores(hypotheses)[0].value).toBe(92);
    expect([formatDuration(null), formatDuration(250), formatDuration(2500), formatDuration(42_000)])
      .toEqual(["—", "250 ms", "2.50 s", "42.0 s"]);
  });
});
