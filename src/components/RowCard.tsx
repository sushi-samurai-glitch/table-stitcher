import { useEffect, useState } from "react";
import type { Verification } from "../types/session";
import {
  body,
  confirmRow,
  deleteRow,
  editRow,
  keepJoin,
  mergeWithAbove,
  moveLineDown,
  splitPairTop,
  swapDebitCredit,
  type TableState,
} from "../lib/review";

interface RowCardProps {
  index: number;
  state: TableState;
  header: string[] | null;
  verification?: Verification;
  busy: boolean;
  onApply: (next: TableState) => void;
}

const btn =
  "rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 transition hover:bg-neutral-100 disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-800 dark:text-neutral-200 dark:hover:bg-neutral-700";
const primary =
  "rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-blue-700 disabled:opacity-50";

export function RowCard({ index, state, header, verification, busy, onApply }: RowCardProps) {
  const rows = body(state);
  const meta = state.rows[index];
  const cells = rows[index] ?? [];
  const width = Math.max(header?.length ?? 0, ...rows.slice(Math.max(0, index - 1), index + 2).map((r) => r.length), 1);
  const [draft, setDraft] = useState<string[] | null>(null);
  useEffect(() => setDraft(null), [cells.join("\u0000")]);

  const pairTop = meta.join_uncertain ? splitPairTop(state, index) : null;
  const moved = pairTop !== null ? state.rows[pairTop].split!.move.filter((c) => c.trim()).join(" ") : "";
  const ci = verification?.column_index;
  const canSwap = ci?.debit != null && ci?.credit != null;
  const pad = (r: string[]) => Array.from({ length: width }, (_, k) => r[k] ?? "");

  const crop = meta.crop;
  const highlight =
    crop && crop.bottom > crop.top
      ? {
          top: `${(Math.max(meta.y0, crop.top) - crop.top) / (crop.bottom - crop.top) * 100}%`,
          height: `${(Math.min(meta.y1, crop.bottom) - Math.max(meta.y0, crop.top)) / (crop.bottom - crop.top) * 100}%`,
        }
      : null;

  const context: { cells: string[]; label: string; current: boolean }[] = [];
  if (index > 0) context.push({ cells: rows[index - 1], label: `${index}`, current: false });
  context.push({ cells: draft ?? cells, label: `${index + 1}`, current: true });
  if (index + 1 < rows.length) context.push({ cells: rows[index + 1], label: `${index + 2}`, current: false });

  return (
    <article className="overflow-hidden rounded-2xl border border-amber-200 bg-white shadow-xs dark:border-amber-900/60 dark:bg-neutral-900">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-neutral-100 px-5 py-3 dark:border-neutral-800">
        <p className="text-sm font-semibold text-neutral-900 dark:text-neutral-100">
          Row {index + 1}
          {meta.page > 0 && <span className="font-normal text-neutral-500"> · page {meta.page}</span>}
        </p>
        <p className="text-xs text-amber-800 dark:text-amber-300">{meta.reason || "Needs a look"}</p>
      </div>

      {crop && (
        <div className="relative border-b border-neutral-100 bg-neutral-50 dark:border-neutral-800 dark:bg-neutral-950">
          <img src={crop.src} alt={`Page ${meta.page} around row ${index + 1}`} className="block w-full" />
          {highlight && (
            <div
              className="pointer-events-none absolute inset-x-0 border-y-2 border-amber-400/80 bg-amber-300/15"
              style={highlight}
            />
          )}
        </div>
      )}

      <div className="overflow-x-auto px-5 py-3">
        <table className="w-full border-collapse text-left text-xs">
          {header && (
            <thead>
              <tr className="text-neutral-500">
                <th className="w-10 py-1 pr-2 font-medium">#</th>
                {pad(header).map((h, k) => (
                  <th key={k} className="py-1 pr-3 font-medium">{h || `Col ${k + 1}`}</th>
                ))}
              </tr>
            </thead>
          )}
          <tbody>
            {context.map((r) => (
              <tr key={r.label} className={r.current ? "bg-amber-50 dark:bg-amber-950/30" : "text-neutral-400"}>
                <td className="py-1.5 pr-2 font-mono text-[11px]">{r.label}</td>
                {pad(r.cells).map((c, k) => (
                  <td key={k} className="py-1.5 pr-3 tabular-nums">
                    {r.current && draft ? (
                      <input
                        value={draft[k] ?? ""}
                        onChange={(e) => {
                          const next = pad(draft);
                          next[k] = e.target.value;
                          setDraft(next);
                        }}
                        className="w-full min-w-16 rounded border border-neutral-300 bg-white px-1.5 py-1 text-xs dark:border-neutral-700 dark:bg-neutral-800"
                      />
                    ) : (
                      c
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-neutral-100 px-5 py-3 dark:border-neutral-800">
        {draft ? (
          <>
            <button type="button" className={primary} disabled={busy} onClick={() => onApply(editRow(state, index, draft))}>
              Save and re-check
            </button>
            <button type="button" className={btn} disabled={busy} onClick={() => setDraft(null)}>
              Cancel
            </button>
          </>
        ) : (
          <>
            {pairTop !== null && moved && (
              <>
                <span className="mr-1 text-xs text-neutral-600 dark:text-neutral-300">
                  “{moved}” belongs to:
                </span>
                <button type="button" className={btn} disabled={busy} onClick={() => onApply(keepJoin(state, index))}>
                  Row {pairTop + 1}, as shown
                </button>
                <button type="button" className={primary} disabled={busy} onClick={() => onApply(moveLineDown(state, index))}>
                  Row {pairTop + 2}
                </button>
                <span className="mx-1 h-4 w-px bg-neutral-200 dark:bg-neutral-700" />
              </>
            )}
            {index > 0 && (
              <button type="button" className={btn} disabled={busy} onClick={() => onApply(mergeWithAbove(state, index))}>
                Merge with row above
              </button>
            )}
            {canSwap && (
              <button
                type="button"
                className={btn}
                disabled={busy}
                onClick={() => onApply(swapDebitCredit(state, index, ci!.debit!, ci!.credit!))}
              >
                Swap debit and credit
              </button>
            )}
            <button type="button" className={btn} disabled={busy} onClick={() => setDraft(pad(cells))}>
              Edit cells
            </button>
            <button type="button" className={btn} disabled={busy} onClick={() => onApply(confirmRow(state, index))}>
              It’s right as printed
            </button>
            <button type="button" className={btn} disabled={busy} onClick={() => onApply(deleteRow(state, index))}>
              Not a transaction: remove
            </button>
          </>
        )}
      </div>
    </article>
  );
}
