import React, { useCallback, useEffect, useMemo, useState } from "react";
import { LogOut, RefreshCw, Search } from "lucide-react";
import { AgentLogSidebar } from "./components/AgentLogSidebar";
import { AuthPage } from "./components/AuthPage";
import { IntakeForm } from "./components/IntakeForm";
import { ItemRegistry } from "./components/ItemRegistry";
import { MatchFeed } from "./components/MatchFeed";
import { VerificationModal } from "./components/VerificationModal";
import {
  ApiError,
  api,
  clearStoredAuthSession,
  getStoredAuthSession,
} from "./services/api";
import type {
  AgentLogEntry,
  ItemCreatePayload,
  MatchPair,
  PublicItem,
  StudentProfile,
} from "./types";

export const App: React.FC = () => {
  const [student, setStudent] = useState<StudentProfile | null>(
    () => getStoredAuthSession()?.student ?? null
  );
  const [authChecking, setAuthChecking] = useState<boolean>(
    () => getStoredAuthSession() !== null
  );

  const [items, setItems] = useState<PublicItem[]>([]);
  const [matches, setMatches] = useState<MatchPair[]>([]);
  const [logs, setLogs] = useState<AgentLogEntry[]>([]);
  const [isOnline, setIsOnline] = useState<boolean>(true);
  const [submitting, setSubmitting] = useState(false);
  const [matchingItemId, setMatchingItemId] = useState<string | null>(null);
  const [verifyingItem, setVerifyingItem] = useState<PublicItem | null>(null);
  const [loadIssue, setLoadIssue] = useState<boolean>(false);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [showDiagnostics, setShowDiagnostics] = useState<boolean>(false);

  const handleLogout = useCallback(() => {
    clearStoredAuthSession();
    setStudent(null);
    setItems([]);
    setMatches([]);
    setLogs([]);
    setVerifyingItem(null);
    setLoadIssue(false);
    setActionNotice(null);
  }, []);

  const loadWorkspace = useCallback(async () => {
    try {
      const [, bootstrap] = await Promise.all([
        api.getHealth(),
        api.getBootstrap(),
      ]);
      setIsOnline(true);
      setItems(bootstrap.items);
      setMatches(bootstrap.matches);
      setLogs(bootstrap.logs);
      setLoadIssue(false);
      setActionNotice(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleLogout();
        return;
      }
      setIsOnline(false);
      setLoadIssue(true);
    }
  }, [handleLogout]);

  useEffect(() => {
    const stored = getStoredAuthSession();
    if (!stored) {
      setAuthChecking(false);
      return;
    }

    let active = true;
    api
      .me()
      .then((profile) => {
        if (!active) return;
        setStudent(profile);
        setAuthChecking(false);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) {
          handleLogout();
        }
        setAuthChecking(false);
      });

    return () => {
      active = false;
    };
  }, [handleLogout]);

  useEffect(() => {
    if (student && !authChecking) {
      void loadWorkspace();
    }
  }, [student, authChecking, loadWorkspace]);

  const itemsById = useMemo(
    () => new Map<string, PublicItem>(items.map((item) => [item.id, item])),
    [items]
  );

  const stats = useMemo(() => {
    const lost = items.filter((i) => i.type === "lost").length;
    const found = items.filter((i) => i.type === "found").length;
    const verified = items.filter(
      (i) => i.status === "verified" || i.status === "recovered"
    ).length;
    return { lost, found, matches: matches.length, verified };
  }, [items, matches]);

  const handleCreateItem = async (payload: ItemCreatePayload) => {
    setSubmitting(true);
    try {
      await api.createItem(payload);
      await loadWorkspace();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleLogout();
        return;
      }
      throw err;
    } finally {
      setSubmitting(false);
    }
  };

  const handleRunMatcher = async (itemId: string) => {
    setMatchingItemId(itemId);
    setActionNotice(null);
    try {
      await api.runMatcher(itemId);
      await loadWorkspace();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleLogout();
        return;
      }
      setActionNotice("Unable to check for matches right now. Please try again shortly.");
    } finally {
      setMatchingItemId(null);
    }
  };

  const handleVerified = async () => {
    await loadWorkspace();
  };

  if (authChecking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm font-medium text-slate-700">
        Loading FindBack Student Portal...
      </div>
    );
  }

  if (!student) {
    return <AuthPage onAuthenticated={(profile) => setStudent(profile)} />;
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-md">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-900 text-emerald-300 shadow-sm">
              <Search className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-slate-900">
                FindBack
              </h1>
              <p className="text-xs text-slate-600">
                Smart Campus Lost &amp; Found &amp; Item Recovery
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="hidden items-center gap-2 lg:flex">
              <span className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1 text-slate-700">
                Lost: <strong className="text-slate-900">{stats.lost}</strong>
              </span>
              <span className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1 text-slate-700">
                Found: <strong className="text-slate-900">{stats.found}</strong>
              </span>
              <span className="rounded-lg border border-indigo-300 bg-indigo-50 px-2.5 py-1 font-medium text-indigo-900">
                Matches: <strong>{stats.matches}</strong>
              </span>
              <span className="rounded-lg border border-emerald-300 bg-emerald-50 px-2.5 py-1 font-medium text-emerald-900">
                Verified: <strong>{stats.verified}</strong>
              </span>
            </div>

            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-semibold ${
                isOnline
                  ? "border-slate-200 bg-slate-50 text-slate-700"
                  : "border-amber-300 bg-amber-50 text-amber-900"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  isOnline ? "bg-emerald-600" : "bg-amber-600"
                }`}
                aria-hidden="true"
              />
              <span>{isOnline ? "Live" : "Offline"}</span>
            </span>

            <div className="flex items-center gap-2 rounded-xl border border-slate-300 bg-slate-50 px-2.5 py-1">
              <span className="font-semibold text-slate-900">
                {student.full_name} &middot; {student.roll_number} &middot;{" "}
                {student.student_class}/{student.year}
              </span>
              <button
                type="button"
                onClick={handleLogout}
                aria-label="Log out"
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2 py-1 text-[11px] font-semibold text-slate-800 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
              >
                <LogOut className="h-3 w-3" aria-hidden="true" />
                <span>Logout</span>
              </button>
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:px-6">
        {loadIssue && (
          <div
            role="status"
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-300 bg-white px-4 py-3 text-xs text-slate-700 shadow-sm"
          >
            <span>Unable to load recent items right now.</span>
            <button
              type="button"
              onClick={() => void loadWorkspace()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 font-semibold text-slate-900 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry</span>
            </button>
          </div>
        )}

        {actionNotice && (
          <div
            role="alert"
            className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-900"
          >
            {actionNotice}
          </div>
        )}

        <IntakeForm submitting={submitting} onSubmit={handleCreateItem} />

        <MatchFeed
          matches={matches}
          itemsById={itemsById}
          onClaimItem={(found) => setVerifyingItem(found)}
        />

        <ItemRegistry
          items={items}
          matchingItemId={matchingItemId}
          onRunMatcher={handleRunMatcher}
          onClaimItem={(found) => setVerifyingItem(found)}
        />
      </main>

      <footer className="mx-auto max-w-5xl space-y-4 border-t border-slate-200 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
          <span>Campus Lost &amp; Found Portal</span>
          <button
            type="button"
            aria-expanded={showDiagnostics}
            onClick={() => setShowDiagnostics((prev) => !prev)}
            className="rounded px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900"
          >
            {showDiagnostics ? "Hide System Diagnostics" : "System Diagnostics"}
          </button>
        </div>

        {showDiagnostics && <AgentLogSidebar logs={logs} />}
      </footer>

      <VerificationModal
        item={verifyingItem}
        onClose={() => setVerifyingItem(null)}
        onVerified={handleVerified}
      />
    </div>
  );
};

export default App;
