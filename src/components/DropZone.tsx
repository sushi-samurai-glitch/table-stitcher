import { useEffect, useState } from "react";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import { open } from "@tauri-apps/plugin-dialog";

interface DropZoneProps {
  isLoading: boolean;
  /** While several PDFs are read: which one. */
  progress?: string | null;
  error: string | null;
  onOpenPdfs: (paths: string[]) => void;
  onShowAbout: () => void;
}

export function DropZone({ isLoading, progress, error, onOpenPdfs, onShowAbout }: DropZoneProps) {
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    let unlisten: (() => void) | undefined;

    getCurrentWebview()
      .onDragDropEvent((event) => {
        if (event.payload.type === "enter" || event.payload.type === "over") {
          setIsDragging(true);
        } else if (event.payload.type === "leave") {
          setIsDragging(false);
        } else if (event.payload.type === "drop") {
          setIsDragging(false);
          const pdfs = event.payload.paths.filter((p) => p.toLowerCase().endsWith(".pdf"));
          if (pdfs.length > 0) {
            onOpenPdfs(pdfs);
          }
        }
      })
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {
        // Ignore when running outside Tauri webview (e.g. plain browser preview)
      });

    return () => {
      if (unlisten) unlisten();
    };
  }, [onOpenPdfs]);

  const handleBrowse = async () => {
    const selected = await open({
      multiple: true,
      title: "Select one or more bank statement PDFs",
      filters: [{ name: "PDF Documents", extensions: ["pdf"] }],
    });
    const paths = Array.isArray(selected) ? selected : typeof selected === "string" ? [selected] : [];
    if (paths.length > 0) {
      onOpenPdfs(paths);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-neutral-50 px-6 py-12 dark:bg-neutral-950">
      <div className="w-full max-w-lg">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-600 text-white shadow-sm">
            <svg
              className="h-6 w-6"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={1.8}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M3 6h18M3 12h18M3 18h18M9 6v12M15 6v12"
              />
            </svg>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-100">
            TableStitcher
          </h1>
          <p className="mt-1.5 text-sm text-neutral-500 dark:text-neutral-400">
            Drop one bank statement PDF or several. Rows are checked against the statement's balances, and you only review the ones that don't add up.
          </p>
        </div>

        <div
          className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-8 py-14 text-center transition-colors ${
            isDragging
              ? "border-blue-500 bg-blue-50/70 dark:border-blue-400 dark:bg-blue-950/30"
              : "border-neutral-300 bg-white dark:border-neutral-800 dark:bg-neutral-900"
          }`}
        >
          {isLoading ? (
            <div className="flex flex-col items-center gap-3">
              <div className="h-7 w-7 animate-spin rounded-full border-2 border-neutral-300 border-t-blue-600 dark:border-neutral-700 dark:border-t-blue-400" />
              <p className="text-sm font-medium text-neutral-700 dark:text-neutral-200">
                {progress ?? "Reading pages & checking balances…"}
              </p>
              <p className="text-xs text-neutral-400 dark:text-neutral-500">
                Scanned pages automatically run offline Apple Vision OCR
              </p>
            </div>
          ) : (
            <>
              <div className="mb-4 rounded-full bg-neutral-100 p-3 text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400">
                <svg
                  className="h-6 w-6"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth={1.7}
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M12 16V4m0 0l-4 4m4-4l4 4M4 17v2a1 1 0 001 1h14a1 1 0 001-1v-2"
                  />
                </svg>
              </div>
              <p className="text-base font-medium text-neutral-800 dark:text-neutral-100">
                Drag and drop PDFs here
              </p>
              <p className="mt-1 text-xs text-neutral-500 dark:text-neutral-400">
                Works with both digital PDFs and scanned pages, one statement or a year of them
              </p>
              <button
                type="button"
                onClick={handleBrowse}
                className="mt-5 inline-flex items-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white shadow-xs transition hover:bg-blue-700 active:bg-blue-800"
              >
                Open PDFs
              </button>
            </>
          )}
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            {error}
          </div>
        )}

        <p className="mt-6 text-center text-xs text-neutral-400 dark:text-neutral-500">
          100% Offline — files never leave your Mac
        </p>
        <p className="mt-2 text-center text-xs text-neutral-400 dark:text-neutral-500">
          <button
            type="button"
            onClick={onShowAbout}
            className="underline decoration-neutral-300 underline-offset-2 transition hover:text-neutral-600 dark:decoration-neutral-600 dark:hover:text-neutral-300"
          >
            About TableStitcher
          </button>
        </p>
      </div>
    </div>
  );
}
