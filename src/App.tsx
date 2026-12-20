import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { writeText } from "@tauri-apps/plugin-clipboard-manager";
import { open, save } from "@tauri-apps/plugin-dialog";
import { AboutDialog } from "./components/AboutDialog";
import { DataPreview } from "./components/DataPreview";
import { DropZone } from "./components/DropZone";
import { ReviewFeed } from "./components/ReviewFeed";
import { reviewIndexes, tableState, type TableState } from "./lib/review";
import type { DocumentSession } from "./types/session";

type ActiveTab = "review" | "preview";

export default function App() {
  const [session, setSession] = useState<DocumentSession | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("review");
  const [selectedTableIndex, setSelectedTableIndex] = useState(0);
  const [isOpening, setIsOpening] = useState(false);
  const [isChecking, setIsChecking] = useState(false);
  const [history, setHistory] = useState<TableState[]>([]);
  const [aboutOpen, setAboutOpen] = useState(false);
  const closeAbout = useCallback(() => setAboutOpen(false), []);

  // TableStitcher > About in the app menu (src-tauri/src/lib.rs) opens the About page.
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    listen("show-about", () => setAboutOpen(true))
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {});
    return () => unlisten?.();
  }, []);
  const [scrollToRow, setScrollToRow] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const exportMenuRef = useRef<HTMLDivElement>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 2200);
  }, []);

  const handleOpenPdf = useCallback(async (path: string) => {
    setError(null);
    setIsOpening(true);
    try {
      const nextSession = await invoke<DocumentSession>("open_pdf", { path });
      setSession(nextSession);
      setSelectedTableIndex(0);
      setHistory([]);
      // A statement whose rows all check out opens straight to the table and export.
      setActiveTab(
        reviewIndexes(tableState(nextSession)).length > 0 || nextSession.engine?.verification?.closing_mismatch
          ? "review"
          : "preview",
      );
    } catch (err) {
      setError(typeof err === "string" ? err : String(err));
    } finally {
      setIsOpening(false);
    }
  }, []);

  // Allow dropping a new PDF directly onto an already-open workspace as well.
  useEffect(() => {
    if (!session) return;
    let unlisten: (() => void) | undefined;
    getCurrentWebview()
      .onDragDropEvent((event) => {
        if (event.payload.type === "drop") {
          const pdfPath = event.payload.paths.find((p) =>
            p.toLowerCase().endsWith(".pdf"),
          );
          if (pdfPath) {
            void handleOpenPdf(pdfPath);
          }
        }
      })
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {});

    return () => {
      if (unlisten) unlisten();
    };
  }, [session, handleOpenPdf]);

  useEffect(() => {
    if (!exportMenuOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (
        exportMenuRef.current &&
        !exportMenuRef.current.contains(e.target as Node)
      ) {
        setExportMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onMouseDown);
    return () => window.removeEventListener("mousedown", onMouseDown);
  }, [exportMenuOpen]);

  const handleBrowseAnother = async () => {
    const selected = await open({
      multiple: false,
      title: "Open another PDF",
      filters: [{ name: "PDF Documents", extensions: ["pdf"] }],
    });
    if (typeof selected === "string" && selected.length > 0) {
      await handleOpenPdf(selected);
    }
  };

  const state = useMemo(() => (session ? tableState(session) : null), [session]);

  // Send a fixed table to the engine, which re-runs the balance checks.
  const recheck = async (next: TableState, previous: TableState | null) => {
    setIsChecking(true);
    setError(null);
    try {
      const updated = await invoke<DocumentSession>("recheck_rows", {
        table: next.table,
        rows: next.rows,
      });
      setSession(updated);
      if (previous) setHistory((h) => [...h, previous]);
      return true;
    } catch (err) {
      setError(typeof err === "string" ? err : String(err));
      return false;
    } finally {
      setIsChecking(false);
    }
  };

  const handleApplyFix = (next: TableState) => {
    if (state) void recheck(next, state);
  };

  const handleUndo = async () => {
    const previous = history[history.length - 1];
    if (!previous) return;
    if (await recheck(previous, null)) setHistory((h) => h.slice(0, -1));
  };

  const handleReviewRow = (index: number) => {
    setActiveTab("review");
    setScrollToRow(index);
  };

  useEffect(() => {
    if (activeTab !== "review" || scrollToRow === null) return;
    document.getElementById(`row-card-${scrollToRow}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    setScrollToRow(null);
  }, [activeTab, scrollToRow]);

  const handleCopyTsv = async () => {
    if (!session) return;
    setError(null);
    try {
      const tsv = await invoke<string>("get_tsv", {
        tableIndex: selectedTableIndex,
      });
      await writeText(tsv);
      showToast("Copied!");
    } catch (err) {
      setError(typeof err === "string" ? err : String(err));
    }
  };

  const handleExport = async (mode: "csv" | "xlsx" | "xlsx_all") => {
    if (!session) return;
    setExportMenuOpen(false);
    setError(null);

    const ext = mode === "csv" ? "csv" : "xlsx";
    const baseName = session.file_name.replace(/\.pdf$/i, "");
    const suffix =
      mode !== "xlsx_all" && session.stitched_tables.length > 1
        ? `_table${selectedTableIndex + 1}`
        : "";
    const defaultPath = `${baseName}${suffix}.${ext}`;

    const destPath = await save({
      defaultPath,
      filters: [
        ext === "csv"
          ? { name: "CSV Spreadsheet", extensions: ["csv"] }
          : { name: "Excel Workbook", extensions: ["xlsx"] },
      ],
    });
    if (!destPath) return;

    try {
      if (mode === "xlsx_all") {
        await invoke("export_all_xlsx", { destPath });
        showToast(`Exported ${session.stitched_tables.length} sheets (.xlsx)`);
      } else {
        await invoke("export_table", {
          tableIndex: selectedTableIndex,
          format: ext,
          destPath,
        });
        showToast(`Exported ${ext.toUpperCase()}`);
      }
    } catch (err) {
      setError(typeof err === "string" ? err : String(err));
    }
  };

  const warnings = session?.engine?.warnings ?? [];
  const warningCount = warnings.length;

  if (!session) {
    return (
      <>
        <DropZone
          isLoading={isOpening}
          error={error}
          onOpenPdf={handleOpenPdf}
          onShowAbout={() => setAboutOpen(true)}
        />
        {aboutOpen && <AboutDialog onClose={closeAbout} />}
      </>
    );
  }

  const flagged = state ? reviewIndexes(state).length : 0;
  const rowStatuses = state?.rows ?? [];
  const unverified = rowStatuses.filter((r) => r.status === "unverified").length;
  const verified = session.engine?.verification != null;
  const bodyCount = rowStatuses.length;
  const summary = !verified
    ? `${bodyCount} rows · not checked`
    : flagged > 0
      ? `${flagged} of ${bodyCount} rows need review`
      : unverified > 0
        ? `${bodyCount - unverified} of ${bodyCount} rows check out · ${unverified} unverified`
        : `All ${bodyCount} rows check out`;
  const summaryTone =
    verified && flagged === 0
      ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-300"
      : flagged > 0
        ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
        : "bg-neutral-100 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-300";

  return (
    <div className="min-h-screen bg-neutral-50 text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-neutral-200 bg-white/90 backdrop-blur-md dark:border-neutral-800 dark:bg-neutral-900/90">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-3.5">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={handleBrowseAnother}
              disabled={isOpening}
              className="rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-800 dark:text-neutral-200 dark:hover:bg-neutral-700"
            >
              {isOpening ? "Opening…" : "Open PDF…"}
            </button>
            <span className="truncate text-sm font-semibold text-neutral-900 dark:text-neutral-100">
              {session.file_name}
            </span>
            <span className={`hidden rounded-full px-3 py-1 text-xs font-medium sm:inline-flex ${summaryTone}`}>
              {summary}
            </span>
            {warningCount > 0 && (
              <span
                title={warnings.join("\n")}
                className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-300"
              >
                {warningCount} {warningCount === 1 ? "notice" : "notices"}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {toast && (
              <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-300">
                {toast}
              </span>
            )}

            <button
              type="button"
              onClick={handleCopyTsv}
              disabled={session.stitched_tables.length === 0}
              className="rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white shadow-xs transition hover:bg-blue-700 active:bg-blue-800 disabled:opacity-50"
            >
              Copy for Excel/Sheets
            </button>

            <div className="relative" ref={exportMenuRef}>
              <button
                type="button"
                onClick={() => setExportMenuOpen((v) => !v)}
                disabled={session.stitched_tables.length === 0}
                className="inline-flex items-center gap-1 rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-800 dark:text-neutral-200 dark:hover:bg-neutral-700"
              >
                Export…
                <svg
                  className="h-3.5 w-3.5"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={2}
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M19 9l-7 7-7-7"
                  />
                </svg>
              </button>

              {exportMenuOpen && (
                <div className="absolute right-0 mt-1.5 w-56 overflow-hidden rounded-xl border border-neutral-200 bg-white py-1 shadow-lg dark:border-neutral-700 dark:bg-neutral-800">
                  {session.stitched_tables.length > 1 ? (
                    <>
                      <button
                        type="button"
                        onClick={() => handleExport("xlsx_all")}
                        className="flex w-full items-center justify-between px-3.5 py-2 text-left text-xs font-medium text-neutral-800 hover:bg-neutral-100 dark:text-neutral-100 dark:hover:bg-neutral-700"
                      >
                        <span>All Tables (Multi-Sheet)</span>
                        <span className="text-[11px] text-neutral-400">.xlsx</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleExport("xlsx")}
                        className="flex w-full items-center justify-between px-3.5 py-2 text-left text-xs text-neutral-700 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-neutral-700"
                      >
                        <span>Table {selectedTableIndex + 1} Only</span>
                        <span className="text-[11px] text-neutral-400">.xlsx</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleExport("csv")}
                        className="flex w-full items-center justify-between px-3.5 py-2 text-left text-xs text-neutral-700 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-neutral-700"
                      >
                        <span>Table {selectedTableIndex + 1} CSV</span>
                        <span className="text-[11px] text-neutral-400">.csv</span>
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => handleExport("xlsx")}
                        className="flex w-full items-center justify-between px-3.5 py-2 text-left text-xs text-neutral-700 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-neutral-700"
                      >
                        <span>Excel Workbook</span>
                        <span className="text-[11px] text-neutral-400">.xlsx</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleExport("csv")}
                        className="flex w-full items-center justify-between px-3.5 py-2 text-left text-xs text-neutral-700 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-neutral-700"
                      >
                        <span>CSV Spreadsheet</span>
                        <span className="text-[11px] text-neutral-400">.csv</span>
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="mx-auto flex max-w-6xl items-center gap-6 px-6">
          <button
            type="button"
            onClick={() => setActiveTab("review")}
            className={`border-b-2 py-2.5 text-xs font-medium transition ${
              activeTab === "review"
                ? "border-blue-600 text-blue-600 dark:border-blue-400 dark:text-blue-400"
                : "border-transparent text-neutral-500 hover:text-neutral-800 dark:text-neutral-400 dark:hover:text-neutral-200"
            }`}
          >
            Needs review ({flagged})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("preview")}
            className={`border-b-2 py-2.5 text-xs font-medium transition ${
              activeTab === "preview"
                ? "border-blue-600 text-blue-600 dark:border-blue-400 dark:text-blue-400"
                : "border-transparent text-neutral-500 hover:text-neutral-800 dark:text-neutral-400 dark:hover:text-neutral-200"
            }`}
          >
            Table
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-6xl px-6 py-6">
        {error && (
          <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            {error}
          </div>
        )}

        {activeTab === "review" && state ? (
          <ReviewFeed
            state={state}
            verification={session.engine?.verification}
            busy={isChecking}
            canUndo={history.length > 0}
            onApply={handleApplyFix}
            onUndo={handleUndo}
            onShowTable={() => setActiveTab("preview")}
          />
        ) : (
          <DataPreview
            tables={session.stitched_tables}
            headerRows={state?.headerRows ?? 0}
            rows={rowStatuses}
            selectedTableIndex={selectedTableIndex}
            onSelectTable={setSelectedTableIndex}
            onReviewRow={handleReviewRow}
          />
        )}
      </main>
      {aboutOpen && <AboutDialog onClose={closeAbout} />}
    </div>
  );
}
