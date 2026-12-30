import type { Incident, PipelineSummary, RunDetail, RunSummary } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed with status ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export async function fetchPipelines(): Promise<PipelineSummary[]> {
  const res = await fetch(`${API_BASE}/api/v1/pipelines`);
  return handleResponse<PipelineSummary[]>(res);
}

export async function fetchPipelineRuns(pipelineId: number): Promise<RunSummary[]> {
  const res = await fetch(`${API_BASE}/api/v1/pipelines/${pipelineId}/runs`);
  return handleResponse<RunSummary[]>(res);
}

export async function fetchPipelineIncidents(pipelineId: number): Promise<Incident[]> {
  const res = await fetch(`${API_BASE}/api/v1/pipelines/${pipelineId}/incidents`);
  return handleResponse<Incident[]>(res);
}

export async function fetchRunDetail(runId: number): Promise<RunDetail> {
  const res = await fetch(`${API_BASE}/api/v1/runs/${runId}`);
  return handleResponse<RunDetail>(res);
}

export async function seedDemo(): Promise<{ pipeline_id: number; name: string }> {
  const res = await fetch(`${API_BASE}/api/v1/seed-demo`, { method: "POST" });
  return handleResponse(res);
}

export async function uploadBatchCsv(pipelineId: number, file: File, runLabel?: string) {
  const form = new FormData();
  form.append("file", file);
  const qs = runLabel ? `?run_label=${encodeURIComponent(runLabel)}` : "";
  const res = await fetch(`${API_BASE}/api/v1/ingest/${pipelineId}${qs}`, {
    method: "POST",
    body: form,
  });
  return handleResponse<{ run_id: number; status: string; row_count: number; latency_ms: number }>(res);
}

export async function rebaselineRun(pipelineId: number, runId: number) {
  const res = await fetch(`${API_BASE}/api/v1/pipelines/${pipelineId}/rebaseline/${runId}`, {
    method: "POST",
  });
  return handleResponse<{ new_baseline_version: number }>(res);
}

export async function resolveIncident(incidentId: number) {
  const res = await fetch(`${API_BASE}/api/v1/incidents/${incidentId}/resolve`, {
    method: "PATCH",
  });
  return handleResponse<{ id: number; resolved: boolean }>(res);
}
