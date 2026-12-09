import React from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ShieldAlert,
  Users,
  Database,
  Sparkles,
  Activity,
  Plus,
} from 'lucide-react';
import { apiFetch } from '../api/client';
import { ActivityFeed } from '../components/ActivityFeed';

interface ControlRoomViewProps {
  onNavigateTab: (tab: any) => void;
  onOpenTicket: (ticketNo: string) => void;
}

export const ControlRoomView: React.FC<ControlRoomViewProps> = ({
  onNavigateTab,
  onOpenTicket,
}) => {
  const queryClient = useQueryClient();

  const { data: health } = useQuery<any>({
    queryKey: ['admin-health'],
    queryFn: () => apiFetch('/api/health'),
  });

  const { data: security } = useQuery<any>({
    queryKey: ['admin-security'],
    queryFn: () => apiFetch('/api/security/overview'),
  });

  const { data: users = [] } = useQuery<any[]>({
    queryKey: ['admin-users'],
    queryFn: async () => {
      const res = await apiFetch('/api/users');
      return Array.isArray(res) ? res : [];
    },
  });

  const { data: backups = [] } = useQuery<any[]>({
    queryKey: ['admin-backups'],
    queryFn: async () => {
      const res = await apiFetch('/api/backup/list');
      return Array.isArray(res) ? res : res?.backups || [];
    },
  });

  const { data: aiUsage } = useQuery<any>({
    queryKey: ['admin-ai-usage'],
    queryFn: () => apiFetch('/api/ai/usage'),
  });

  const createBackupMut = useMutation({
    mutationFn: () => apiFetch('/api/backup/create', { method: 'POST', body: { tag: 'control-room' } }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-backups'] });
      queryClient.invalidateQueries({ queryKey: ['activity-tickets'] });
    },
  });

  return (
    <div className="space-y-6" data-testid="control-room">
      {/* Top Admin Telemetry Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>System Health</span>
            <Activity className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="text-xl font-bold mt-1 text-emerald-500 uppercase">
            {typeof health?.status === 'string' ? health.status : 'healthy'}
          </div>
          <div className="text-[11px] text-muted mt-1">
            DB: {typeof health?.database === 'object' ? (health.database?.status || 'connected') : (health?.database || 'connected')} · v{typeof health?.version === 'string' ? health.version : '7.0'}
          </div>
        </div>

        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>Security &amp; Lockouts</span>
            <ShieldAlert className="w-4 h-4 text-rose-500" />
          </div>
          <div className="text-xl font-bold mt-1 font-mono">
            {Number(security?.locked_count || 0)} locked
          </div>
          <div className="text-[11px] text-muted mt-1">
            {(security?.recent_failed_logins || []).length} failed login events
          </div>
        </div>

        <div
          onClick={() => onNavigateTab('users')}
          className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento cursor-pointer hover:border-sage/40"
        >
          <div className="flex items-center justify-between text-xs text-muted">
            <span>User Accounts</span>
            <Users className="w-4 h-4 text-sage" />
          </div>
          <div className="text-xl font-bold mt-1 font-mono">{users.length}</div>
          <div className="text-[11px] text-muted mt-1">Manage roles &amp; access →</div>
        </div>

        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>AI Usage</span>
            <Sparkles className="w-4 h-4 text-violet-500" />
          </div>
          <div className="text-xl font-bold mt-1 font-mono">
            {Number(aiUsage?.total_requests || 0)} reqs
          </div>
          <div className="text-[11px] text-muted mt-1">
            {Number(aiUsage?.total_tokens || 0).toLocaleString()} tokens used
          </div>
        </div>
      </div>

      {/* Company-Wide Activity Timeline of All Roles */}
      <ActivityFeed
        title="Company-Wide Activity Timeline"
        subtitle="All Storekeeper, Manager & Admin tickets, approvals & chains"
        showFilters={true}
        defaultRoleFilter="all"
        limit={40}
        onOpenTicket={onOpenTicket}
      />

      {/* Security & Backups Panels */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-rose-500" />
              Security Events &amp; Failed Logins
            </h3>
            <button type="button" onClick={() => onNavigateTab('audit')} className="text-xs text-sage hover:underline">
              Full Audit
            </button>
          </div>
          {(security?.recent_failed_logins || []).length === 0 ? (
            <p className="text-xs text-muted py-4">No recent failed login attempts.</p>
          ) : (
            <div className="space-y-2 max-h-48 overflow-y-auto">
              {(security?.recent_failed_logins || []).slice(0, 6).map((e: any) => (
                <div key={e.id} className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark text-xs flex justify-between gap-2">
                  <span className="truncate">{e.details || e.action}</span>
                  <span className="text-muted shrink-0 font-mono">{e.timestamp}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center gap-2">
              <Database className="w-4 h-4 text-sage" />
              Database Backups ({backups.length})
            </h3>
            <button
              type="button"
              disabled={createBackupMut.isPending}
              onClick={() => createBackupMut.mutate()}
              className="px-3 py-1 rounded-full text-xs font-semibold bg-sage text-white flex items-center gap-1"
            >
              <Plus className="w-3.5 h-3.5" />
              {createBackupMut.isPending ? 'Creating…' : 'Create Backup'}
            </button>
          </div>
          {backups.length === 0 ? (
            <p className="text-xs text-muted py-4">No backups created yet.</p>
          ) : (
            <div className="space-y-2 max-h-48 overflow-y-auto">
              {backups.slice(0, 5).map((b: any, idx: number) => (
                <div key={b.filename || idx} className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark text-xs flex justify-between gap-2">
                  <span className="font-mono truncate">{b.filename || String(b)}</span>
                  {b.size_kb !== undefined && <span className="text-muted shrink-0">{b.size_kb} KB</span>}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
