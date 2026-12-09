import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { Database, Layers, Calendar, CheckCircle2, Settings } from 'lucide-react';
import { apiFetch } from '../api/client';
import { useAuth } from '../context/AuthContext';

interface DatasetOverviewViewProps {
  onNavigateTab?: (tab: any) => void;
}

export const DatasetOverviewView: React.FC<DatasetOverviewViewProps> = ({ onNavigateTab }) => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const isStorekeeper = user?.role === 'storekeeper';

  const { data: overview, isLoading } = useQuery<any>({
    queryKey: ['dataset-overview'],
    queryFn: () => apiFetch('/api/datasets/overview'),
  });

  const ds = overview?.active_dataset || {};
  const counts = overview?.counts || {};
  const range = overview?.movement_date_range || {};
  const basis = overview?.module_basis || {};
  const categories: string[] = Array.isArray(overview?.categories) ? overview.categories : [];

  return (
    <div className="space-y-6" data-testid="dataset-overview-view">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-ink-light dark:text-ink-dark flex items-center gap-2">
            <Database className="w-5 h-5 text-sage" />
            Dataset Overview
          </h2>
          <p className="text-xs text-muted mt-0.5">
            Active dataset lineage, record counts, quality score, and module computation basis
          </p>
        </div>

        {isAdmin && onNavigateTab && (
          <button
            type="button"
            onClick={() => onNavigateTab('settings')}
            className="px-4 py-2 rounded-pill text-xs font-semibold bg-ink-light dark:bg-white text-white dark:text-ink-light flex items-center gap-1.5"
          >
            <Settings className="w-3.5 h-3.5" />
            Manage / Upload Dataset
          </button>
        )}
      </div>

      {isLoading ? (
        <div className="h-40 rounded-card bg-black/5 dark:bg-white/5 animate-pulse" />
      ) : (
        <>
          {/* Active Dataset Card */}
          <div className="bg-card-light dark:bg-card-dark rounded-card p-6 border border-hairline-light dark:border-hairline-dark shadow-bento flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 flex-wrap">
                <h3 className="text-lg font-bold text-ink-light dark:text-ink-dark">{ds.name || 'Active Dataset'}</h3>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-300">
                  {ds.status || 'ACTIVE'}
                </span>
                {ds.is_synthetic && (
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-300">
                    Demo / Synthetic Data
                  </span>
                )}
              </div>
              <p className="text-xs text-muted">
                Uploaded by <strong>{ds.uploaded_by || 'system'}</strong> at{' '}
                <span className="font-mono">{ds.uploaded_at ? String(ds.uploaded_at).slice(0, 19) : 'N/A'}</span> · Mode:{' '}
                <span className="font-mono">{ds.mode || 'SEED'}</span>
              </p>
            </div>

            <div className="flex items-center gap-4">
              <div className="text-right">
                <div className="text-[11px] text-muted">Quality Score</div>
                <div className="text-xl font-bold font-mono text-emerald-500">{Number(ds.quality_score ?? 100)}%</div>
              </div>
              {!isStorekeeper && overview?.total_stock_value !== undefined && (
                <div className="text-right border-l border-hairline-light dark:border-hairline-dark pl-4">
                  <div className="text-[11px] text-muted">Total Stock Value</div>
                  <div className="text-xl font-bold font-mono">₹{Number(overview.total_stock_value || 0).toLocaleString('en-IN')}</div>
                </div>
              )}
            </div>
          </div>

          {/* Counts Grid */}
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            {[
              { label: 'Items (SKUs)', val: counts.items ?? 0 },
              { label: 'Categories', val: counts.categories ?? 0 },
              { label: 'Suppliers', val: counts.suppliers ?? 0 },
              { label: 'Customers', val: counts.customers ?? 0 },
              { label: 'Movements', val: counts.movements ?? 0 },
              { label: 'Purchase Orders', val: counts.purchase_orders ?? 0 },
            ].map((c) => (
              <div key={c.label} className="bg-card-light dark:bg-card-dark rounded-card p-4 border border-hairline-light dark:border-hairline-dark shadow-bento">
                <div className="text-[11px] text-muted">{c.label}</div>
                <div className="text-xl font-bold font-mono mt-1">{Number(c.val).toLocaleString()}</div>
              </div>
            ))}
          </div>

          {/* History Date Range & Module Basis */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento space-y-3 text-xs">
              <h3 className="text-sm font-bold flex items-center gap-2">
                <Calendar className="w-4 h-4 text-sage" />
                Movement History &amp; Categories
              </h3>
              <p className="text-muted">
                Date range: <strong className="font-mono text-ink-light dark:text-ink-dark">{range.start || 'N/A'}</strong> to{' '}
                <strong className="font-mono text-ink-light dark:text-ink-dark">{range.end || 'N/A'}</strong>
              </p>
              <div className="flex flex-wrap gap-1.5 pt-1">
                {categories.map((cat) => (
                  <span key={cat} className="px-2.5 py-0.5 rounded-full bg-black/5 dark:bg-white/10 text-[11px]">
                    {cat}
                  </span>
                ))}
              </div>
            </div>

            <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento space-y-2.5 text-xs">
              <h3 className="text-sm font-bold flex items-center gap-2">
                <Layers className="w-4 h-4 text-sage" />
                What Each Module Is Based On
              </h3>
              <div className="flex items-start gap-2 text-muted">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 mt-0.5 shrink-0" />
                <span>{basis.forecasts || 'Forecasts computed from active movement history.'}</span>
              </div>
              <div className="flex items-start gap-2 text-muted">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 mt-0.5 shrink-0" />
                <span>{basis.abc_xyz || 'ABC-XYZ computed from active catalog.'}</span>
              </div>
              <div className="flex items-start gap-2 text-muted">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 mt-0.5 shrink-0" />
                <span>{basis.status_engine || 'Status engine evaluates active inventory.'}</span>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
