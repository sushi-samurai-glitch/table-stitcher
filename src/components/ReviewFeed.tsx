import type { Verification } from "../types/session";
import { reviewIndexes, type TableState } from "../lib/review";
import { RowCard } from "./RowCard";

interface ReviewFeedProps {
  state: TableState;
  verification?: Verification;
  busy: boolean;
  canUndo: boolean;
  onApply: (next: TableState) => void;
  onUndo: () => void;
  onShowTable: () => void;
  /** With several statements open: the next one that still has rows to review. */
  nextName?: string;
  onNext?: () => void;
}

export function ReviewFeed({ state, verification, busy, canUndo, onApply, onUndo, onShowTable, nextName, onNext }: ReviewFeedProps) {
  const flagged = reviewIndexes(state);
  const header = state.headerRows > 0 ? state.table[0] : null;
  const mismatch = verification?.closing_mismatch;
  const notice = mismatch ? (
    <div className="mx-auto mb-4 max-w-2xl rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
      The table ends at {mismatch.table_end}, but the statement’s closing balance is {mismatch.closing}.
      Rows may be missing after the last one; compare the end of the table with the statement.
    </div>
  ) : null;

  if (flagged.length === 0) {
    return (
      <>
      {notice}
      <div className="mx-auto max-w-2xl rounded-2xl border border-neutral-200 bg-white p-10 text-center dark:border-neutral-800 dark:bg-neutral-900">
        <p className="text-sm font-medium text-neutral-800 dark:text-neutral-100">Nothing left to review</p>
        <p className="mt-1 text-xs text-neutral-500 dark:text-neutral-400">The table is ready to copy or export.</p>
        <div className="mt-4 flex justify-center gap-2">
          {canUndo && (
            <button type="button" onClick={onUndo} disabled={busy} className="rounded-lg border border-neutral-200 px-4 py-2 text-xs font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:text-neutral-200 dark:hover:bg-neutral-800">
              Undo last fix
            </button>
          )}
          <button type="button" onClick={onShowTable} className={onNext ? "rounded-lg border border-neutral-200 px-4 py-2 text-xs font-medium text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-200 dark:hover:bg-neutral-800" : "rounded-lg bg-blue-600 px-4 py-2 text-xs font-medium text-white transition hover:bg-blue-700"}>
            View table
          </button>
          {onNext && (
            <button type="button" onClick={onNext} className="max-w-xs truncate rounded-lg bg-blue-600 px-4 py-2 text-xs font-medium text-white transition hover:bg-blue-700">
              Next to review: {nextName}
            </button>
          )}
        </div>
      </div>
      </>
    );
  }

  return (
    <div className="space-y-5">
      {notice}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-neutral-600 dark:text-neutral-300">
          {flagged.length === 1 ? "1 row needs a look" : `${flagged.length} rows need a look`}. Each fix
          re-runs the balance check.
        </p>
        <div className="flex items-center gap-2">
          {busy && <span className="text-xs text-neutral-500">Checking…</span>}
          {canUndo && (
            <button type="button" onClick={onUndo} disabled={busy} className="rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-800 dark:text-neutral-200 dark:hover:bg-neutral-700">
              Undo last fix
            </button>
          )}
        </div>
      </div>
      {flagged.map((i) => (
        <div id={`row-card-${i}`} key={`${i}:${state.table[state.headerRows + i]?.join("\u0000")}`}>
        <RowCard
          index={i}
          state={state}
          header={header}
          verification={verification}
          busy={busy}
          onApply={onApply}
        />
        </div>
      ))}
    </div>
  );
}
