import React from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  CheckCircle2,
  XCircle,
  AlertTriangle,
  TrendingUp,
  Truck,
  ShoppingCart,
  ClipboardCheck,
  ShieldCheck,
} from 'lucide-react';
import { apiFetch } from '../api/client';
import { ActivityFeed, type ActivityTicket } from '../components/ActivityFeed';
import { InfoPopover } from '../components/InfoPopover';

interface OperationsDeskViewProps {
  onNavigateTab: (tab: any) => void;
  onOpenTicket: (ticketNo: string) => void;
}

export const OperationsDeskView: React.FC<OperationsDeskViewProps> = ({
  onNavigateTab,
  onOpenTicket,
}) => {
  const queryClient = useQueryClient();

  const { data: dash } = useQuery<any>({
    queryKey: ['ops-dashboard'],
    queryFn: () => apiFetch('/api/dashboard'),
  });

  const { data: pendingTickets = [] } = useQuery<ActivityTicket[]>({
    queryKey: ['activity-tickets', 'pending-ops'],
    queryFn: async () => {
      const res = await apiFetch('/api/activity?status=PENDING_APPROVAL&limit=20');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: pos = [] } = useQuery<any[]>({
    queryKey: ['ops-pos'],
    queryFn: async () => {
      const res = await apiFetch('/api/procurement');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: cycleCounts = [] } = useQuery<any[]>({
    queryKey: ['ops-cycle-counts'],
    queryFn: async () => {
      const res = await apiFetch('/api/cycle-counts');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: reorders = [] } = useQuery<any[]>({
    queryKey: ['ops-reorders'],
    queryFn: async () => {
      const res = await apiFetch('/api/inventory/reorders');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: suppliers = [] } = useQuery<any[]>({
    queryKey: ['ops-suppliers'],
    queryFn: async () => {
      const res = await apiFetch('/api/suppliers');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: salesOrders = [] } = useQuery<any[]>({
    queryKey: ['ops-sales-orders'],
    queryFn: async () => {
      const res = await apiFetch('/api/sales/orders');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: customers = [] } = useQuery<any[]>({
    queryKey: ['ops-customers'],
    queryFn: async () => {
      const res = await apiFetch('/api/customers');
      return Array.isArray(res) ? res : [];
    },
  });

  const confirmCustomerMut = useMutation({
    mutationFn: (custId: number) => apiFetch(`/api/customers/${custId}/confirm-review`, { method: 'POST', body: {} }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['ops-customers'] });
      queryClient.invalidateQueries({ queryKey: ['/api/customers'] });
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
    },
  });

  const approvePOMut = useMutation({
    mutationFn: (poId: number) => apiFetch(`/api/procurement/${poId}/approve`, { method: 'POST', body: {} }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['ops-pos'] });
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
    },
  });

  const approveTicketMut = useMutation({
    mutationFn: (ticketNo: string) => apiFetch(`/api/activity/${encodeURIComponent(ticketNo)}/approve`, { method: 'POST', body: {} }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
      queryClient.invalidateQueries({ queryKey: ['ops-dashboard'] });
    },
  });

  const rejectTicketMut = useMutation({
    mutationFn: (ticketNo: string) =>
      apiFetch(`/api/activity/${encodeURIComponent(ticketNo)}/reject`, {
        method: 'POST',
        body: { reason: 'Rejected by manager' },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
    },
  });

  const approveCCMut = useMutation({
    mutationFn: (ccId: number) => apiFetch(`/api/cycle-counts/${ccId}/approve`, { method: 'POST', body: {} }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['ops-cycle-counts'] });
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
    },
  });

  const draftPOs = pos.filter((p) => p.status === 'DRAFT');
  const submittedCCs = cycleCounts.filter((c) => c.status === 'SUBMITTED' || c.status === 'PENDING_APPROVAL');
  const quoteOverrides = salesOrders.filter((s) => s.status === 'QUOTE');
  const reviewCustomers = customers.filter((c) => c.needs_review || c.status === 'PENDING_REVIEW' || c.status === 'DRAFT');
  const totalApprovals = pendingTickets.length + draftPOs.length + submittedCCs.length + reviewCustomers.length;

  const ageing = dash?.receivables_ageing || {};
  const funnel = dash?.sales_funnel || {};
  const totalReceivables = Number(ageing.total_receivables || 0);
  const pipelineVal = Number(funnel.total_pipeline_value || dash?.stock_value || 0);

  return (
    <div className="space-y-6" data-testid="operations-desk">
      {/* KPI Summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="text-xs text-muted font-medium flex items-center gap-1">Approvals Queue <InfoPopover termKey="approval_status" /></div>
          <div className="text-2xl font-bold mt-1 text-amber-500 font-mono">{totalApprovals}</div>
          <div className="text-[11px] text-muted mt-1">{draftPOs.length} POs · {pendingTickets.length} Stock · {submittedCCs.length} Counts</div>
        </div>
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="text-xs text-muted font-medium flex items-center gap-1">Low-Stock Reorders <InfoPopover termKey="reorder_level" /></div>
          <div className="text-2xl font-bold mt-1 text-rose-500 font-mono">{reorders.length}</div>
          <div className="text-[11px] text-muted mt-1">SKUs below safety threshold</div>
        </div>
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="text-xs text-muted font-medium flex items-center gap-1">Receivables Outstanding <InfoPopover termKey="receivables_ageing" /></div>
          <div className="text-2xl font-bold mt-1 font-mono">₹{totalReceivables.toLocaleString()}</div>
          <div className="text-[11px] text-muted mt-1">{quoteOverrides.length} open quotes in pipeline</div>
        </div>
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="text-xs text-muted font-medium flex items-center gap-1">Inventory / Working Capital <InfoPopover termKey="working_capital" /></div>
          <div className="text-2xl font-bold mt-1 font-mono">₹{pipelineVal.toLocaleString()}</div>
          <div className="text-[11px] text-muted mt-1">{suppliers.length} active suppliers</div>
        </div>
      </div>

      {/* Approvals Queue */}
      <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-bold flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-amber-500" />
            Approvals Queue
          </h3>
          <span className="text-xs text-muted">POs, Stock Adjustments, Cycle Counts &amp; Quotes</span>
        </div>

        {totalApprovals === 0 && quoteOverrides.length === 0 ? (
          <p className="text-xs text-muted py-4">All approvals are up to date.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {pendingTickets.map((t) => (
              <div key={t.ticket_no} className="p-3.5 rounded-2xl bg-canvas-light dark:bg-canvas-dark border border-amber-500/30 flex items-center justify-between gap-3">
                <div className="min-w-0 cursor-pointer" onClick={() => onOpenTicket(t.ticket_no)}>
                  <div className="font-mono text-xs font-bold text-sage">{t.ticket_no}</div>
                  <div className="text-xs font-medium truncate mt-0.5">{t.summary}</div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => approveTicketMut.mutate(t.ticket_no)}
                    className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-emerald-600 text-white flex items-center gap-1"
                  >
                    <CheckCircle2 className="w-3 h-3" /> Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => rejectTicketMut.mutate(t.ticket_no)}
                    className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-rose-600 text-white flex items-center gap-1"
                  >
                    <XCircle className="w-3 h-3" /> Reject
                  </button>
                </div>
              </div>
            ))}

            {draftPOs.slice(0, 4).map((p) => (
              <div key={p.id} className="p-3.5 rounded-2xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <ShoppingCart className="w-3.5 h-3.5 text-sage" />
                    <span className="font-mono text-xs font-bold">{p.po_number}</span>
                  </div>
                  <div className="text-xs text-muted truncate mt-0.5">{p.supplier_name} · ₹{Number(p.total_amount || 0).toLocaleString()}</div>
                </div>
                <button
                  type="button"
                  onClick={() => approvePOMut.mutate(p.id)}
                  className="px-3 py-1 rounded-full text-[11px] font-semibold bg-emerald-600 text-white shrink-0"
                >
                  Approve PO
                </button>
              </div>
            ))}

            {submittedCCs.slice(0, 4).map((c) => (
              <div key={c.id} className="p-3.5 rounded-2xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <ClipboardCheck className="w-3.5 h-3.5 text-amber-500" />
                    <span className="font-mono text-xs font-bold">{c.count_no}</span>
                  </div>
                  <div className="text-xs text-muted truncate mt-0.5">{c.variance_items || 0} variances</div>
                </div>
                <button
                  type="button"
                  onClick={() => approveCCMut.mutate(c.id)}
                  className="px-3 py-1 rounded-full text-[11px] font-semibold bg-emerald-600 text-white shrink-0"
                >
                  Approve Count
                </button>
              </div>
            ))}

            {reviewCustomers.slice(0, 4).map((c) => (
              <div key={`cust-${c.id}`} className="p-3.5 rounded-2xl bg-canvas-light dark:bg-canvas-dark border border-sage/30 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-sage/15 text-sage">Auto-created</span>
                    <span className="text-xs font-bold truncate">{c.name}</span>
                  </div>
                  <div className="text-[11px] text-muted truncate mt-0.5">
                    {c.gstin || 'Missing GSTIN'} · {c.city}, {c.state} · {c.payment_terms || 'Advance'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => confirmCustomerMut.mutate(c.id)}
                  className="px-3 py-1 rounded-full text-[11px] font-semibold bg-emerald-600 text-white shrink-0"
                >
                  Confirm
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Live Storekeeper Activity Feed */}
      <ActivityFeed
        title="Live Storekeeper Activity"
        subtitle="Real-time warehouse tickets & approvals"
        showFilters={true}
        defaultRoleFilter="storekeeper"
        limit={25}
        onOpenTicket={onOpenTicket}
      />

      {/* Low-stock Reorders & Supplier Performance */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-500" />
              Low-Stock &amp; Reorder Suggestions
            </h3>
            <button type="button" onClick={() => onNavigateTab('inventory')} className="text-xs text-sage hover:underline font-medium">
              View All
            </button>
          </div>
          {reorders.length === 0 ? (
            <p className="text-xs text-muted py-4">All SKUs are above reorder thresholds.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {reorders.slice(0, 6).map((r) => (
                <div key={r.id} className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark flex items-center justify-between text-xs">
                  <div className="min-w-0">
                    <span className="font-mono font-bold">{r.sku}</span>
                    <span className="text-muted ml-2 truncate">{r.name}</span>
                  </div>
                  <span className="font-mono font-semibold text-rose-500 shrink-0">
                    {r.quantity} / {r.reorder_level}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <Truck className="w-4 h-4 text-sage" />
              Supplier Performance
            </h3>
            <button type="button" onClick={() => onNavigateTab('suppliers')} className="text-xs text-sage hover:underline font-medium">
              Directory
            </button>
          </div>
          <div className="space-y-2 max-h-56 overflow-y-auto">
            {suppliers.slice(0, 6).map((s) => (
              <div key={s.id} className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark flex items-center justify-between text-xs">
                <div className="min-w-0">
                  <div className="font-semibold truncate">{s.name}</div>
                  <div className="text-[11px] text-muted">{s.lead_time_days}d lead time · {s.open_po_count} open POs</div>
                </div>
                <span className="font-mono font-bold text-emerald-500 shrink-0">
                  ★ {Number(s.rating || 4.5).toFixed(1)}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
