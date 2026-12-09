import React, { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Database,
  Upload,
  Download,
  RotateCcw,
  AlertTriangle,
  CheckCircle2,
  Sparkles,
} from 'lucide-react';
import { apiFetch, downloadFile } from '../api/client';

const TEMPLATE_TYPES = [
  { key: 'items', label: 'Items' },
  { key: 'movements', label: 'Stock Movements' },
  { key: 'suppliers', label: 'Suppliers' },
  { key: 'customers', label: 'Customers' },
  { key: 'purchase_orders', label: 'Purchase Orders' },
];

const CANONICAL_FIELDS: Record<string, string[]> = {
  items: ['sku', 'name', 'category', 'unit', 'location', 'quantity', 'reorder_level', 'reorder_qty', 'unit_cost', 'selling_price', 'supplier_id', 'hsn_code', 'gst_rate'],
  movements: ['sku', 'type', 'quantity', 'timestamp', 'reference', 'party'],
  suppliers: ['id', 'name', 'city', 'state', 'phone', 'lead_time_days', 'rating', 'gstin'],
  customers: ['name', 'gstin', 'state', 'city', 'phone', 'credit_limit', 'credit_days'],
  purchase_orders: ['po_number', 'supplier_id', 'sku', 'qty', 'unit_cost', 'status'],
};

export const DatasetUploadWizard: React.FC = () => {
  const queryClient = useQueryClient();
  const [files, setFiles] = useState<File[]>([]);
  const [datasetName, setDatasetName] = useState('');
  const [mode, setMode] = useState<'REPLACE' | 'MERGE'>('REPLACE');
  const [confirmName, setConfirmName] = useState('');
  const [dryRun, setDryRun] = useState<any>(null);
  const [mappingOverrides, setMappingOverrides] = useState<Record<string, Record<string, string>>>({});
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [recomputeJobId, setRecomputeJobId] = useState<string | null>(null);
  const [recomputeState, setRecomputeState] = useState<any>(null);
  const [noHistoryOffer, setNoHistoryOffer] = useState(false);

  const { data: datasets = [], refetch: refetchDatasets } = useQuery<any[]>({
    queryKey: ['datasets-history'],
    queryFn: async () => {
      const res = await apiFetch('/api/datasets');
      return Array.isArray(res) ? res : [];
    },
  });

  const activeDataset = datasets.find((d) => d.status === 'ACTIVE') || datasets[0];

  useEffect(() => {
    if (!recomputeJobId) return;
    const timer = setInterval(async () => {
      try {
        const st = await apiFetch(`/api/datasets/recompute/${encodeURIComponent(recomputeJobId)}`);
        setRecomputeState(st);
        if (st.status === 'DONE' || st.status === 'FAILED') {
          clearInterval(timer);
          queryClient.invalidateQueries();
        }
      } catch {
        clearInterval(timer);
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [recomputeJobId, queryClient]);

  const runDryRun = async (overrides?: Record<string, Record<string, string>>) => {
    if (files.length === 0) return;
    setErrorMsg(null);
    setStatusMsg(null);
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('mode', mode);
    const ov = overrides ?? mappingOverrides;
    if (Object.keys(ov).length > 0) {
      fd.append('mapping_overrides', JSON.stringify(ov));
    }
    try {
      const res = await apiFetch('/api/datasets/dry-run', { method: 'POST', body: fd });
      setDryRun(res);
      if (!datasetName && files[0]) {
        setDatasetName(files[0].name.replace(/\.[^.]+$/, ''));
      }
    } catch (err: any) {
      setErrorMsg(err.message || 'Dry-run validation failed');
    }
  };

  const applyMutation = useMutation({
    mutationFn: async () => {
      const fd = new FormData();
      files.forEach((f) => fd.append('files', f));
      fd.append('dataset_name', datasetName.trim());
      fd.append('mode', mode);
      if (mode === 'REPLACE') fd.append('confirm_name', confirmName.trim());
      if (Object.keys(mappingOverrides).length > 0) {
        fd.append('mapping_overrides', JSON.stringify(mappingOverrides));
      }
      return apiFetch('/api/datasets/apply', { method: 'POST', body: fd });
    },
    onSuccess: (res) => {
      setErrorMsg(null);
      setStatusMsg(`Dataset '${res.dataset?.name}' applied (Ticket: ${res.ticket_no}, Backup: ${res.backup_filename}).`);
      setRecomputeJobId(res.recompute_job_id);
      setNoHistoryOffer(!res.has_movement_history);
      setConfirmName('');
      refetchDatasets();
      queryClient.invalidateQueries();
    },
    onError: (err: any) => setErrorMsg(err.message || 'Failed to apply dataset'),
  });

  const restoreMutation = useMutation({
    mutationFn: (dsId: number) => apiFetch(`/api/datasets/${dsId}/restore`, { method: 'POST', body: {} }),
    onSuccess: (res) => {
      setStatusMsg(`Restored previous snapshot: ${res.restored_from}`);
      refetchDatasets();
      queryClient.invalidateQueries();
    },
    onError: (err: any) => setErrorMsg(err.message || 'Restore failed'),
  });

  const resetDemoMutation = useMutation({
    mutationFn: () => apiFetch('/api/datasets/reset-demo', { method: 'POST', body: {} }),
    onSuccess: (res) => {
      setStatusMsg(`Reset to demo dataset (backup: ${res.backup_filename}).`);
      refetchDatasets();
      queryClient.invalidateQueries();
    },
    onError: (err: any) => setErrorMsg(err.message || 'Reset failed'),
  });

  const genSyntheticMutation = useMutation({
    mutationFn: () => apiFetch('/api/datasets/generate-synthetic-history', { method: 'POST', body: {} }),
    onSuccess: () => {
      setNoHistoryOffer(false);
      setStatusMsg('Synthetic movement history generated and marked synthetic.');
      refetchDatasets();
      queryClient.invalidateQueries();
    },
  });

  const handleDownloadSkipped = async () => {
    if (!dryRun?.skipped_rows) return;
    const token = sessionStorage.getItem('ss_token') || localStorage.getItem('ss_token');
    const res = await fetch('/api/datasets/skipped-csv', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ skipped_rows: dryRun.skipped_rows }),
    });
    const text = await res.text();
    const blob = new Blob([text], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'skipped_rows_report.csv';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  };

  return (
    <div className="bg-white dark:bg-[#181B1A] rounded-3xl p-6 border border-black/5 dark:border-white/5 shadow-sm space-y-6 md:col-span-2" data-testid="dataset-wizard">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-black/5 dark:border-white/5 pb-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-2xl bg-[#5F7F6D]/15 flex items-center justify-center text-[#5F7F6D]">
            <Database className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-ink dark:text-white">Dataset Management &amp; Upload Wizard (Admin Only)</h3>
            <p className="text-xs text-muted">Upload CSV/XLSX/XLS datasets, inspect QA &amp; column mappings, and switch active data atomically</p>
          </div>
        </div>
        <button
          type="button"
          disabled={resetDemoMutation.isPending}
          onClick={() => resetDemoMutation.mutate()}
          className="px-3.5 py-1.5 rounded-full text-xs font-semibold border border-black/10 dark:border-white/10 hover:bg-black/5 dark:hover:bg-white/5 flex items-center gap-1.5"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          Reset to Demo Data
        </button>
      </div>

      {/* Active Dataset Summary */}
      {activeDataset && (
        <div className="p-4 rounded-2xl bg-black/5 dark:bg-white/5 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div>
            <span className="text-muted">Active Dataset: </span>
            <strong className="text-ink dark:text-white">{activeDataset.name}</strong>
            <span className="ml-2 font-mono text-muted">
              ({activeDataset.row_counts?.items ?? 0} items, quality {activeDataset.quality_score ?? 100}%)
            </span>
            {activeDataset.is_synthetic && (
              <span className="ml-2 px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/15 text-amber-600 dark:text-amber-300">
                Synthetic
              </span>
            )}
          </div>
          <span className="text-muted font-mono">
            {activeDataset.uploaded_by} · {String(activeDataset.uploaded_at || '').slice(0, 19)}
          </span>
        </div>
      )}

      {/* Step 1: Templates */}
      <div className="space-y-2">
        <div className="text-xs font-semibold">1. Download Templates (with sample row &amp; Column Guide)</div>
        <div className="flex flex-wrap gap-2">
          {TEMPLATE_TYPES.map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => downloadFile(`/api/datasets/template?type=${t.key}&format=xlsx`, `template_${t.key}.xlsx`)}
              className="px-3 py-1.5 rounded-full text-xs bg-black/5 dark:bg-white/5 hover:bg-black/10 dark:hover:bg-white/10 flex items-center gap-1.5"
            >
              <Download className="w-3 h-3 text-[#5F7F6D]" />
              {t.label} (.xlsx)
            </button>
          ))}
        </div>
      </div>

      {/* Step 2: Upload & Mode */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
        <div className="md:col-span-2 space-y-2">
          <label className="font-semibold block">2. Select CSV, XLSX, or XLS files (max 20 MB)</label>
          <input
            type="file"
            multiple
            accept=".csv,.xlsx,.xls"
            onChange={(e) => {
              const list = Array.from(e.target.files || []);
              setFiles(list);
              setDryRun(null);
              if (list[0] && !datasetName) {
                setDatasetName(list[0].name.replace(/\.[^.]+$/, ''));
              }
            }}
            className="w-full text-xs file:mr-3 file:py-1.5 file:px-4 file:rounded-full file:border-0 file:text-xs file:font-semibold file:bg-[#5F7F6D] file:text-white"
          />
        </div>
        <div className="space-y-2">
          <label className="font-semibold block">Import Mode</label>
          <div className="flex gap-2">
            {(['REPLACE', 'MERGE'] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className={`flex-1 py-1.5 rounded-full text-xs font-bold border ${
                  mode === m ? 'bg-[#5F7F6D] text-white border-[#5F7F6D]' : 'border-black/10 dark:border-white/10'
                }`}
              >
                {m}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <button
          type="button"
          disabled={files.length === 0}
          onClick={() => runDryRun()}
          className="px-4 py-2 rounded-full text-xs font-semibold bg-ink text-white dark:bg-white dark:text-ink disabled:opacity-40 flex items-center gap-1.5"
        >
          <Upload className="w-3.5 h-3.5" />
          Validate &amp; Preview (Dry Run)
        </button>
      </div>

      {errorMsg && (
        <div className="p-3 rounded-2xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-600 dark:text-rose-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}
      {statusMsg && (
        <div className="p-3 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}

      {/* Recompute Progress Bar */}
      {recomputeState && recomputeState.status !== 'UNKNOWN' && (
        <div className="p-3 rounded-2xl bg-black/5 dark:bg-white/5 space-y-1.5 text-xs">
          <div className="flex justify-between">
            <span className="font-semibold">{recomputeState.stage}</span>
            <span className="font-mono">{recomputeState.progress}%</span>
          </div>
          <div className="w-full h-2 rounded-full bg-black/10 dark:bg-white/10 overflow-hidden">
            <div className="h-full bg-[#5F7F6D] transition-all" style={{ width: `${recomputeState.progress || 0}%` }} />
          </div>
        </div>
      )}

      {/* Offer Synthetic History if uploaded dataset had no movement history */}
      {noHistoryOffer && (
        <div className="p-3.5 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-xs flex flex-wrap items-center justify-between gap-2">
          <span>Uploaded dataset has no movement history. Forecasts will show &ldquo;Not enough history&rdquo;.</span>
          <button
            type="button"
            onClick={() => genSyntheticMutation.mutate()}
            className="px-3 py-1.5 rounded-full bg-amber-600 text-white font-semibold flex items-center gap-1"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Generate demo history (marked synthetic)
          </button>
        </div>
      )}

      {/* Dry-Run QA Report, Column Mapping & Apply */}
      {dryRun && (
        <div className="p-4 rounded-2xl border border-black/10 dark:border-white/10 space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="font-bold">Quality Score: {dryRun.quality_score}%</span>
              <span className="text-emerald-600 font-semibold">{dryRun.valid_rows} valid</span>
              <span className="text-amber-600 font-semibold">{dryRun.skipped_count} skipped</span>
              {mode === 'MERGE' && dryRun.merge_diff && (
                <span className="font-mono text-muted">
                  Diff: +{dryRun.merge_diff.new} new, ~{dryRun.merge_diff.updated} updated, ={dryRun.merge_diff.unchanged} unchanged
                </span>
              )}
            </div>
            {dryRun.skipped_count > 0 && (
              <button type="button" onClick={handleDownloadSkipped} className="text-[#5F7F6D] hover:underline font-semibold">
                Download Skipped Rows CSV
              </button>
            )}
          </div>

          {/* Column Mapping Table */}
          {Array.isArray(dryRun.tables) &&
            dryRun.tables.map((t: any) => (
              <div key={t.source_key} className="p-3 rounded-xl bg-black/5 dark:bg-white/5 space-y-2">
                <div className="font-semibold">
                  {t.source_key} → <span className="font-mono text-[#5F7F6D]">{t.detected_table}</span> ({t.valid_rows}/{t.total_rows} valid)
                </div>
                <div className="flex flex-wrap gap-2">
                  {(t.headers || []).map((hdr: string) => (
                    <div key={hdr} className="flex items-center gap-1 bg-white dark:bg-[#101211] px-2 py-1 rounded-lg border border-black/10 dark:border-white/10">
                      <span className="font-mono text-[11px]">{hdr}</span>
                      <span>→</span>
                      <select
                        value={mappingOverrides[t.source_key]?.[hdr] ?? t.mapping?.[hdr] ?? ''}
                        onChange={(e) => {
                          const next = {
                            ...mappingOverrides,
                            [t.source_key]: { ...(mappingOverrides[t.source_key] || t.mapping || {}), [hdr]: e.target.value },
                          };
                          setMappingOverrides(next);
                          runDryRun(next);
                        }}
                        className="text-[11px] bg-transparent font-semibold outline-none"
                      >
                        <option value="">(ignore)</option>
                        {(CANONICAL_FIELDS[t.detected_table] || []).map((cf) => (
                          <option key={cf} value={cf}>{cf}</option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            ))}

          {/* Apply Controls */}
          <div className="flex flex-wrap items-end gap-3 pt-2 border-t border-black/10 dark:border-white/10">
            <div>
              <label className="block text-[11px] text-muted mb-1">Dataset Name</label>
              <input
                type="text"
                value={datasetName}
                onChange={(e) => setDatasetName(e.target.value)}
                className="px-3 py-1.5 rounded-xl bg-black/5 dark:bg-white/5 border border-black/10 dark:border-white/10 text-xs"
              />
            </div>
            {mode === 'REPLACE' && (
              <div>
                <label className="block text-[11px] text-muted mb-1">Type dataset name to confirm REPLACE</label>
                <input
                  type="text"
                  value={confirmName}
                  onChange={(e) => setConfirmName(e.target.value)}
                  placeholder={datasetName}
                  className="px-3 py-1.5 rounded-xl bg-black/5 dark:bg-white/5 border border-black/10 dark:border-white/10 text-xs"
                />
              </div>
            )}
            <button
              type="button"
              disabled={!dryRun.can_apply || applyMutation.isPending || (mode === 'REPLACE' && confirmName.trim() !== datasetName.trim())}
              onClick={() => applyMutation.mutate()}
              className="px-4 py-2 rounded-full text-xs font-semibold bg-[#5F7F6D] text-white disabled:opacity-40"
            >
              {applyMutation.isPending ? 'Applying…' : `Apply (${mode})`}
            </button>
          </div>
        </div>
      )}

      {/* Upload History with Restore */}
      {datasets.length > 0 && (
        <div className="space-y-2 text-xs">
          <div className="font-semibold">Upload History &amp; Snapshots</div>
          <div className="space-y-1.5 max-h-48 overflow-y-auto">
            {datasets.map((d) => (
              <div key={d.id} className="p-2.5 rounded-xl bg-black/5 dark:bg-white/5 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <span className="font-semibold">{d.name}</span>
                  <span className="ml-2 text-muted font-mono">[{d.mode}] {d.status}</span>
                </div>
                {d.backup_filename && (
                  <button
                    type="button"
                    onClick={() => restoreMutation.mutate(d.id)}
                    className="px-2.5 py-1 rounded-full text-[11px] font-semibold border border-black/10 dark:border-white/10 hover:bg-black/10"
                  >
                    Undo / Restore
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
