import type { Seam, SequenceResult } from "../types/session";

/** "2025-01-01".."2025-01-31" -> "1 Jan – 31 Jan 2025" in the user's locale. */
function formatPeriod(first: string, last: string): string {
  const d = (iso: string) => new Date(`${iso}T00:00:00`);
  const a = d(first);
  const b = d(last);
  const day = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" });
  const full = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
  return `${a.getFullYear() === b.getFullYear() ? day.format(a) : full.format(a)} – ${full.format(b)}`;
}

/** One opened PDF of a batch, as the sidebar shows it. */
export interface BatchItem {
  name: string;
  state: "queued" | "reading" | "ready" | "failed";
  /** Rows the balance checks flagged that the user hasn't settled. */
  flagged: number;
  /** The table's last balance doesn't reach the printed closing balance. */
  closingMismatch: boolean;
  error?: string;
}

interface BatchSidebarProps {
  items: BatchItem[];
  /** Statement numbers in the order to list them (statement order once known). */
  order: number[];
  active: number;
  sequence: SequenceResult | null;
  checkingSequence: boolean;
  onSelect: (index: number) => void;
}

const SEAM_LABEL: Record<Seam["status"], string> = {
  continues: "Balances follow on",
  gap: "Balances don't follow on",
  overlap: "Dates overlap",
  duplicate: "Same statement twice",
  unchecked: "Can't check this step",
};

function ItemBadge({ item }: { item: BatchItem }) {
  if (item.state === "queued") {
    return <span className="text-xs text-neutral-400">Waiting</span>;
  }
  if (item.state === "reading") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-neutral-500 dark:text-neutral-400">
        <span className="h-3 w-3 animate-spin rounded-full border-2 border-neutral-300 border-t-blue-600 dark:border-neutral-700 dark:border-t-blue-400" />
        Reading…
      </span>
    );
  }
  if (item.state === "failed") {
    return <span className="text-xs font-medium text-red-600 dark:text-red-400">Couldn’t read</span>;
  }
  if (item.flagged > 0) {
    return (
      <span className="text-xs font-medium text-amber-700 dark:text-amber-300">
        {item.flagged} {item.flagged === 1 ? "row" : "rows"} to review
      </span>
    );
  }
  if (item.closingMismatch) {
    return <span className="text-xs font-medium text-amber-700 dark:text-amber-300">Closing balance differs</span>;
  }
  return <span className="text-xs font-medium text-emerald-700 dark:text-emerald-300">All rows check out</span>;
}

function SeamRow({ seam }: { seam: Seam }) {
  const good = seam.status === "continues";
  const muted = seam.status === "unchecked";
  return (
    <li
      title={seam.message}
      className={`ml-3 flex items-start gap-2 border-l-2 py-1.5 pl-3 text-xs tabular-nums ${
        good
          ? "border-emerald-300 text-emerald-700 dark:border-emerald-800 dark:text-emerald-300"
          : muted
            ? "border-neutral-200 text-neutral-500 dark:border-neutral-700 dark:text-neutral-400"
            : "border-amber-400 text-amber-800 dark:border-amber-600 dark:text-amber-300"
      }`}
    >
      <span>
        {SEAM_LABEL[seam.status]}
        {seam.status === "gap" && seam.difference ? ` (off by ${seam.difference})` : ""}
      </span>
    </li>
  );
}

export function BatchSidebar({ items, order, active, sequence, checkingSequence, onSelect }: BatchSidebarProps) {
  const seamAfter = new Map<number, Seam>();
  for (const s of sequence?.seams ?? []) seamAfter.set(s.from, s);
  const problems = (sequence?.seams ?? []).filter((s) => s.status !== "continues");
  const done = items.filter((i) => i.state === "ready" || i.state === "failed").length;

  return (
    <aside className="w-full shrink-0 lg:sticky lg:top-28 lg:w-72 lg:self-start">
      <div className="rounded-2xl border border-neutral-200 bg-white p-3 dark:border-neutral-800 dark:bg-neutral-900">
        <div className="mb-2 flex items-baseline justify-between px-1">
          <h2 className="text-[13px] font-semibold text-neutral-800 dark:text-neutral-100">
            {items.length} statements
          </h2>
          {done < items.length && (
            <span className="text-xs text-neutral-400">
              {done} of {items.length} read
            </span>
          )}
        </div>

        <ol>
          {order.map((i, k) => {
            const item = items[i];
            if (!item) return null;
            const seam = seamAfter.get(i);
            const summary = sequence?.statements[i];
            const period =
              summary?.first_date && summary?.last_date ? formatPeriod(summary.first_date, summary.last_date) : null;
            return (
              <li key={i}>
                <button
                  type="button"
                  onClick={() => onSelect(i)}
                  disabled={item.state !== "ready" && item.state !== "failed"}
                  className={`flex w-full flex-col items-start gap-0.5 rounded-xl px-3 py-2 text-left transition disabled:cursor-default ${
                    i === active
                      ? "bg-blue-50 ring-1 ring-blue-200 dark:bg-blue-950/40 dark:ring-blue-900"
                      : "hover:bg-neutral-100 dark:hover:bg-neutral-800"
                  }`}
                >
                  <span className="w-full truncate text-[13px] font-medium text-neutral-800 dark:text-neutral-100" title={item.name}>
                    {item.name}
                  </span>
                  {period && <span className="text-xs text-neutral-400">{period}</span>}
                  <ItemBadge item={item} />
                </button>
                {seam && k < order.length - 1 && (
                  <ul>
                    <SeamRow seam={seam} />
                  </ul>
                )}
              </li>
            );
          })}
        </ol>

        <div className="mt-2 border-t border-neutral-100 px-1 pt-2 text-xs leading-normal text-neutral-500 dark:border-neutral-800 dark:text-neutral-400">
          {checkingSequence ? (
            <span>Checking that the statements follow on…</span>
          ) : !sequence ? (
            <span>Once every statement is read, each closing balance is checked against the next opening balance.</span>
          ) : problems.length === 0 ? (
            <span className="text-emerald-700 dark:text-emerald-300">
              Each statement opens where the one before it closes.
            </span>
          ) : (
            <ul className="space-y-1.5 tabular-nums text-amber-800 dark:text-amber-300">
              {problems.map((s) => (
                <li key={`${s.from}-${s.to}`}>{s.message}</li>
              ))}
            </ul>
          )}
          {sequence?.reordered && (
            <p className="mt-1.5">
              Listed in statement order ({sequence.ordered_by === "date" ? "by date" : "by following the balances"}), not
              the order you opened them in.
            </p>
          )}
        </div>
      </div>
    </aside>
  );
}
