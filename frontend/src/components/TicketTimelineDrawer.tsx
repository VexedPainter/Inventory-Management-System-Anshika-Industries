import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { X, Link2, CheckCircle2, XCircle, Clock, Copy, Check, ExternalLink } from 'lucide-react';
import { apiFetch } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { ActivityTicket } from './ActivityFeed';

interface TicketTimelineDrawerProps {
  ticketNo: string | null;
  onClose: () => void;
  onNavigateTab?: (tab: any) => void;
}

interface ChainResponse {
  ticket: ActivityTicket;
  chain: ActivityTicket[];
}

export const TicketTimelineDrawer: React.FC<TicketTimelineDrawerProps> = ({
  ticketNo,
  onClose,
  onNavigateTab,
}) => {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [copied, setCopied] = useState<string | null>(null);
  const canApprove = user?.role === 'manager' || user?.role === 'admin';

  const { data, isLoading, error } = useQuery<ChainResponse>({
    queryKey: ['activity-chain', ticketNo],
    queryFn: () => apiFetch(`/api/activity/${encodeURIComponent(ticketNo!)}`),
    enabled: Boolean(ticketNo),
  });

  const approveMut = useMutation({
    mutationFn: (tNo: string) =>
      apiFetch(`/api/activity/${encodeURIComponent(tNo)}/approve`, { method: 'POST', body: {} }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['activity-chain', ticketNo] });
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
  });

  const rejectMut = useMutation({
    mutationFn: (tNo: string) =>
      apiFetch(`/api/activity/${encodeURIComponent(tNo)}/reject`, {
        method: 'POST',
        body: { reason: 'Rejected via ticket timeline' },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['activity-chain', ticketNo] });
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
    },
  });

  if (!ticketNo) return null;

  const handleCopy = (val: string) => {
    if (typeof navigator !== 'undefined' && navigator.clipboard) {
      navigator.clipboard.writeText(val).catch(() => {});
    }
    setCopied(val);
    setTimeout(() => setCopied(null), 1500);
  };

  const getTabForEntity = (entityType: string): string | null => {
    switch (entityType) {
      case 'PO':
      case 'CHALLAN':
        return 'procurement';
      case 'SALES_ORDER':
      case 'INVOICE':
        return 'sales';
      case 'ITEM':
      case 'CYCLE_COUNT':
        return 'inventory';
      case 'CUSTOMER':
        return user?.role === 'storekeeper' ? null : 'customers';
      case 'USER':
        return user?.role === 'admin' ? 'users' : null;
      default:
        return null;
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/40 backdrop-blur-xs"
      onClick={onClose}
      role="dialog"
      aria-label="Ticket Timeline Drawer"
    >
      <div
        className="w-full max-w-lg bg-card-light dark:bg-card-dark h-full shadow-2xl border-l border-hairline-light dark:border-hairline-dark flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="p-5 border-b border-hairline-light dark:border-hairline-dark flex items-center justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Link2 className="w-4 h-4 text-sage" />
              <h2 className="text-base font-bold font-mono text-ink-light dark:text-ink-dark">
                {ticketNo}
              </h2>
              <button
                type="button"
                onClick={() => handleCopy(ticketNo)}
                className="p-1 rounded-md hover:bg-black/10 dark:hover:bg-white/10 text-muted"
                title="Copy ticket ID"
              >
                {copied === ticketNo ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              </button>
            </div>
            <p className="text-xs text-muted mt-0.5">Linked Ticket Chain &amp; Approval Trail</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close ticket drawer"
            className="p-2 rounded-full hover:bg-black/5 dark:hover:bg-white/5 text-muted"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {isLoading && (
            <div className="space-y-3">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-20 rounded-2xl bg-black/5 dark:bg-white/5 animate-pulse" />
              ))}
            </div>
          )}

          {error && (
            <div className="p-4 rounded-2xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-600 dark:text-rose-300">
              {(error as Error).message || 'Could not load ticket chain.'}
            </div>
          )}

          {data && data.chain && (
            <div className="relative pl-5 space-y-4 before:absolute before:left-2 before:top-2 before:bottom-2 before:w-0.5 before:bg-hairline-light dark:before:bg-hairline-dark">
              {data.chain.map((step) => {
                const isTarget = step.ticket_no === ticketNo;
                const navTab = getTabForEntity(step.entity_type);

                return (
                  <div
                    key={step.ticket_no}
                    className={`relative p-4 rounded-2xl border transition-colors ${
                      isTarget
                        ? 'bg-sage/10 border-sage/40'
                        : 'bg-canvas-light dark:bg-canvas-dark border-hairline-light dark:border-hairline-dark'
                    }`}
                  >
                    <span
                      className={`absolute -left-[17px] top-5 w-3 h-3 rounded-full border-2 border-card-light dark:border-card-dark ${
                        step.status === 'REJECTED'
                          ? 'bg-rose-500'
                          : step.status === 'PENDING_APPROVAL'
                          ? 'bg-amber-500'
                          : 'bg-emerald-500'
                      }`}
                    />
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-bold text-ink-light dark:text-ink-dark">
                          {step.ticket_no}
                        </span>
                        <span className="text-[10px] uppercase font-semibold px-2 py-0.5 rounded-full bg-black/5 dark:bg-white/10 text-muted">
                          {step.actor_role} · {step.actor_username}
                        </span>
                      </div>
                      <span
                        className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                          step.status === 'REJECTED'
                            ? 'bg-rose-500/15 text-rose-600 dark:text-rose-300'
                            : step.status === 'PENDING_APPROVAL'
                            ? 'bg-amber-500/15 text-amber-600 dark:text-amber-300'
                            : 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300'
                        }`}
                      >
                        {step.status}
                      </span>
                    </div>

                    <p className="text-xs font-medium text-ink-light dark:text-ink-dark mt-2">
                      {step.summary}
                    </p>

                    <div className="flex flex-wrap items-center justify-between gap-2 mt-2 text-[11px] text-muted">
                      <span className="flex items-center gap-1">
                        <Clock className="w-3 h-3" /> {step.created_at}
                      </span>
                      {step.entity_ref && (
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono bg-black/5 dark:bg-white/5 px-2 py-0.5 rounded">
                            {step.entity_type}: {step.entity_ref}
                          </span>
                          {navTab && onNavigateTab && (
                            <button
                              type="button"
                              onClick={() => {
                                onNavigateTab(navTab);
                                onClose();
                              }}
                              className="text-sage hover:underline flex items-center gap-0.5 font-medium"
                            >
                              Open <ExternalLink className="w-3 h-3" />
                            </button>
                          )}
                        </div>
                      )}
                    </div>

                    {step.approver_username && (
                      <p className="text-[11px] text-muted mt-1">
                        Decision by <span className="font-semibold">{step.approver_username}</span> at {step.approved_at}
                      </p>
                    )}

                    {canApprove && step.status === 'PENDING_APPROVAL' && (
                      <div className="flex items-center gap-2 mt-3 pt-2 border-t border-hairline-light dark:border-hairline-dark">
                        <button
                          type="button"
                          disabled={approveMut.isPending}
                          onClick={() => approveMut.mutate(step.ticket_no)}
                          className="px-3 py-1.5 rounded-full text-xs font-semibold bg-emerald-600 text-white hover:bg-emerald-500 flex items-center gap-1"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                        </button>
                        <button
                          type="button"
                          disabled={rejectMut.isPending}
                          onClick={() => rejectMut.mutate(step.ticket_no)}
                          className="px-3 py-1.5 rounded-full text-xs font-semibold bg-rose-600 text-white hover:bg-rose-500 flex items-center gap-1"
                        >
                          <XCircle className="w-3.5 h-3.5" /> Reject
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
