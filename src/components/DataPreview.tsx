import type { EngineRow } from "../types/session";

interface DataPreviewProps {
  tables: string[][][];
  headerRows: number;
  rows: EngineRow[];
  selectedTableIndex: number;
  onSelectTable: (index: number) => void;
  onReviewRow?: (index: number) => void;
}

function StatusBadge({ row, onClick }: { row?: EngineRow; onClick?: () => void }) {
  if (!row?.status || row.status === "ok") return null;
  if (row.status === "unverified") {
    return (
      <span
        title={row.reason}
        className="rounded-full bg-neutral-100 px-1.5 py-0.5 text-[10px] font-medium text-neutral-500 dark:bg-neutral-800 dark:text-neutral-400"
      >
        unverified
      </span>
    );
  }
  if (row.confirmed) {
    return (
      <span
        title={`You marked this right as printed. Check: ${row.reason ?? ""}`}
        className="rounded-full bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
      >
        checked by you
      </span>
    );
  }
  return (
    <button
      type="button"
      title={row.reason}
      onClick={onClick}
      className="rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 hover:bg-amber-200 dark:bg-amber-950 dark:text-amber-300"
    >
      review
    </button>
  );
}

export function DataPreview({
  tables,
  headerRows,
  rows,
  selectedTableIndex,
  onSelectTable,
  onReviewRow,
}: DataPreviewProps) {
  if (tables.length === 0) {
    return (
      <div className="rounded-2xl border border-neutral-200 bg-white p-10 text-center text-sm text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900 dark:text-neutral-400">
        No tabular rows detected in this document.
      </div>
    );
  }

  const safeIdx = Math.min(selectedTableIndex, tables.length - 1);
  const activeTable = tables[safeIdx] ?? [];
  const colCount = activeTable.reduce((max, row) => Math.max(max, row.length), 0);
  // Row statuses belong to the transaction table (the first one).
  const hasHeader = safeIdx === 0 ? headerRows > 0 : true;
  const headerRow = hasHeader ? activeTable[0] ?? [] : [];
  const bodyRows = hasHeader ? activeTable.slice(1) : activeTable;
  const statuses = safeIdx === 0 ? rows : [];

  return (
    <div className="space-y-3">
      {tables.length > 1 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-neutral-500 dark:text-neutral-400">
            Detected Tables:
          </span>
          {tables.map((t, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => onSelectTable(idx)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                idx === safeIdx
                  ? "bg-blue-600 text-white"
                  : "border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
              }`}
            >
              Table {idx + 1} ({t.length} rows)
            </button>
          ))}
        </div>
      )}

      <div className="overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-xs dark:border-neutral-800 dark:bg-neutral-900">
        <div className="max-h-[70vh] overflow-auto">
          <table className="w-full border-collapse text-left text-xs">
            {headerRow.length > 0 && (
              <thead className="sticky top-0 z-10 border-b border-neutral-200 bg-neutral-50 dark:border-neutral-800 dark:bg-neutral-950">
                <tr>
                  <th className="w-12 px-3 py-2.5 text-[11px] font-medium text-neutral-400">
                    #
                  </th>
                  {Array.from({ length: colCount }, (_, cIdx) => (
                    <th
                      key={cIdx}
                      className="px-3 py-2.5 font-semibold text-neutral-800 dark:text-neutral-100"
                    >
                      {headerRow[cIdx] || `Col ${cIdx + 1}`}
                    </th>
                  ))}
                  {statuses.length > 0 && <th className="w-24 px-3 py-2.5" />}
                </tr>
              </thead>
            )}
            <tbody>
              {bodyRows.map((row, rIdx) => {
                const st = statuses[rIdx];
                const flagged = st?.status === "review" && !st.confirmed;
                return (
                  <tr
                    key={rIdx}
                    className={`border-b border-neutral-100 transition-colors last:border-b-0 dark:border-neutral-800/80 ${
                      flagged
                        ? "bg-amber-50/70 hover:bg-amber-50 dark:bg-amber-950/20"
                        : "hover:bg-neutral-50/80 dark:hover:bg-neutral-800/40"
                    }`}
                  >
                    <td className="px-3 py-2 font-mono text-[11px] text-neutral-400">
                      {rIdx + 1}
                    </td>
                    {Array.from({ length: colCount }, (_, cIdx) => (
                      <td
                        key={cIdx}
                        className="px-3 py-2 text-neutral-700 tabular-nums dark:text-neutral-200"
                      >
                        {row[cIdx] || ""}
                      </td>
                    ))}
                    {statuses.length > 0 && (
                      <td className="px-3 py-2 text-right">
                        <StatusBadge row={st} onClick={() => onReviewRow?.(rIdx)} />
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
