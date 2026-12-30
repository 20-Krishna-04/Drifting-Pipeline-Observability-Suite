import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowUpDown,
  CheckCircle2,
  Clock,
  Database,
  Flame,
  GitBranch,
  Layers,
  RefreshCw,
  ShieldAlert,
  Upload,
  X,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Legend,
} from "recharts";
import {
  fetchPipelineIncidents,
  fetchPipelineRuns,
  fetchPipelines,
  fetchRunDetail,
  rebaselineRun,
  resolveIncident,
  seedDemo,
  uploadBatchCsv,
} from "./api";
import type { FeatureMetric, Incident, PipelineSummary, RunDetail, RunSummary, Severity } from "./types";

function StatusBadge({ status }: { status: Severity }) {
  const styles: Record<Severity, string> = {
    OK: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
    WARN: "bg-amber-500/15 text-amber-400 border-amber-500/30",
    CRITICAL: "bg-rose-500/15 text-rose-400 border-rose-500/30",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold tracking-wide ${styles[status]}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          status === "OK" ? "bg-emerald-400" : status === "WARN" ? "bg-amber-400" : "bg-rose-400"
        }`}
      />
      {status}
    </span>
  );
}

type SortKey = "column_name" | "null_rate" | "psi_score" | "severity";

export default function App() {
  const [pipelines, setPipelines] = useState<PipelineSummary[]>([]);
  const [selectedPipelineId, setSelectedPipelineId] = useState<number | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null);
  const [selectedFeature, setSelectedFeature] = useState<string | null>(null);

  const [chartTab, setChartTab] = useState<"psi" | "volume">("psi");
  const [sortKey, setSortKey] = useState<SortKey>("psi_score");
  const [sortAsc, setSortAsc] = useState(false);

  const [loading, setLoading] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [rebaselining, setRebaselining] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadLabel, setUploadLabel] = useState("");
  const [uploading, setUploading] = useState(false);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 4000);
  };

  const loadPipelineData = useCallback(async (pipelineId: number, pickRunId?: number) => {
    const [runsData, incData] = await Promise.all([
      fetchPipelineRuns(pipelineId),
      fetchPipelineIncidents(pipelineId),
    ]);
    setRuns(runsData);
    setIncidents(incData);

    const targetRunId =
      pickRunId ??
      (runsData.find((r) => r.status === "CRITICAL")?.id ||
        runsData[runsData.length - 1]?.id ||
        null);
    setSelectedRunId(targetRunId);
  }, []);

  const loadAll = useCallback(
    async (preferredPipelineId?: number, preferredRunId?: number) => {
      setLoading(true);
      try {
        const list = await fetchPipelines();
        setPipelines(list);
        const pid = preferredPipelineId ?? selectedPipelineId ?? list[0]?.id ?? null;
        setSelectedPipelineId(pid);
        if (pid !== null) {
          await loadPipelineData(pid, preferredRunId);
        }
      } catch (err) {
        showToast(err instanceof Error ? err.message : "Failed to load pipelines");
      } finally {
        setLoading(false);
      }
    },
    [loadPipelineData, selectedPipelineId]
  );

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (selectedRunId === null) {
      setRunDetail(null);
      return;
    }
    fetchRunDetail(selectedRunId)
      .then((detail) => {
        setRunDetail(detail);
        if (detail.metrics.length > 0) {
          const worst = [...detail.metrics].sort((a, b) => (b.psi_score ?? 0) - (a.psi_score ?? 0))[0];
          setSelectedFeature(worst.column_name);
        } else {
          setSelectedFeature(null);
        }
      })
      .catch((err) => showToast(err instanceof Error ? err.message : "Failed to load run details"));
  }, [selectedRunId]);

  const currentPipeline = useMemo(
    () => pipelines.find((p) => p.id === selectedPipelineId) ?? null,
    [pipelines, selectedPipelineId]
  );

  const handleSeedDemo = async () => {
    setSeeding(true);
    try {
      const res = await seedDemo();
      showToast("30-day chaos demo seeded successfully.");
      await loadAll(res.pipeline_id);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to seed demo");
    } finally {
      setSeeding(false);
    }
  };

  const handleRebaseline = async () => {
    if (!selectedPipelineId || !selectedRunId) return;
    setRebaselining(true);
    try {
      const res = await rebaselineRun(selectedPipelineId, selectedRunId);
      showToast(`Promoted to baseline v${res.new_baseline_version}.`);
      await loadAll(selectedPipelineId, selectedRunId);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Re-baseline failed");
    } finally {
      setRebaselining(false);
    }
  };

  const handleResolveIncident = async (incidentId: number) => {
    try {
      await resolveIncident(incidentId);
      setIncidents((prev) => prev.map((i) => (i.id === incidentId ? { ...i, resolved: true } : i)));
      if (selectedPipelineId) {
        const list = await fetchPipelines();
        setPipelines(list);
      }
      showToast("Incident marked as resolved.");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to resolve incident");
    }
  };

  const handleUploadCsv = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPipelineId || !uploadFile) return;
    setUploading(true);
    try {
      const res = await uploadBatchCsv(selectedPipelineId, uploadFile, uploadLabel || undefined);
      setUploadOpen(false);
      setUploadFile(null);
      setUploadLabel("");
      showToast(`Ingested ${res.row_count} rows (${res.status}) in ${res.latency_ms} ms.`);
      await loadAll(selectedPipelineId, res.run_id);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "CSV upload failed");
    } finally {
      setUploading(false);
    }
  };

  const sortedMetrics = useMemo<FeatureMetric[]>(() => {
    if (!runDetail) return [];
    const sevRank: Record<Severity, number> = { OK: 0, WARN: 1, CRITICAL: 2 };
    return [...runDetail.metrics].sort((a, b) => {
      let diff = 0;
      if (sortKey === "column_name") diff = a.column_name.localeCompare(b.column_name);
      else if (sortKey === "null_rate") diff = a.null_rate - b.null_rate;
      else if (sortKey === "psi_score") diff = (a.psi_score ?? -1) - (b.psi_score ?? -1);
      else if (sortKey === "severity") diff = sevRank[a.severity] - sevRank[b.severity];
      return sortAsc ? diff : -diff;
    });
  }, [runDetail, sortAsc, sortKey]);

  const activeMetric = useMemo(
    () => runDetail?.metrics.find((m) => m.column_name === selectedFeature) ?? null,
    [runDetail, selectedFeature]
  );

  const histogramChartData = useMemo(() => {
    if (!activeMetric) return [];
    const labels = activeMetric.baseline_hist?.labels ?? activeMetric.current_hist?.labels ?? [];
    const baseVals = activeMetric.baseline_hist?.values ?? [];
    const currVals = activeMetric.current_hist?.values ?? [];
    return labels.map((label, idx) => ({
      bucket: label,
      Baseline: baseVals[idx] ?? 0,
      Current: currVals[idx] ?? 0,
    }));
  }, [activeMetric]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) setSortAsc(!sortAsc);
    else {
      setSortKey(key);
      setSortAsc(false);
    }
  };

  const schemaDiff = runDetail?.schema_diff;
  const hasSchemaAlert =
    Boolean(schemaDiff?.missing_columns?.length) ||
    Boolean(schemaDiff?.added_columns?.length) ||
    Boolean(schemaDiff?.dtype_mismatches?.length);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Toast */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 rounded-lg border border-indigo-500/40 bg-slate-900 px-4 py-2.5 text-sm text-indigo-100 shadow-xl">
          {toast}
        </div>
      )}

      {/* Top Control Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-400 ring-1 ring-indigo-500/40">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-white">
                Drifting-Pipeline Observability Suite
              </h1>
              <p className="text-xs text-slate-400">
                Schema guards · Null spikes · Volume anomalies · PSI / KS / JS drift
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5">
              <Database className="h-4 w-4 text-slate-400" />
              <select
                value={selectedPipelineId ?? ""}
                onChange={(e) => {
                  const id = Number(e.target.value);
                  setSelectedPipelineId(id);
                  loadPipelineData(id);
                }}
                className="bg-transparent text-sm font-medium text-slate-100 outline-none"
              >
                {pipelines.map((p) => (
                  <option key={p.id} value={p.id} className="bg-slate-900 text-slate-100">
                    {p.name} (v{p.active_baseline_version ?? 1})
                  </option>
                ))}
              </select>
            </div>

            <button
              onClick={handleSeedDemo}
              disabled={seeding}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-sm font-medium text-amber-300 transition hover:bg-amber-500/25 disabled:opacity-50"
            >
              <Flame className="h-4 w-4" />
              {seeding ? "Seeding..." : "Run 30-Day Chaos Demo"}
            </button>

            <button
              onClick={() => setUploadOpen(true)}
              disabled={!selectedPipelineId}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50"
            >
              <Upload className="h-4 w-4" />
              Upload Batch CSV
            </button>

            <button
              onClick={() => loadAll()}
              disabled={loading}
              title="Refresh"
              className="rounded-lg border border-slate-800 bg-slate-900 p-2 text-slate-300 transition hover:bg-slate-800"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] space-y-6 px-6 py-6">
        {/* KPI Summary Cards */}
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-slate-400">
              <span>Pipeline Status</span>
              <ShieldAlert className="h-4 w-4 text-slate-500" />
            </div>
            <div className="mt-3 flex items-center justify-between">
              <StatusBadge status={currentPipeline?.latest_status ?? "OK"} />
              <span className="text-xs text-slate-400">{currentPipeline?.latest_run_label ?? "—"}</span>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-slate-400">
              <span>Total Runs Monitored</span>
              <Layers className="h-4 w-4 text-slate-500" />
            </div>
            <div className="mt-2 text-2xl font-bold text-white">{currentPipeline?.total_runs ?? 0}</div>
            <div className="mt-1 text-xs text-slate-400">
              Active baseline v{currentPipeline?.active_baseline_version ?? 1}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-slate-400">
              <span>Active Incidents</span>
              <AlertTriangle className="h-4 w-4 text-rose-400" />
            </div>
            <div className="mt-2 text-2xl font-bold text-rose-400">
              {currentPipeline?.unresolved_incidents ?? 0}
            </div>
            <div className="mt-1 text-xs text-slate-400">Unresolved across all runs</div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-slate-400">
              <span>Avg Profiling Latency</span>
              <Clock className="h-4 w-4 text-indigo-400" />
            </div>
            <div className="mt-2 text-2xl font-bold text-white">
              {currentPipeline ? `${currentPipeline.avg_latency_ms.toFixed(1)} ms` : "—"}
            </div>
            <div className="mt-1 text-xs text-slate-400">Per batch evaluation</div>
          </div>
        </section>

        {/* Timeline + Incident Panel */}
        <section className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          {/* Interactive Drift & Volume Timeline */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 xl:col-span-2">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-white">Drift & Volume Timeline</h2>
                <p className="text-xs text-slate-400">Click any data point to inspect that run below</p>
              </div>
              <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
                <button
                  onClick={() => setChartTab("psi")}
                  className={`rounded-md px-3 py-1 font-medium transition ${
                    chartTab === "psi" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Max PSI Score
                </button>
                <button
                  onClick={() => setChartTab("volume")}
                  className={`rounded-md px-3 py-1 font-medium transition ${
                    chartTab === "volume" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Batch Row Count
                </button>
              </div>
            </div>

            <div className="h-[290px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                {chartTab === "psi" ? (
                  <LineChart
                    data={runs}
                    onClick={(state) => {
                      const payload = state?.activePayload?.[0]?.payload as RunSummary | undefined;
                      if (payload?.id) setSelectedRunId(payload.id);
                    }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="run_label" stroke="#64748b" tick={{ fontSize: 11 }} />
                    <YAxis stroke="#64748b" tick={{ fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        border: "1px solid #334155",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <ReferenceLine
                      y={0.1}
                      stroke="#f59e0b"
                      strokeDasharray="5 5"
                      label={{ value: "WARN 0.10", fill: "#fbbf24", fontSize: 10, position: "insideTopRight" }}
                    />
                    <ReferenceLine
                      y={0.25}
                      stroke="#f43f5e"
                      strokeDasharray="5 5"
                      label={{ value: "CRITICAL 0.25", fill: "#fb7185", fontSize: 10, position: "insideTopRight" }}
                    />
                    <Line
                      type="monotone"
                      dataKey="max_psi"
                      name="Max PSI"
                      stroke="#818cf8"
                      strokeWidth={2.2}
                      dot={(props) => {
                        const { cx, cy, payload } = props;
                        const fill =
                          payload.status === "CRITICAL"
                            ? "#f43f5e"
                            : payload.status === "WARN"
                            ? "#f59e0b"
                            : "#10b981";
                        const isSelected = payload.id === selectedRunId;
                        return (
                          <circle
                            key={`dot-${payload.id}`}
                            cx={cx}
                            cy={cy}
                            r={isSelected ? 6 : 4}
                            fill={fill}
                            stroke={isSelected ? "#ffffff" : "#0f172a"}
                            strokeWidth={isSelected ? 2 : 1}
                            style={{ cursor: "pointer" }}
                          />
                        );
                      }}
                    />
                  </LineChart>
                ) : (
                  <BarChart
                    data={runs}
                    onClick={(state) => {
                      const payload = state?.activePayload?.[0]?.payload as RunSummary | undefined;
                      if (payload?.id) setSelectedRunId(payload.id);
                    }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="run_label" stroke="#64748b" tick={{ fontSize: 11 }} />
                    <YAxis stroke="#64748b" tick={{ fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        border: "1px solid #334155",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="row_count" name="Rows" fill="#38bdf8" radius={[4, 4, 0, 0]} cursor="pointer" />
                  </BarChart>
                )}
              </ResponsiveContainer>
            </div>
          </div>

          {/* Incident Triage Panel */}
          <div className="flex max-h-[380px] flex-col rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Incident Triage</h2>
              <span className="rounded-full bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                {incidents.filter((i) => !i.resolved).length} open
              </span>
            </div>
            <div className="flex-1 space-y-2.5 overflow-y-auto pr-1">
              {incidents.length === 0 ? (
                <div className="flex h-full items-center justify-center text-xs text-slate-500">
                  No incidents recorded.
                </div>
              ) : (
                incidents.map((inc) => (
                  <div
                    key={inc.id}
                    className={`rounded-lg border p-3 text-xs transition ${
                      inc.resolved
                        ? "border-slate-800 bg-slate-950/40 opacity-60"
                        : inc.severity === "CRITICAL"
                        ? "border-rose-500/30 bg-rose-500/5"
                        : "border-amber-500/30 bg-amber-500/5"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-200">
                          {inc.failure_type}
                        </span>
                        {inc.run_label && (
                          <button
                            onClick={() => inc.run_id && setSelectedRunId(inc.run_id)}
                            className="text-[11px] font-medium text-indigo-400 hover:underline"
                          >
                            {inc.run_label}
                          </button>
                        )}
                      </div>
                      {!inc.resolved ? (
                        <button
                          onClick={() => handleResolveIncident(inc.id)}
                          className="shrink-0 rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/20"
                        >
                          Resolve
                        </button>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400">
                          <CheckCircle2 className="h-3 w-3" /> Resolved
                        </span>
                      )}
                    </div>
                    <p className="mt-1.5 leading-relaxed text-slate-300">{inc.summary}</p>
                    {inc.affected_assets.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {inc.affected_assets.map((asset) => (
                          <span
                            key={asset}
                            className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-400 ring-1 ring-slate-800"
                          >
                            {asset}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </section>

        {/* Run Deep-Dive Inspector */}
        {runDetail && (
          <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
              <div className="flex flex-wrap items-center gap-3">
                <h2 className="text-base font-semibold text-white">Run Inspector: {runDetail.run_label}</h2>
                <StatusBadge status={runDetail.status} />
                <span className="text-xs text-slate-400">
                  {runDetail.row_count.toLocaleString()} rows · {runDetail.latency_ms.toFixed(2)} ms
                </span>
              </div>
              <button
                onClick={handleRebaseline}
                disabled={rebaselining}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/25 disabled:opacity-50"
              >
                <GitBranch className="h-3.5 w-3.5" />
                {rebaselining ? "Promoting..." : "Approve Re-Baseline"}
              </button>
            </div>

            {/* Schema Diff Banner */}
            {hasSchemaAlert && (
              <div className="mb-5 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3.5 text-xs">
                <div className="font-semibold text-rose-300">Schema Diff Detected</div>
                <div className="mt-1.5 flex flex-wrap gap-2">
                  {schemaDiff?.missing_columns?.map((col) => (
                    <span
                      key={`miss-${col}`}
                      className="rounded border border-rose-500/40 bg-rose-500/20 px-2 py-0.5 font-mono text-rose-200"
                    >
                      − missing: {col}
                    </span>
                  ))}
                  {schemaDiff?.added_columns?.map((col) => (
                    <span
                      key={`add-${col}`}
                      className="rounded border border-amber-500/40 bg-amber-500/20 px-2 py-0.5 font-mono text-amber-200"
                    >
                      + added: {col}
                    </span>
                  ))}
                  {schemaDiff?.dtype_mismatches?.map((m) => (
                    <span
                      key={`type-${m.column}`}
                      className="rounded border border-rose-500/40 bg-rose-500/20 px-2 py-0.5 font-mono text-rose-200"
                    >
                      ≠ {m.column}: {m.expected} → {m.actual}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
              {/* Feature Metrics Table */}
              <div className="overflow-x-auto lg:col-span-3">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
                      <th className="cursor-pointer py-2.5 pr-3" onClick={() => toggleSort("column_name")}>
                        <span className="inline-flex items-center gap-1">
                          Column <ArrowUpDown className="h-3 w-3" />
                        </span>
                      </th>
                      <th className="py-2.5 pr-3">Type</th>
                      <th className="cursor-pointer py-2.5 pr-3" onClick={() => toggleSort("null_rate")}>
                        <span className="inline-flex items-center gap-1">
                          Null % <ArrowUpDown className="h-3 w-3" />
                        </span>
                      </th>
                      <th className="cursor-pointer py-2.5 pr-3" onClick={() => toggleSort("psi_score")}>
                        <span className="inline-flex items-center gap-1">
                          PSI <ArrowUpDown className="h-3 w-3" />
                        </span>
                      </th>
                      <th className="py-2.5 pr-3">KS p-val / JS Div</th>
                      <th className="cursor-pointer py-2.5" onClick={() => toggleSort("severity")}>
                        <span className="inline-flex items-center gap-1">
                          Severity <ArrowUpDown className="h-3 w-3" />
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {sortedMetrics.map((m) => (
                      <tr
                        key={m.id}
                        onClick={() => setSelectedFeature(m.column_name)}
                        className={`cursor-pointer transition ${
                          selectedFeature === m.column_name
                            ? "bg-indigo-500/15"
                            : "hover:bg-slate-800/50"
                        }`}
                      >
                        <td className="py-2.5 pr-3 font-mono font-medium text-white">{m.column_name}</td>
                        <td className="py-2.5 pr-3 text-slate-400">{m.feature_type}</td>
                        <td
                          className={`py-2.5 pr-3 font-mono ${
                            m.null_rate > 0.2
                              ? "text-rose-400 font-semibold"
                              : m.null_rate > 0.05
                              ? "text-amber-400"
                              : "text-slate-300"
                          }`}
                        >
                          {(m.null_rate * 100).toFixed(1)}%
                        </td>
                        <td
                          className={`py-2.5 pr-3 font-mono ${
                            (m.psi_score ?? 0) >= 0.25
                              ? "text-rose-400 font-semibold"
                              : (m.psi_score ?? 0) >= 0.1
                              ? "text-amber-400"
                              : "text-slate-300"
                          }`}
                        >
                          {m.psi_score !== null ? m.psi_score.toFixed(4) : "—"}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-slate-300">
                          {m.feature_type === "numeric"
                            ? m.ks_pvalue !== null
                              ? `p=${m.ks_pvalue.toFixed(4)}`
                              : "—"
                            : m.js_divergence !== null
                            ? `JS=${m.js_divergence.toFixed(4)}`
                            : "—"}
                        </td>
                        <td className="py-2.5">
                          <StatusBadge status={m.severity} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Distribution Overlay Histogram */}
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 lg:col-span-2">
                <div className="mb-3">
                  <h3 className="text-xs font-semibold text-white">
                    Distribution Overlay: {activeMetric ? activeMetric.column_name : "Select a feature"}
                  </h3>
                  <p className="text-[11px] text-slate-400">Baseline % vs. Current Run %</p>
                </div>
                <div className="h-[240px] w-full">
                  {histogramChartData.length > 0 ? (
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={histogramChartData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis
                          dataKey="bucket"
                          stroke="#64748b"
                          tick={{ fontSize: 10 }}
                          interval={0}
                          angle={-25}
                          textAnchor="end"
                          height={50}
                        />
                        <YAxis stroke="#64748b" tick={{ fontSize: 10 }} unit="%" />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0f172a",
                            border: "1px solid #334155",
                            borderRadius: "8px",
                            fontSize: "12px",
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: "11px" }} />
                        <Bar dataKey="Baseline" fill="#475569" radius={[3, 3, 0, 0]} />
                        <Bar dataKey="Current" fill="#818cf8" radius={[3, 3, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="flex h-full items-center justify-center text-xs text-slate-500">
                      Click any feature row to compare distributions.
                    </div>
                  )}
                </div>
              </div>
            </div>
          </section>
        )}
      </main>

      {/* Upload Batch CSV Modal */}
      {uploadOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-900 p-5 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-white">Upload Batch CSV</h3>
              <button onClick={() => setUploadOpen(false)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Profile a custom CSV batch against the active baseline of{" "}
              <span className="font-mono text-slate-200">{currentPipeline?.name}</span>.
            </p>
            <form onSubmit={handleUploadCsv} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs text-slate-300">Run Label (optional)</label>
                <input
                  type="text"
                  value={uploadLabel}
                  onChange={(e) => setUploadLabel(e.target.value)}
                  placeholder="e.g. Live Batch #31"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-300">CSV File</label>
                <input
                  type="file"
                  accept=".csv,text/csv"
                  required
                  onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-300 file:mr-3 file:rounded file:border-0 file:bg-indigo-600 file:px-2.5 file:py-1 file:text-xs file:text-white"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setUploadOpen(false)}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={uploading || !uploadFile}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
                >
                  {uploading ? "Profiling..." : "Ingest & Profile"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
