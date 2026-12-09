import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Copy, Check, Clock, CheckCircle2, XCircle, AlertCircle, Filter, ArrowUpRight } from 'lucide-react';
import { apiFetch } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { InfoPopover } from './InfoPopover';

export interface ActivityTicket {
  id: number;
  ticket_no: string;
  created_at: string;
  actor_username: string;
  actor_role: 'storekeeper' | 'manager' | 'admin' | string;
  action_type: string;
  entity_type: string;
  entity_ref?: string | null;
  summary: string;
  status: 'DONE' | 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED' | string;
  parent_ticket_no?: string | null;
  approver_username?: string | null;
  approved_at?: string | null;
  meta?: Record<string, any> | null;
}

interface ActivityFeedProps {
  title?: string;
  subtitle?: string;
  showFilters?: boolean;
  defaultRoleFilter?: string;
  defaultStatusFilter?: string;
  limit?: number;
  onOpenTicket: (ticketNo: string) => void;
}

const ROLE_BADGE: Record<string, string> = {
  storekeeper: 'bg-sky-500/15 text-sky-600 dark:text-sky-300 border-sky-500/30',
  manager: 'bg-amber-500/15 text-amber-600 dark:text-amber-300 border-amber-500/30',
  admin: 'bg-violet-500/15 text-violet-600 dark:text-violet-300 border-violet-500/30',
};

const ROLE_SHORT: Record<string, string> = {
  storekeeper: 'SK',
  manager: 'MG',
  admin: 'AD',
};

const STATUS_BADGE: Record<string, { cls: string; label: string }> = {
  DONE: { cls: 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300', label: 'DONE' },
  APPROVED: { cls: 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-300', label: 'APPROVED' },
  PENDING_APPROVAL: { cls: 'bg-amber-500/15 text-amber-600 dark:text-amber-300', label: 'PENDING' },
  REJECTED: { cls: 'bg-rose-500/15 text-rose-600 dark:text-rose-300', label: 'REJECTED' },
};

function formatTime(iso: string | undefined): string {
  if (!iso) return '';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + ' · ' + d.toLocaleDateString([], { month: 'short', day: 'numeric' });
  } catch {
    return iso;
  }
}

export const ActivityFeed: React.FC<ActivityFeedProps> = ({
  title = 'Activity Feed',
  subtitle,
  showFilters = false,
  defaultRoleFilter = 'all',
  defaultStatusFilter = 'all',
  limit = 30,
  onOpenTicket,
}) => {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [roleFilter, setRoleFilter] = useState<string>(defaultRoleFilter);
  const [statusFilter, setStatusFilter] = useState<string>(defaultStatusFilter);
  const [userFilter, setUserFilter] = useState<string>('');
  const [copiedTicket, setCopiedTicket] = useState<string | null>(null);

  const canApprove = user?.role === 'manager' || user?.role === 'admin';

  const params = new URLSearchParams();
  params.set('limit', String(limit));
  if (roleFilter !== 'all') params.set('role', roleFilter);
  if (statusFilter !== 'all') params.set('status', statusFilter);
  if (userFilter.trim()) params.set('user', userFilter.trim());

  const { data: tickets = [], isLoading } = useQuery<ActivityTicket[]>({
    queryKey: ['activity-tickets', roleFilter, statusFilter, userFilter, limit],
    queryFn: async () => {
      const res = await apiFetch(`/api/activity?${params.toString()}`);
      return Array.isArray(res) ? res : [];
    },
    refetchInterval: 15000,
  });

  const approveMut = useMutation({
    mutationFn: (ticketNo: string) =>
      apiFetch(`/api/activity/${encodeURIComponent(ticketNo)}/approve`, { method: 'POST', body: {} }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
  });

  const rejectMut = useMutation({
    mutationFn: (ticketNo: string) =>
      apiFetch(`/api/activity/${encodeURIComponent(ticketNo)}/reject`, {
        method: 'POST',
        body: { reason: 'Rejected from Operations Desk' },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
    },
  });

  const handleCopy = (e: React.MouseEvent, ticketNo: string) => {
    e.stopPropagation();
    if (typeof navigator !== 'undefined' && navigator.clipboard) {
      navigator.clipboard.writeText(ticketNo).catch(() => {});
    }
    setCopiedTicket(ticketNo);
    setTimeout(() => setCopiedTicket(prev => (prev === ticketNo ? null : prev)), 1500);
  };

  return (
    <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <h3 className="text-base font-bold text-ink-light dark:text-ink-dark flex items-center gap-2">
            <Clock className="w-4 h-4 text-sage" />
            {title}
            <InfoPopover termKey="ticket_id" />
          </h3>
          {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
        </div>

        {showFilters && (
          <div className="flex flex-wrap items-center gap-2">
            <Filter className="w-3.5 h-3.5 text-muted hidden sm:block" />
            <select
              aria-label="Filter by role"
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              className="text-xs rounded-full px-3 py-1.5 bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark text-ink-light dark:text-ink-dark"
            >
              <option value="all">All Roles</option>
              <option value="storekeeper">Storekeeper</option>
              <option value="manager">Manager</option>
              {user?.role === 'admin' && <option value="admin">Admin</option>}
            </select>
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="text-xs rounded-full px-3 py-1.5 bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark text-ink-light dark:text-ink-dark"
            >
              <option value="all">All Statuses</option>
              <option value="PENDING_APPROVAL">Pending Approval</option>
              <option value="DONE">Done</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
            </select>
            <input
              type="text"
              aria-label="Filter by user"
              placeholder="User..."
              value={userFilter}
              onChange={(e) => setUserFilter(e.target.value)}
              className="text-xs rounded-full px-3 py-1.5 w-28 bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark text-ink-light dark:text-ink-dark"
            />
          </div>
        )}
      </div>

      {isLoading ? (
        <div className="space-y-2.5">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-14 rounded-2xl bg-black/5 dark:bg-white/5 animate-pulse" />
          ))}
        </div>
      ) : tickets.length === 0 ? (
        <div className="py-8 text-center text-xs text-muted">
          No activity tickets match the current filter.
        </div>
      ) : (
        <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
          {tickets.map((t) => {
            const roleBadge = ROLE_BADGE[t.actor_role] || ROLE_BADGE.storekeeper;
            const roleShort = ROLE_SHORT[t.actor_role] || 'SK';
            const statusCfg = STATUS_BADGE[t.status] || STATUS_BADGE.DONE;
            const initials = (t.actor_username || roleShort).slice(0, 2).toUpperCase();

            return (
              <div
                key={t.ticket_no}
                onClick={() => onOpenTicket(t.ticket_no)}
                className="group flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-2xl bg-canvas-light/70 dark:bg-canvas-dark/60 hover:bg-black/5 dark:hover:bg-white/5 border border-hairline-light dark:border-hairline-dark cursor-pointer transition-colors"
              >
                <div className="flex items-start gap-3 min-w-0">
                  <div className="w-8 h-8 rounded-full bg-ink-light/10 dark:bg-ink-dark/10 flex items-center justify-center text-xs font-bold shrink-0">
                    {initials}
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border uppercase ${roleBadge}`}>
                        {t.actor_role}
                      </span>
                      <button
                        type="button"
                        onClick={(e) => { e.stopPropagation(); onOpenTicket(t.ticket_no); }}
                        className="font-mono text-xs font-semibold text-sage hover:underline flex items-center gap-0.5"
                      >
                        {t.ticket_no}
                        <ArrowUpRight className="w-3 h-3" />
                      </button>
                      <button
                        type="button"
                        title="Copy ticket ID"
                        aria-label={`Copy ${t.ticket_no}`}
                        onClick={(e) => handleCopy(e, t.ticket_no)}
                        className="p-1 rounded-md hover:bg-black/10 dark:hover:bg-white/10 text-muted hover:text-ink-light dark:hover:text-ink-dark"
                      >
                        {copiedTicket === t.ticket_no ? (
                          <Check className="w-3 h-3 text-emerald-500" />
                        ) : (
                          <Copy className="w-3 h-3" />
                        )}
                      </button>
                      <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${statusCfg.cls}`}>
                        {statusCfg.label}
                      </span>
                    </div>
                    <p className="text-xs text-ink-light dark:text-ink-dark mt-1 truncate">
                      {t.summary}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0 pl-11 sm:pl-0">
                  {canApprove && t.status === 'PENDING_APPROVAL' && (
                    <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        disabled={approveMut.isPending}
                        onClick={() => approveMut.mutate(t.ticket_no)}
                        className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-emerald-600 text-white hover:bg-emerald-500 flex items-center gap-1"
                      >
                        <CheckCircle2 className="w-3 h-3" /> Approve
                      </button>
                      <button
                        type="button"
                        disabled={rejectMut.isPending}
                        onClick={() => rejectMut.mutate(t.ticket_no)}
                        className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-rose-600 text-white hover:bg-rose-500 flex items-center gap-1"
                      >
                        <XCircle className="w-3 h-3" /> Reject
                      </button>
                    </div>
                  )}
                  <span className="text-[11px] text-muted whitespace-nowrap">
                    {formatTime(t.created_at)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
