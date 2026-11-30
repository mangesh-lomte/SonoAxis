import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { FileText, Loader2, Search, Users, X } from 'lucide-react';
import { api } from '../services/api';
import type { Patient, ReportListItem } from '../types';

interface GlobalSearchProps {
  mobileOpen: boolean;
  onOpenMobile: () => void;
  onCloseMobile: () => void;
  returnFocusRef?: React.RefObject<HTMLButtonElement | null>;
}

type SearchResultEntry =
  | { kind: 'patient'; item: Patient }
  | { kind: 'report'; item: ReportListItem };

const MIN_QUERY_LENGTH = 2;
const DEBOUNCE_MS = 250;
const MAX_RESULTS_PER_GROUP = 6;
const PLACEHOLDER = 'Search patients, reports, studies...';

const formatReportStatus = (status: ReportListItem['status']): string =>
  status === 'REVIEWED' ? 'Reviewed' : 'Draft';

export const GlobalSearch: React.FC<GlobalSearchProps> = ({
  mobileOpen,
  onOpenMobile,
  onCloseMobile,
  returnFocusRef,
}) => {
  const navigate = useNavigate();
  const location = useLocation();

  const [query, setQuery] = useState('');
  const [patients, setPatients] = useState<Patient[]>([]);
  const [reports, setReports] = useState<ReportListItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [desktopOpen, setDesktopOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [hasSearched, setHasSearched] = useState(false);

  const desktopContainerRef = useRef<HTMLDivElement>(null);
  const desktopInputRef = useRef<HTMLInputElement>(null);
  const mobileInputRef = useRef<HTMLInputElement>(null);
  const requestSeqRef = useRef(0);

  const trimmedQuery = query.trim();

  const flattenedResults = useMemo<SearchResultEntry[]>(
    () => [
      ...patients.map((item): SearchResultEntry => ({ kind: 'patient', item })),
      ...reports.map((item): SearchResultEntry => ({ kind: 'report', item })),
    ],
    [patients, reports]
  );

  const closeSearch = useCallback(
    (restoreMobileFocus = false) => {
      setDesktopOpen(false);
      if (mobileOpen) {
        onCloseMobile();
        if (restoreMobileFocus) {
          requestAnimationFrame(() => returnFocusRef?.current?.focus());
        }
      }
    },
    [mobileOpen, onCloseMobile, returnFocusRef]
  );

  // Close panels cleanly when route changes
  useEffect(() => {
    setDesktopOpen(false);
    if (mobileOpen) {
      onCloseMobile();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname, location.search]);

  // Autofocus mobile input and lock body scroll while mobile search sheet is open
  useEffect(() => {
    if (!mobileOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const focusTimer = window.setTimeout(() => {
      mobileInputRef.current?.focus();
    }, 20);
    return () => {
      window.clearTimeout(focusTimer);
      document.body.style.overflow = prevOverflow;
    };
  }, [mobileOpen]);

  // Global keyboard shortcuts: Ctrl/Cmd+K to focus/open search, Escape to close
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (window.innerWidth >= 1024) {
          desktopInputRef.current?.focus();
          desktopInputRef.current?.select();
          if (query.trim().length > 0) setDesktopOpen(true);
        } else {
          onOpenMobile();
        }
        return;
      }

      if (e.key === 'Escape' && (desktopOpen || mobileOpen)) {
        e.preventDefault();
        closeSearch(true);
        desktopInputRef.current?.blur();
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [closeSearch, desktopOpen, mobileOpen, onOpenMobile, query]);

  // Close desktop dropdown when clicking outside
  useEffect(() => {
    if (!desktopOpen) return;
    const handlePointerDown = (e: MouseEvent) => {
      if (
        desktopContainerRef.current &&
        !desktopContainerRef.current.contains(e.target as Node)
      ) {
        setDesktopOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    return () => document.removeEventListener('mousedown', handlePointerDown);
  }, [desktopOpen]);

  // Debounced search against existing /api/patients and /api/reports endpoints
  useEffect(() => {
    if (trimmedQuery.length < MIN_QUERY_LENGTH) {
      requestSeqRef.current += 1;
      setPatients([]);
      setReports([]);
      setLoading(false);
      setError(null);
      setHasSearched(false);
      setActiveIndex(-1);
      return;
    }

    let cancelled = false;
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);

    const timer = window.setTimeout(async () => {
      try {
        const needle = trimmedQuery.toLowerCase();
        const [patientRows, recentReports] = await Promise.all([
          api.getPatients(trimmedQuery),
          api.getReports(),
        ]);

        // If backend reports list hit default limit (50), also query backend by number/patient
        let combinedReports = recentReports;
        if (recentReports.length >= 50) {
          const queriedReports = await api.getReports({ query: trimmedQuery });
          const seen = new Set(recentReports.map((r) => r.id));
          combinedReports = [
            ...recentReports,
            ...queriedReports.filter((r) => !seen.has(r.id)),
          ];
        }

        if (cancelled || seq !== requestSeqRef.current) return;

        const filteredPatients = patientRows
          .filter((p) => {
            const name = (p.full_name || '').toLowerCase();
            const pid = (p.patient_id || '').toLowerCase();
            return name.includes(needle) || pid.includes(needle);
          })
          .slice(0, MAX_RESULTS_PER_GROUP);

        const filteredReports = combinedReports
          .filter((r) => {
            const num = (r.report_number || '').toLowerCase();
            const pName = (r.patient_name || '').toLowerCase();
            const tplName = (r.template_name || '').toLowerCase();
            return num.includes(needle) || pName.includes(needle) || tplName.includes(needle);
          })
          .slice(0, MAX_RESULTS_PER_GROUP);

        setPatients(filteredPatients);
        setReports(filteredReports);
        setHasSearched(true);
        setActiveIndex(filteredPatients.length + filteredReports.length > 0 ? 0 : -1);
      } catch (err: any) {
        if (cancelled || seq !== requestSeqRef.current) return;
        setPatients([]);
        setReports([]);
        setHasSearched(true);
        setError(err?.message || 'Unable to complete search');
        setActiveIndex(-1);
      } finally {
        if (!cancelled && seq === requestSeqRef.current) {
          setLoading(false);
        }
      }
    }, DEBOUNCE_MS);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [trimmedQuery]);

  const handleSelectEntry = (entry: SearchResultEntry) => {
    closeSearch(false);
    setQuery('');
    if (entry.kind === 'patient') {
      navigate(`/patients?query=${encodeURIComponent(entry.item.patient_id)}`);
    } else {
      navigate(`/reports/${entry.item.id}`);
    }
  };

  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    const total = flattenedResults.length;
    if (e.key === 'ArrowDown' && total > 0) {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % total);
    } else if (e.key === 'ArrowUp' && total > 0) {
      e.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? total - 1 : prev - 1));
    } else if (e.key === 'Enter' && total > 0) {
      e.preventDefault();
      const chosen = flattenedResults[activeIndex >= 0 ? activeIndex : 0];
      if (chosen) handleSelectEntry(chosen);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      closeSearch(true);
      if (!mobileOpen) desktopInputRef.current?.blur();
    }
  };

  const renderResultsBody = (isMobile: boolean) => {
    if (trimmedQuery.length === 0) {
      return isMobile ? (
        <div className="px-4 py-6 text-center text-xs text-slate-500">
          Search by patient name, patient ID, report number, or study protocol.
        </div>
      ) : null;
    }

    if (trimmedQuery.length < MIN_QUERY_LENGTH) {
      return (
        <div className="px-4 py-4 text-xs text-slate-500 text-center">
          Type at least {MIN_QUERY_LENGTH} characters to search.
        </div>
      );
    }

    if (loading) {
      return (
        <div className="px-4 py-6 flex items-center justify-center gap-2 text-xs text-slate-500">
          <Loader2 className="w-4 h-4 animate-spin text-teal-600" />
          <span>Searching patients and reports...</span>
        </div>
      );
    }

    if (error) {
      return (
        <div className="px-4 py-5 text-center text-xs text-red-600">{error}</div>
      );
    }

    if (hasSearched && patients.length === 0 && reports.length === 0) {
      return (
        <div className="px-4 py-6 text-center text-xs font-medium text-slate-500">
          No patients or reports found
        </div>
      );
    }

    let runningIdx = 0;

    return (
      <div className="divide-y divide-slate-100">
        {patients.length > 0 && (
          <div>
            <div className="px-3 py-1.5 bg-slate-50 border-b border-slate-100 text-[10px] font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <Users className="w-3 h-3 text-slate-400" />
              <span>PATIENTS</span>
            </div>
            <ul role="listbox" aria-label="Matching patients" className="divide-y divide-slate-100">
              {patients.map((p) => {
                const idx = runningIdx++;
                const isActive = idx === activeIndex;
                return (
                  <li key={p.id}>
                    <button
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => handleSelectEntry({ kind: 'patient', item: p })}
                      className={`w-full text-left px-3 flex items-center justify-between gap-2 transition cursor-pointer ${
                        isMobile ? 'min-h-[48px] py-2.5' : 'py-2'
                      } ${isActive ? 'bg-teal-50/80' : 'hover:bg-slate-50'}`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-xs font-semibold text-slate-900 truncate">
                          {p.full_name}
                        </div>
                        <div className="text-[11px] text-slate-500 font-mono truncate">
                          Patient ID: {p.patient_id}
                        </div>
                      </div>
                      <span className="text-[10px] font-semibold text-teal-700 shrink-0">
                        Open
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {reports.length > 0 && (
          <div>
            <div className="px-3 py-1.5 bg-slate-50 border-b border-slate-100 text-[10px] font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <FileText className="w-3 h-3 text-slate-400" />
              <span>REPORTS / STUDIES</span>
            </div>
            <ul role="listbox" aria-label="Matching reports" className="divide-y divide-slate-100">
              {reports.map((r) => {
                const idx = runningIdx++;
                const isActive = idx === activeIndex;
                const badgeClass =
                  r.status === 'REVIEWED'
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : 'bg-amber-50 text-amber-700 border-amber-200';
                return (
                  <li key={r.id}>
                    <button
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => handleSelectEntry({ kind: 'report', item: r })}
                      className={`w-full text-left px-3 flex items-start justify-between gap-2 transition cursor-pointer ${
                        isMobile ? 'min-h-[52px] py-2.5' : 'py-2'
                      } ${isActive ? 'bg-teal-50/80' : 'hover:bg-slate-50'}`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-xs font-mono font-bold text-slate-900 truncate">
                          {r.report_number}
                        </div>
                        <div className="text-[11px] text-slate-600 truncate">
                          {(r.patient_name || 'Unlinked Patient')} · {(r.template_name || r.template_id)} · {formatReportStatus(r.status)}
                        </div>
                      </div>
                      <span
                        className={`text-[10px] font-bold px-1.5 py-0.5 rounded border uppercase tracking-wide shrink-0 mt-0.5 ${badgeClass}`}
                      >
                        {r.status}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    );
  };

  return (
    <>
      {/* DESKTOP HEADER SEARCH FIELD */}
      <div ref={desktopContainerRef} className="hidden lg:block relative w-56 xl:w-80">
        <div className="relative flex items-center">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 pointer-events-none" />
          <input
            ref={desktopInputRef}
            type="text"
            value={query}
            onFocus={() => {
              if (trimmedQuery.length > 0) setDesktopOpen(true);
            }}
            onChange={(e) => {
              const next = e.target.value;
              setQuery(next);
              setDesktopOpen(next.trim().length > 0);
            }}
            onKeyDown={handleInputKeyDown}
            placeholder={PLACEHOLDER}
            aria-label="Global search for patients, reports, and studies"
            aria-expanded={desktopOpen && trimmedQuery.length > 0}
            className="w-full h-8 pl-8 pr-14 bg-slate-50 hover:bg-white focus:bg-white border border-slate-200 focus:border-teal-500 rounded-md text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-teal-500/15 transition"
          />
          {query ? (
            <button
              type="button"
              onClick={() => {
                setQuery('');
                setDesktopOpen(false);
                desktopInputRef.current?.focus();
              }}
              aria-label="Clear search query"
              className="absolute right-2 p-0.5 text-slate-400 hover:text-slate-600 rounded cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          ) : (
            <kbd className="hidden xl:inline-flex items-center px-1.5 py-0.5 text-[10px] font-mono text-slate-400 bg-white border border-slate-200 rounded absolute right-2 pointer-events-none">
              Ctrl K
            </kbd>
          )}
        </div>

        {desktopOpen && trimmedQuery.length > 0 && (
          <div
            role="region"
            aria-label="Search results"
            className="absolute right-0 top-full mt-1.5 w-88 xl:w-96 max-w-[calc(100vw-2rem)] bg-white border border-slate-200 rounded-lg shadow-lg overflow-hidden z-40"
          >
            <div className="max-h-[70vh] overflow-y-auto">{renderResultsBody(false)}</div>
          </div>
        )}
      </div>

      {/* MOBILE / TABLET SEARCH SHEET OVERLAY */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 lg:hidden bg-slate-950/50 flex flex-col items-center p-2.5 sm:p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeSearch(true);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Search patients, reports, and studies"
            className="w-full max-w-2xl bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden flex flex-col max-h-[82dvh]"
          >
            <div className="p-2.5 sm:p-3 border-b border-slate-200 flex items-center gap-2 shrink-0 bg-white">
              <div className="relative flex-1 min-w-0 flex items-center">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 pointer-events-none" />
                <input
                  ref={mobileInputRef}
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={handleInputKeyDown}
                  placeholder={PLACEHOLDER}
                  aria-label="Search patients, reports, and studies"
                  className="w-full h-11 pl-9 pr-9 bg-slate-50 focus:bg-white border border-slate-200 focus:border-teal-500 rounded-lg text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-teal-500/15"
                />
                {query && (
                  <button
                    type="button"
                    onClick={() => {
                      setQuery('');
                      mobileInputRef.current?.focus();
                    }}
                    aria-label="Clear search query"
                    className="absolute right-2 w-8 h-8 flex items-center justify-center text-slate-400 hover:text-slate-600 rounded-md cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>
              <button
                type="button"
                onClick={() => closeSearch(true)}
                aria-label="Close search"
                className="w-11 h-11 flex items-center justify-center rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-100 shrink-0 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto overscroll-contain">
              {renderResultsBody(true)}
            </div>
          </div>
        </div>
      )}
    </>
  );
};
