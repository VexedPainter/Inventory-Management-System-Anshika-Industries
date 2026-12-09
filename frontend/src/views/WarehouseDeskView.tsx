import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ArrowDownToLine,
  ArrowUpFromLine,
  QrCode,
  FileScan,
  ClipboardCheck,
  PackageCheck,
  Truck,
  X,
} from 'lucide-react';
import { apiFetch } from '../api/client';
import { ActivityFeed } from '../components/ActivityFeed';

interface WarehouseDeskViewProps {
  onNavigateTab: (tab: any) => void;
  onOpenTicket: (ticketNo: string) => void;
}

export const WarehouseDeskView: React.FC<WarehouseDeskViewProps> = ({
  onNavigateTab,
  onOpenTicket,
}) => {
  const queryClient = useQueryClient();
  const [quickModal, setQuickModal] = useState<'in' | 'out' | 'qr' | null>(null);
  const [skuInput, setSkuInput] = useState('');
  const [qtyInput, setQtyInput] = useState('10');
  const [refInput, setRefInput] = useState('');
  const [feedback, setFeedback] = useState<string | null>(null);

  const { data: pos = [] } = useQuery<any[]>({
    queryKey: ['warehouse-pos'],
    queryFn: async () => {
      const res = await apiFetch('/api/procurement');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: salesOrders = [] } = useQuery<any[]>({
    queryKey: ['warehouse-dispatches'],
    queryFn: async () => {
      const res = await apiFetch('/api/sales/orders');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: cycleCounts = [] } = useQuery<any[]>({
    queryKey: ['warehouse-cycle-counts'],
    queryFn: async () => {
      const res = await apiFetch('/api/cycle-counts');
      return Array.isArray(res) ? res : [];
    },
  });

  const stockMoveMut = useMutation({
    mutationFn: async (mode: 'in' | 'out') => {
      const endpoint = mode === 'in' ? '/api/stock/in' : '/api/stock/out';
      return apiFetch(endpoint, {
        method: 'POST',
        body: {
          sku: skuInput.trim(),
          quantity: Number(qtyInput) || 1,
          reference: refInput.trim() || (mode === 'in' ? 'GRN-DESK' : 'DISP-DESK'),
        },
      });
    },
    onSuccess: (res) => {
      setFeedback(res?.message || `Ticket ${res?.ticket_no || ''} recorded.`);
      setSkuInput('');
      setRefInput('');
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
    onError: (err: any) => {
      setFeedback(err?.message || 'Operation failed');
    },
  });

  const posToReceive = pos.filter((p) => p.status === 'APPROVED' || p.status === 'PARTIALLY_RECEIVED');
  const pendingDispatches = salesOrders.filter((s) => s.status === 'CONFIRMED' || s.status === 'PARTIALLY_DISPATCHED');
  const activeCycleCounts = cycleCounts.filter((c) => c.status !== 'APPROVED' && c.status !== 'REJECTED');

  return (
    <div className="space-y-6" data-testid="warehouse-desk">
      {/* Big Quick Actions */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <button
          type="button"
          onClick={() => { setFeedback(null); setQuickModal('in'); }}
          className="p-5 rounded-card bg-emerald-600 hover:bg-emerald-500 text-white shadow-bento flex flex-col items-start justify-between gap-3 transition-transform active:scale-[0.98]"
        >
          <ArrowDownToLine className="w-6 h-6" />
          <div className="text-left">
            <div className="text-sm font-bold">Stock In</div>
            <div className="text-xs text-white/80">Record inward receipt</div>
          </div>
        </button>

        <button
          type="button"
          onClick={() => { setFeedback(null); setQuickModal('out'); }}
          className="p-5 rounded-card bg-sky-600 hover:bg-sky-500 text-white shadow-bento flex flex-col items-start justify-between gap-3 transition-transform active:scale-[0.98]"
        >
          <ArrowUpFromLine className="w-6 h-6" />
          <div className="text-left">
            <div className="text-sm font-bold">Stock Out</div>
            <div className="text-xs text-white/80">Issue to welding line</div>
          </div>
        </button>

        <button
          type="button"
          onClick={() => { setFeedback(null); setQuickModal('qr'); }}
          className="p-5 rounded-card bg-card-light dark:bg-card-dark hover:bg-black/5 dark:hover:bg-white/5 border border-hairline-light dark:border-hairline-dark shadow-bento flex flex-col items-start justify-between gap-3 transition-transform active:scale-[0.98]"
        >
          <QrCode className="w-6 h-6 text-sage" />
          <div className="text-left">
            <div className="text-sm font-bold text-ink-light dark:text-ink-dark">Scan QR</div>
            <div className="text-xs text-muted">Lookup SKU or bin</div>
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigateTab('procurement')}
          className="p-5 rounded-card bg-card-light dark:bg-card-dark hover:bg-black/5 dark:hover:bg-white/5 border border-hairline-light dark:border-hairline-dark shadow-bento flex flex-col items-start justify-between gap-3 transition-transform active:scale-[0.98]"
        >
          <FileScan className="w-6 h-6 text-sage" />
          <div className="text-left">
            <div className="text-sm font-bold text-ink-light dark:text-ink-dark">Scan Challan</div>
            <div className="text-xs text-muted">Verify delivery document</div>
          </div>
        </button>
      </div>

      {/* Today's Tasks */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <PackageCheck className="w-4 h-4 text-emerald-500" />
              POs Due for Receipt
            </h3>
            <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-300">
              {posToReceive.length}
            </span>
          </div>
          {posToReceive.length === 0 ? (
            <p className="text-xs text-muted py-4">No approved POs awaiting receipt.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {posToReceive.slice(0, 6).map((p) => (
                <div
                  key={p.id}
                  onClick={() => onNavigateTab('procurement')}
                  className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark flex items-center justify-between cursor-pointer hover:border-sage/40"
                >
                  <div className="min-w-0">
                    <div className="font-mono text-xs font-bold">{p.po_number}</div>
                    <div className="text-[11px] text-muted truncate">{p.supplier_name}</div>
                  </div>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-600 dark:text-sky-300">
                    {p.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <Truck className="w-4 h-4 text-sky-500" />
              Pending Dispatches
            </h3>
            <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-600 dark:text-sky-300">
              {pendingDispatches.length}
            </span>
          </div>
          {pendingDispatches.length === 0 ? (
            <p className="text-xs text-muted py-4">All confirmed orders dispatched.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {pendingDispatches.slice(0, 6).map((s) => (
                <div
                  key={s.id}
                  onClick={() => onNavigateTab('sales')}
                  className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark flex items-center justify-between cursor-pointer hover:border-sage/40"
                >
                  <div className="min-w-0">
                    <div className="font-mono text-xs font-bold">{s.order_no}</div>
                    <div className="text-[11px] text-muted truncate">{s.customer_name}</div>
                  </div>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-300">
                    {s.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <ClipboardCheck className="w-4 h-4 text-amber-500" />
              Cycle Counts Assigned
            </h3>
            <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-300">
              {activeCycleCounts.length}
            </span>
          </div>
          {activeCycleCounts.length === 0 ? (
            <p className="text-xs text-muted py-4">No open cycle counts assigned.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {activeCycleCounts.slice(0, 6).map((c) => (
                <div
                  key={c.id}
                  onClick={() => onNavigateTab('inventory')}
                  className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark flex items-center justify-between cursor-pointer hover:border-sage/40"
                >
                  <div className="min-w-0">
                    <div className="font-mono text-xs font-bold">{c.count_no}</div>
                    <div className="text-[11px] text-muted truncate">{c.target_name || c.type}</div>
                  </div>
                  <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-black/5 dark:bg-white/10">
                    {c.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Recent Own Activity with Ticket IDs */}
      <ActivityFeed
        title="My Recent Activity"
        subtitle="Your stock receipts, dispatches, adjustments & ticket IDs"
        showFilters={false}
        limit={20}
        onOpenTicket={onOpenTicket}
      />

      {/* Quick Action Modal */}
      {quickModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={() => setQuickModal(null)}>
          <div className="bg-card-light dark:bg-card-dark rounded-card p-6 w-full max-w-md border border-hairline-light dark:border-hairline-dark shadow-2xl space-y-4" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold">
                {quickModal === 'in' ? 'Quick Stock In' : quickModal === 'out' ? 'Quick Stock Out' : 'Scan QR / SKU Lookup'}
              </h3>
              <button type="button" onClick={() => setQuickModal(null)} className="p-1 rounded-full hover:bg-black/5 dark:hover:bg-white/5">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <label className="text-xs font-semibold text-muted block mb-1">SKU</label>
                <input
                  type="text"
                  value={skuInput}
                  onChange={(e) => setSkuInput(e.target.value)}
                  placeholder="e.g. MIG-CT-M8-12"
                  className="w-full px-3 py-2 rounded-xl text-sm bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark"
                />
              </div>
              {quickModal !== 'qr' && (
                <>
                  <div>
                    <label className="text-xs font-semibold text-muted block mb-1">Quantity</label>
                    <input
                      type="number"
                      min={1}
                      value={qtyInput}
                      onChange={(e) => setQtyInput(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl text-sm bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-semibold text-muted block mb-1">Reference / Note</label>
                    <input
                      type="text"
                      value={refInput}
                      onChange={(e) => setRefInput(e.target.value)}
                      placeholder={quickModal === 'in' ? 'GRN / Challan no' : 'Line / Job order'}
                      className="w-full px-3 py-2 rounded-xl text-sm bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark"
                    />
                  </div>
                </>
              )}
            </div>

            {feedback && (
              <div className="p-3 rounded-xl bg-sage/10 border border-sage/30 text-xs font-medium">
                {feedback}
              </div>
            )}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setQuickModal(null)}
                className="px-4 py-2 rounded-full text-xs font-semibold border border-hairline-light dark:border-hairline-dark"
              >
                Close
              </button>
              {quickModal === 'qr' ? (
                <button
                  type="button"
                  onClick={() => {
                    setQuickModal(null);
                    onNavigateTab('inventory');
                  }}
                  className="px-4 py-2 rounded-full text-xs font-semibold bg-sage text-white"
                >
                  Open Catalog
                </button>
              ) : (
                <button
                  type="button"
                  disabled={stockMoveMut.isPending || !skuInput.trim()}
                  onClick={() => stockMoveMut.mutate(quickModal)}
                  className="px-4 py-2 rounded-full text-xs font-semibold bg-sage text-white disabled:opacity-50"
                >
                  {stockMoveMut.isPending ? 'Submitting…' : 'Submit'}
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
