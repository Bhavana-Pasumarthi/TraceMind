// Realistic investigation fixtures shared by the frontend tests.
export const evidence = [
  { id: 1, category: "fact", source_type: "metrics", label: "Metric sample", source_ref_id: 9,
    payload_json: { timestamp: "2026-03-01T14:02:00Z", queue_length: 8 } },
  { id: 2, category: "fact", source_type: "traces", label: "Trace span charge", source_ref_id: 3,
    payload_json: { start_time: "2026-03-01T14:01:00Z", operation: "charge", duration_ms: 1261, status: "ok" } },
  { id: 3, category: "fact", source_type: "traces", label: "Trace span charge", source_ref_id: 4,
    payload_json: { start_time: "2026-03-01T14:03:00Z", operation: "charge", duration_ms: 1900, status: "error" } },
  { id: 4, category: "fact", source_type: "logs", label: "Timed out", source_ref_id: 5,
    payload_json: { timestamp: "2026-03-01T14:04:00Z", level: "ERROR", error_type: "DatabaseConnectionTimeout" } },
  { id: 5, category: "evidence", source_type: "runbook", label: "Runbook: pool pressure", source_ref_id: 1,
    payload_json: { content: "Raise the pool size" } },
];
export const hypotheses = [
  { id: 1, rank: 1, hypothesis_text: "Pool saturation", confidence: 0.92,
    supporting_evidence_ids: [1, 4, 5], contradicting_evidence_ids: [2] },
];
