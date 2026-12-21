import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { writeText } from "@tauri-apps/plugin-clipboard-manager";
import { open, save } from "@tauri-apps/plugin-dialog";
import { AboutDialog } from "./components/AboutDialog";
import { BatchSidebar, type BatchItem } from "./components/BatchSidebar";
import { DataPreview } from "./components/DataPreview";
import { DropZone } from "./components/DropZone";
import { ReviewFeed } from "./components/ReviewFeed";
import { reviewIndexes, tableState, type TableState } from "./lib/review";
import type { DocumentSession, SequenceResult } from "./types/session";

type ActiveTab = "review" | "preview";

/** One opened PDF. A single PDF is a batch of one. */
interface DocEntry {
  path: string;
  name: string;
  state: BatchItem["state"];
  session?: DocumentSession;
  error?: string;
  /** Undo stack of this statement's fixes. */
  history: TableState[];
}

function baseName(path: string): string {
  return path.split(/[\\/]/).pop() || path;
}

function errorText(err: unknown): string {
  return typeof err === "string" ? err : String(err);
}

/** A statement whose rows all check out opens straight to the table and export. */
function landingTab(s: DocumentSession): ActiveTab {
  return reviewIndexes(tableState(s)).length > 0 || s.engine?.verification?.closing_mismatch ? "review" : "preview";
}

function batchItem(d: DocEntry): BatchItem {
  return {
    name: d.name,
    state: d.state,
    flagged: d.session ? reviewIndexes(tableState(d.session)).length : 0,
    closingMismatch: !!d.session?.engine?.verification?.closing_mismatch,
    error: d.error,
  };
}

export default function App() {
  const [docs, setDocs] = useState<DocEntry[]>([]);
  const [active, setActive] = useState(0);
  const batchRef = useRef(0);
  const [sequence, setSequence] = useState<SequenceResult | null>(null);
  const [checkingSequence, setCheckingSequence] = useState(false);
  const [activeTab, setActiveTab] = useState<ActiveTab>("review");
  const [selectedTableIndex, setSelectedTableIndex] = useState(0);
  const [isOpening, setIsOpening] = useState(false);
  const [isChecking, setIsChecking] = useState(false);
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

  const session = docs[active]?.session ?? null;
  const history = docs[active]?.history ?? [];
  const isBatch = docs.length > 1;

  const updateDoc = useCallback((i: number, patch: (d: DocEntry) => Partial<DocEntry>) => {
    setDocs((all) => all.map((d, k) => (k === i ? { ...d, ...patch(d) } : d)));
  }, []);

  // Check that the statements follow on from each other: each closing balance
  // against the next opening balance (engine --sequence).
  const runSequence = useCallback(async (id: number) => {
    setCheckingSequence(true);
    try {
      const result = await invoke<SequenceResult>("check_sequence");
      if (batchRef.current === id) setSequence(result);
    } catch (err) {
      if (batchRef.current === id) {
        setSequence(null);
        setError(errorText(err));
      }
    } finally {
      if (batchRef.current === id) setCheckingSequence(false);
    }
  }, []);

  // Open one PDF or several. Several are read one at a time; the first one that
  // is read opens for review while the rest are still being read.
  const handleOpenPdfs = useCallback(
    async (paths: string[]) => {
      const pdfs = paths.filter((p) => p.toLowerCase().endsWith(".pdf"));
      if (pdfs.length === 0) return;
      setError(null);
      setSequence(null);
      setCheckingSequence(false);
      setIsOpening(true);
      let id: number;
      try {
        id = await invoke<number>("start_batch", { count: pdfs.length });
      } catch (err) {
        setError(errorText(err));
        setIsOpening(false);
        return;
      }
      batchRef.current = id;
      setDocs(pdfs.map((path) => ({ path, name: baseName(path), state: "queued", history: [] })));
      setActive(0);
      setSelectedTableIndex(0);
      let shown = false;
      let read = 0;
      let lastError = "";
      for (let i = 0; i < pdfs.length; i++) {
        if (batchRef.current !== id) return;
        updateDoc(i, () => ({ state: "reading" }));
        try {
          const s = await invoke<DocumentSession>("read_batch_item", { batchId: id, slot: i, path: pdfs[i] });
          if (batchRef.current !== id) return;
          read++;
          updateDoc(i, () => ({ state: "ready", session: s }));
          if (!shown) {
            shown = true;
            setActive(i);
            setActiveTab(landingTab(s));
            setIsOpening(false);
          }
        } catch (err) {
          if (batchRef.current !== id) return;
          lastError = errorText(err);
          updateDoc(i, () => ({ state: "failed", error: lastError }));
        }
      }
      if (batchRef.current !== id) return;
      setIsOpening(false);
      if (read === 0) {
        setDocs([]);
        setError(pdfs.length === 1 ? lastError : `None of the ${pdfs.length} PDFs could be read. ${lastError}`);
      } else if (read > 1) {
        void runSequence(id);
      }
    },
    [updateDoc, runSequence],
  );

  const handleSelectDoc = (i: number) => {
    const d = docs[i];
    if (!d || (d.state !== "ready" && d.state !== "failed")) return;
    setActive(i);
    setSelectedTableIndex(0);
    setScrollToRow(null);
    setError(null);
    if (d.session) setActiveTab(landingTab(d.session));
  };

  // Allow dropping new PDFs directly onto an already-open workspace as well.
  const hasDocs = docs.some((d) => d.state === "ready" || d.state === "failed");
  useEffect(() => {
    if (!hasDocs) return;
    let unlisten: (() => void) | undefined;
    getCurrentWebview()
      .onDragDropEvent((event) => {
        if (event.payload.type === "drop") {
          void handleOpenPdfs(event.payload.paths);
        }
      })
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {});

    return () => {
      if (unlisten) unlisten();
    };
  }, [hasDocs, handleOpenPdfs]);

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
      multiple: true,
      title: "Open PDFs",
      filters: [{ name: "PDF Documents", extensions: ["pdf"] }],
    });
    const paths = Array.isArray(selected) ? selected : typeof selected === "string" ? [selected] : [];
    if (paths.length > 0) await handleOpenPdfs(paths);
  };

  const state = useMemo(() => (session ? tableState(session) : null), [session]);

  // Send a fixed table to the engine, which re-runs the balance checks.
  const recheck = async (next: TableState, previous: TableState | null) => {
    const doc = active;
    const id = batchRef.current;
    setIsChecking(true);
    setError(null);
    try {
      const updated = await invoke<DocumentSession>("recheck_rows", {
        table: next.table,
        rows: next.rows,
        doc,
      });
      if (batchRef.current !== id) return false;
      updateDoc(doc, (d) => ({
        session: updated,
        history: previous ? [...d.history, previous] : d.history,
      }));
      // A fix can change where the statement opens or closes.
      if (isBatch) void runSequence(id);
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
    const doc = active;
    if (await recheck(previous, null)) updateDoc(doc, (d) => ({ history: d.history.slice(0, -1) }));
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
        doc: active,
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
        await invoke("export_all_xlsx", { destPath, doc: active });
        showToast(`Exported ${session.stitched_tables.length} sheets (.xlsx)`);
      } else {
        await invoke("export_table", {
          tableIndex: selectedTableIndex,
          format: ext,
          destPath,
          doc: active,
        });
        showToast(`Exported ${ext.toUpperCase()}`);
      }
    } catch (err) {
      setError(typeof err === "string" ? err : String(err));
    }
  };

  // Statements in statement order once the sequence check has run, else as opened.
  const order = (() => {
    const known = (sequence?.order ?? []).filter((i) => docs[i]);
    return [...known, ...docs.map((_, i) => i).filter((i) => !known.includes(i))];
  })();
  const items = docs.map(batchItem);
  const stillReading = docs.some((d) => d.state === "queued" || d.state === "reading");
  const readCount = docs.filter((d) => d.state === "ready").length;
  const batchFlagged = items.reduce((n, it) => n + it.flagged, 0);
  const statementsToReview = items.filter((it) => it.flagged > 0).length;

  const handleBatchExport = async (mode: "each" | "combined", format: "csv" | "xlsx") => {
    setExportMenuOpen(false);
    setError(null);
    let destPath: string | null = null;
    if (mode === "each") {
      const dir = await open({ directory: true, title: "Choose a folder for one file per statement" });
      destPath = typeof dir === "string" ? dir : null;
    } else {
      const ready = order.filter((i) => docs[i]?.state === "ready");
      const stem = (i: number) => docs[i].name.replace(/\.pdf$/i, "");
      const name =
        ready.length > 1 ? `${stem(ready[0])} to ${stem(ready[ready.length - 1])}` : "Statements combined";
      destPath = await save({
        defaultPath: `${name}.${format}`,
        filters: [
          format === "csv"
            ? { name: "CSV Spreadsheet", extensions: ["csv"] }
            : { name: "Excel Workbook", extensions: ["xlsx"] },
        ],
      });
    }
    if (!destPath) return;
    try {
      const written = await invoke<string[]>("export_batch", {
        mode,
        format,
        destPath,
        order,
        sequence,
      });
      showToast(
        mode === "each"
          ? `Exported ${written.length} ${format.toUpperCase()} files`
          : `Exported ${readCount} statements in one ${format.toUpperCase()}`,
      );
    } catch (err) {
      setError(errorText(err));
    }
  };

  // After the last fix on this statement: the next one that still has rows to review.
  const nextToReview = (() => {
    if (!isBatch) return null;
    const at = order.indexOf(active);
    for (let k = 1; k < order.length; k++) {
      const i = order[(at + k) % order.length];
      if (items[i]?.state === "ready" && items[i].flagged > 0) return i;
    }
    return null;
  })();

  const warnings = session?.engine?.warnings ?? [];
  const warningCount = warnings.length;

  if (!hasDocs) {
    const reading = docs.findIndex((d) => d.state === "reading");
    return (
      <>
        <DropZone
          isLoading={isOpening}
          progress={docs.length > 1 && reading >= 0 ? `Reading statement ${reading + 1} of ${docs.length}…` : null}
          error={error}
          onOpenPdfs={handleOpenPdfs}
          onShowAbout={() => setAboutOpen(true)}
        />
        {aboutOpen && <AboutDialog onClose={closeAbout} />}
      </>
    );
  }

  const doc = docs[active];
  // A statement that couldn't be read still gets the workspace, with its error.
  const current: DocumentSession = session ?? { file_name: doc?.name ?? "", page_count: 0, stitched_tables: [] };
  const failed = !session;

  const flagged = state ? reviewIndexes(state).length : 0;
  const rowStatuses = state?.rows ?? [];
  const unverified = rowStatuses.filter((r) => r.status === "unverified").length;
  const verified = current.engine?.verification != null;
  const bodyCount = rowStatuses.length;
  const summary = failed
    ? "Couldn’t read this PDF"
    : !verified
    ? `${bodyCount} rows · not checked`
    : flagged > 0
      ? `${flagged} of ${bodyCount} rows need review`
      : unverified > 0
        ? `${bodyCount - unverified} of ${bodyCount} rows check out · ${unverified} unverified`
        : `All ${bodyCount} rows check out`;
  const summaryTone =
    failed
      ? "bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-300"
      : verified && flagged === 0
      ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-300"
      : flagged > 0
        ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
        : "bg-neutral-100 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-300";

  return (
    <div className="min-h-screen bg-neutral-50 text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-neutral-200 bg-white/90 backdrop-blur-md dark:border-neutral-800 dark:bg-neutral-900/90">
        <div className={`mx-auto flex flex-wrap items-center justify-between gap-3 px-6 py-3.5 ${isBatch ? "max-w-7xl" : "max-w-6xl"}`}>
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={handleBrowseAnother}
              disabled={isOpening}
              className="rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-800 dark:text-neutral-200 dark:hover:bg-neutral-700"
            >
              {isOpening ? "Opening…" : "Open PDFs…"}
            </button>
            <span className="truncate text-sm font-semibold text-neutral-900 dark:text-neutral-100">
              {current.file_name}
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
              disabled={current.stitched_tables.length === 0}
              className="rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white shadow-xs transition hover:bg-blue-700 active:bg-blue-800 disabled:opacity-50"
            >
              Copy for Excel/Sheets
            </button>

            <div className="relative" ref={exportMenuRef}>
              <button
                type="button"
                onClick={() => setExportMenuOpen((v) => !v)}
                disabled={current.stitched_tables.length === 0 && !isBatch}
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
                <div className={`absolute right-0 mt-1.5 overflow-hidden rounded-xl border border-neutral-200 bg-white py-1 shadow-lg dark:border-neutral-700 dark:bg-neutral-800 ${isBatch ? "w-72" : "w-56"}`}>
                  {isBatch && (
                    <>
                      <p className="px-3.5 pb-1 pt-1.5 text-xs font-semibold text-neutral-500 dark:text-neutral-400">
                        All {readCount} statements
                      </p>
                      {stillReading ? (
                        <p className="px-3.5 pb-2 text-xs text-neutral-500 dark:text-neutral-400">
                          Available once every PDF is read.
                        </p>
                      ) : (
                        <>
                          {batchFlagged > 0 && (
                            <p className="px-3.5 pb-1.5 text-xs text-amber-700 dark:text-amber-300">
                              {batchFlagged} {batchFlagged === 1 ? "row" : "rows"} in {statementsToReview}{" "}
                              {statementsToReview === 1 ? "statement" : "statements"} still {batchFlagged === 1 ? "needs" : "need"} review.
                            </p>
                          )}
                          {(
                            [
                              ["combined", "xlsx", "One combined workbook", ".xlsx"],
                              ["combined", "csv", "One combined CSV", ".csv"],
                              ["each", "xlsx", "One Excel file per statement…", "folder"],
                              ["each", "csv", "One CSV per statement…", "folder"],
                            ] as const
                          ).map(([mode, format, label, hint]) => (
                            <button
                              key={`${mode}-${format}`}
                              type="button"
                              onClick={() => void handleBatchExport(mode, format)}
                              className={`flex w-full items-center justify-between px-3.5 py-2 text-left text-xs hover:bg-neutral-100 dark:hover:bg-neutral-700 ${
                                mode === "combined" && format === "xlsx"
                                  ? "font-medium text-neutral-800 dark:text-neutral-100"
                                  : "text-neutral-700 dark:text-neutral-200"
                              }`}
                            >
                              <span>{label}</span>
                              <span className="text-[11px] text-neutral-400">{hint}</span>
                            </button>
                          ))}
                        </>
                      )}
                      <div className="my-1 border-t border-neutral-100 dark:border-neutral-700" />
                      <p className="px-3.5 pb-1 pt-1.5 text-xs font-semibold text-neutral-500 dark:text-neutral-400">
                        This statement
                      </p>
                    </>
                  )}
                  {current.stitched_tables.length === 0 ? (
                    <p className="px-3.5 pb-2 text-xs text-neutral-500 dark:text-neutral-400">No table to export.</p>
                  ) : current.stitched_tables.length > 1 ? (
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
        <div className={`mx-auto flex items-center gap-6 px-6 ${isBatch ? "max-w-7xl lg:pl-[21rem]" : "max-w-6xl"}`}>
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
      <div className={`mx-auto px-6 py-6 ${isBatch ? "flex max-w-7xl flex-col gap-6 lg:flex-row" : "max-w-6xl"}`}>
        {isBatch && (
          <BatchSidebar
            items={items}
            order={order}
            active={active}
            sequence={sequence}
            checkingSequence={checkingSequence}
            onSelect={handleSelectDoc}
          />
        )}
      <main className="min-w-0 flex-1">
        {error && (
          <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            {error}
          </div>
        )}

        {failed ? (
          <div className="rounded-2xl border border-red-200 bg-white p-8 text-center dark:border-red-900/60 dark:bg-neutral-900">
            <p className="text-sm font-medium text-neutral-800 dark:text-neutral-100">Couldn’t read {current.file_name}</p>
            <p className="mt-1 text-xs text-red-700 dark:text-red-300">{doc?.error}</p>
            <p className="mt-3 text-xs text-neutral-500 dark:text-neutral-400">
              It is left out of the batch exports and the balance check between statements.
            </p>
          </div>
        ) : activeTab === "review" && state ? (
          <ReviewFeed
            state={state}
            verification={current.engine?.verification}
            busy={isChecking}
            canUndo={history.length > 0}
            onApply={handleApplyFix}
            onUndo={handleUndo}
            onShowTable={() => setActiveTab("preview")}
            nextName={nextToReview !== null ? docs[nextToReview].name : undefined}
            onNext={nextToReview !== null ? () => handleSelectDoc(nextToReview) : undefined}
          />
        ) : (
          <DataPreview
            tables={current.stitched_tables}
            headerRows={state?.headerRows ?? 0}
            rows={rowStatuses}
            selectedTableIndex={selectedTableIndex}
            onSelectTable={setSelectedTableIndex}
            onReviewRow={handleReviewRow}
          />
        )}
      </main>
      </div>
      {aboutOpen && <AboutDialog onClose={closeAbout} />}
    </div>
  );
}
