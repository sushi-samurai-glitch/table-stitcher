import { useEffect, useState } from "react";
import { getVersion } from "@tauri-apps/api/app";
import { invoke } from "@tauri-apps/api/core";

interface AboutDialogProps {
  onClose: () => void;
}

/** The About page: opened from the app menu (TableStitcher > About) or the start screen. */
export function AboutDialog({ onClose }: AboutDialogProps) {
  const [version, setVersion] = useState<string | null>(null);

  useEffect(() => {
    getVersion().then(setVersion).catch(() => {});
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-6 backdrop-blur-sm"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="about-title"
        className="w-full max-w-sm rounded-2xl border border-neutral-200 bg-white p-6 text-center shadow-xl dark:border-neutral-800 dark:bg-neutral-900"
      >
        <h2 id="about-title" className="text-lg font-semibold text-neutral-900 dark:text-neutral-100">
          TableStitcher
        </h2>
        {version && (
          <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">Version {version}</p>
        )}
        <p className="mt-4 text-sm text-neutral-600 dark:text-neutral-300">
          Turns bank statement PDFs into clean transaction tables and checks every row against the
          statement's own balances.
        </p>
        <p className="mt-2 text-xs text-neutral-500 dark:text-neutral-400">
          100% offline. Free and open source under the MIT License.
        </p>

        <div className="mt-5 flex items-center gap-3 border-t border-neutral-200 pt-4 text-left dark:border-neutral-800">
          <div className="min-w-0 flex-1">
            <h3 className="text-[14px] font-semibold text-neutral-900 dark:text-neutral-100">Support</h3>
            <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
              Table Stitcher is free and always will be. If it's useful to you, you can buy me a coffee
              to support my free apps.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void invoke("open_support_page").catch(() => {})}
            className="shrink-0 rounded-lg px-2.5 py-1.5 text-xs font-medium text-neutral-600 transition hover:bg-neutral-100 hover:text-neutral-900 dark:text-neutral-300 dark:hover:bg-neutral-800 dark:hover:text-neutral-100"
          >
            Buy me a coffee
          </button>
        </div>

        <button
          type="button"
          onClick={onClose}
          className="mt-5 block w-full rounded-lg border border-neutral-200 px-3 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-200 dark:hover:bg-neutral-800"
        >
          Close
        </button>
      </div>
    </div>
  );
}
