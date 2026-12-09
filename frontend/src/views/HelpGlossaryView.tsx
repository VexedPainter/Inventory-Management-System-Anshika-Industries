import React, { useState, useMemo } from 'react';
import { BookOpen, Search, ArrowRight, Workflow } from 'lucide-react';
import { GLOSSARY_ENTRIES } from '../data/glossary';
import { useAuth } from '../context/AuthContext';

const FLOW_STEPS = [
  { step: '1. Stock', desc: 'Items & bins', filter: 'Status' },
  { step: '2. Status', desc: 'OK/LOW/CRIT/OUT/DEAD', filter: 'Status' },
  { step: '3. Auto PO', desc: 'Draft replenishment', filter: 'Reorder' },
  { step: '4. Approval', desc: 'Manager / Auto-approve', filter: 'Auto-Approve' },
  { step: '5. Receive', desc: 'GRN / Challan + SK ticket', filter: 'Ticket' },
  { step: '6. Sell', desc: 'Quote -> SO -> Dispatch', filter: 'Fill Rate' },
  { step: '7. Invoice', desc: 'CGST/SGST or IGST + HSN', filter: 'GST' },
  { step: '8. Payment', desc: 'Ledger & Receivables', filter: 'Receivables' },
  { step: '9. Report', desc: 'GSTR-1, Tally, Analytics', filter: 'WAPE' },
];

export const HelpGlossaryView: React.FC = () => {
  const { user } = useAuth();
  const isStorekeeper = user?.role === 'storekeeper';
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<string>('All');

  const categories = isStorekeeper
    ? ['All', 'Status & Stock', 'Automation & Tickets']
    : ['All', 'Status & Stock', 'Forecasting & Analytics', 'Finance & GST', 'Automation & Tickets', 'AI Copilot'];

  const visibleEntries = useMemo(() => {
    if (!isStorekeeper) return GLOSSARY_ENTRIES;
    return GLOSSARY_ENTRIES.filter((entry) => {
      if (entry.category === 'Finance & GST' || entry.category === 'Forecasting & Analytics' || entry.category === 'AI Copilot') {
        return false;
      }
      const text = `${entry.term} ${entry.definition} ${entry.formula()} ${entry.example}`;
      return !text.includes('₹');
    });
  }, [isStorekeeper]);

  const visibleSteps = useMemo(() => {
    if (!isStorekeeper) return FLOW_STEPS;
    return FLOW_STEPS.filter((s) => !['7. Invoice', '8. Payment', '9. Report'].includes(s.step));
  }, [isStorekeeper]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return visibleEntries.filter((entry) => {
      if (category !== 'All' && entry.category !== category) return false;
      if (!q) return true;
      return (
        entry.term.toLowerCase().includes(q) ||
        entry.definition.toLowerCase().includes(q) ||
        entry.formula().toLowerCase().includes(q) ||
        entry.source.toLowerCase().includes(q) ||
        entry.example.toLowerCase().includes(q)
      );
    });
  }, [query, category, visibleEntries]);

  return (
    <div className="space-y-6" data-testid="help-glossary-view">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-ink-light dark:text-ink-dark flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-sage" />
            Help &amp; Glossary
          </h2>
          <p className="text-xs text-muted mt-0.5">
            Plain-language definitions, formulas, data sources, and end-to-end ERP workflow
          </p>
        </div>
        <span className="text-xs font-mono text-muted">
          {filtered.length} / {visibleEntries.length} terms
        </span>
      </div>

      {/* How the System Works Flow Diagram */}
      <div className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento space-y-3">
        <h3 className="text-sm font-bold flex items-center gap-2">
          <Workflow className="w-4 h-4 text-sage" />
          How the System Works
        </h3>
        <div className="flex flex-wrap items-center gap-2">
          {visibleSteps.map((s, idx) => (
            <React.Fragment key={s.step}>
              <button
                type="button"
                onClick={() => {
                  setCategory('All');
                  setQuery(s.filter);
                }}
                className="px-3 py-2 rounded-2xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark hover:border-sage/50 text-left transition-colors"
              >
                <div className="text-xs font-bold text-ink-light dark:text-ink-dark">{s.step}</div>
                <div className="text-[10px] text-muted">{s.desc}</div>
              </button>
              {idx < visibleSteps.length - 1 && (
                <ArrowRight className="w-3.5 h-3.5 text-sage shrink-0" />
              )}
            </React.Fragment>
          ))}
        </div>
      </div>

      {/* Search & Category Filter */}
      <div className="bg-card-light dark:bg-card-dark rounded-card p-4 border border-hairline-light dark:border-hairline-dark shadow-bento flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="relative flex items-center bg-canvas-light dark:bg-black/20 rounded-pill px-3 py-1.5 border border-hairline-light dark:border-hairline-dark text-xs w-full md:w-80">
          <Search className="w-3.5 h-3.5 text-muted mr-2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search metrics, formulas, GST, tickets…"
            className="bg-transparent text-ink-light dark:text-ink-dark outline-none w-full"
          />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {categories.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategory(cat)}
              className={`px-3 py-1 rounded-full text-xs font-semibold transition-colors ${
                category === cat
                  ? 'bg-ink-light dark:bg-white text-white dark:text-ink-light'
                  : 'bg-black/5 dark:bg-white/10 text-muted hover:text-ink-light'
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {/* Glossary Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {filtered.map((entry) => (
          <div
            key={entry.key}
            className="bg-card-light dark:bg-card-dark rounded-card p-5 border border-hairline-light dark:border-hairline-dark shadow-bento space-y-2.5 text-xs"
          >
            <div className="flex items-start justify-between gap-2">
              <h4 className="text-sm font-bold text-ink-light dark:text-ink-dark">{entry.term}</h4>
              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-sage/15 text-sage shrink-0">
                {entry.category}
              </span>
            </div>
            <p className="text-ink-light/90 dark:text-ink-dark/90 leading-relaxed">{entry.definition}</p>
            <div className="p-2.5 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark font-mono text-[11px] text-sage">
              {entry.formula()}
            </div>
            <div className="text-[11px] text-muted">
              <strong>Data source:</strong> {entry.source}
            </div>
            <div className="text-[11px] text-muted italic">
              <strong>Example:</strong> {entry.example}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
