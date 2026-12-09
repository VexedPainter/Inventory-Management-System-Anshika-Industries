import React, { useState, useRef, useEffect } from 'react';
import { Info, X } from 'lucide-react';
import { GLOSSARY_MAP } from '../data/glossary';

interface InfoPopoverProps {
  termKey: string;
  settings?: Record<string, any>;
  className?: string;
}

export const InfoPopover: React.FC<InfoPopoverProps> = ({ termKey, settings, className = '' }) => {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLSpanElement>(null);
  const entry = GLOSSARY_MAP[termKey];

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [open]);

  if (!entry) return null;

  return (
    <span ref={wrapRef} className={`relative inline-flex items-center ${className}`}>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((prev) => !prev);
        }}
        aria-label={`Info: ${entry.term}`}
        title={`Explain ${entry.term}`}
        className="p-0.5 rounded-full text-muted hover:text-sage hover:bg-sage/10 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
      >
        <Info className="w-3.5 h-3.5" />
      </button>

      {open && (
        <div
          role="tooltip"
          onClick={(e) => e.stopPropagation()}
          className="absolute left-0 top-6 z-50 w-72 sm:w-80 p-3.5 rounded-2xl bg-card-light dark:bg-card-dark border border-hairline-light dark:border-hairline-dark shadow-2xl text-left text-xs space-y-2"
        >
          <div className="flex items-start justify-between gap-2">
            <span className="font-bold text-ink-light dark:text-ink-dark">{entry.term}</span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="text-muted hover:text-ink-light"
              aria-label="Close info"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          <p className="text-ink-light/90 dark:text-ink-dark/90 leading-relaxed">{entry.definition}</p>
          <div className="p-2 rounded-xl bg-canvas-light dark:bg-canvas-dark border border-hairline-light dark:border-hairline-dark font-mono text-[11px] text-sage">
            {entry.formula(settings)}
          </div>
          <div className="text-[11px] text-muted">
            <strong>Data source:</strong> {entry.source}
          </div>
          <div className="text-[11px] text-muted italic">
            <strong>Example:</strong> {entry.example}
          </div>
        </div>
      )}
    </span>
  );
};
