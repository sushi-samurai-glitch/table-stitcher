// Row-level review: which rows need a card, and the quick fixes a card offers.
// A fix returns the whole table and row list with the change applied; the app
// then sends both to the engine to re-run the balance checks.
import type { DocumentSession, EngineRow } from "../types/session";

export interface TableState {
  /** The whole transaction table, header row first when there is one. */
  table: string[][];
  /** One entry per body row. */
  rows: EngineRow[];
  headerRows: number;
}

export function tableState(session: DocumentSession): TableState {
  const table = (session.stitched_tables[0] ?? []).map((r) => [...r]);
  const headerRows = Math.min(session.engine?.header_rows ?? 0, table.length);
  const rows = (session.engine?.rows ?? []).map((r) => ({ ...r }));
  while (rows.length < table.length - headerRows) rows.push({ page: 0, y0: 0, y1: 0 });
  return { table, rows: rows.slice(0, table.length - headerRows), headerRows };
}

export function body(state: TableState): string[][] {
  return state.table.slice(state.headerRows);
}

/** A row gets a card when the checks flag it and the user hasn't said it's right. */
export function needsCard(row: EngineRow | undefined): boolean {
  return row?.status === "review" && !row.confirmed;
}

export function reviewIndexes(state: TableState): number[] {
  return state.rows.flatMap((r, i) => (needsCard(r) ? [i] : []));
}

/** For a row in an uncertain-join pair: the upper row's index, if it can be split. */
export function splitPairTop(state: TableState, i: number): number | null {
  if (state.rows[i]?.split) return i;
  if (i > 0 && state.rows[i - 1]?.split && state.rows[i - 1]?.join_uncertain) return i - 1;
  return null;
}

function clone(state: TableState): TableState {
  return {
    table: state.table.map((r) => [...r]),
    rows: state.rows.map((r) => ({ ...r })),
    headerRows: state.headerRows,
  };
}

function join(a: string, b: string): string {
  return [a.trim(), b.trim()].filter(Boolean).join(" ");
}

function clearJoin(row: EngineRow | undefined) {
  if (!row) return;
  delete row.join_uncertain;
  delete row.split;
}

/** Clear the uncertain-join question on row i and on the other row of its pair. */
function settleJoin(s: TableState, i: number) {
  const top = splitPairTop(s, i);
  const a = top ?? (s.rows[i - 1]?.join_uncertain ? i - 1 : i);
  clearJoin(s.rows[a]);
  if (s.rows[a + 1]?.join_uncertain) clearJoin(s.rows[a + 1]);
  if (a !== i) clearJoin(s.rows[i]);
}

/** Move the uncertain description line from the upper row of a pair to the row below. */
export function moveLineDown(state: TableState, i: number): TableState {
  const s = clone(state);
  const top = splitPairTop(s, i);
  if (top === null || top + 1 >= s.rows.length) return s;
  const split = s.rows[top].split!;
  const upper = s.table[s.headerRows + top];
  const lower = s.table[s.headerRows + top + 1];
  for (let k = 0; k < Math.max(upper.length, split.keep.length); k++) {
    const moved = split.move[k] ?? "";
    upper[k] = split.keep[k] ?? "";
    if (moved.trim()) lower[k] = join(moved, lower[k] ?? "");
  }
  settleJoin(s, top);
  delete s.rows[top].confirmed;
  delete s.rows[top + 1].confirmed;
  return s;
}

/** Keep the description line where the engine put it (the user checked the page). */
export function keepJoin(state: TableState, i: number): TableState {
  const s = clone(state);
  settleJoin(s, i);
  return s;
}

/** Join row i into the row above it: a transaction that was split in two. */
export function mergeWithAbove(state: TableState, i: number): TableState {
  if (i <= 0) return state;
  const s = clone(state);
  const above = s.table[s.headerRows + i - 1];
  const row = s.table[s.headerRows + i];
  const width = Math.max(above.length, row.length);
  for (let k = 0; k < width; k++) above[k] = join(above[k] ?? "", row[k] ?? "");
  s.table.splice(s.headerRows + i, 1);
  const a = s.rows[i - 1];
  const b = s.rows[i];
  const below = s.rows[i + 1];
  if (a.page === b.page) {
    a.y0 = Math.min(a.y0, b.y0);
    a.y1 = Math.max(a.y1, b.y1);
  }
  // The merged row no longer looks like any old crop (also across pages);
  // the re-check makes a fresh one if the row still needs review.
  delete a.crop;
  // Merging settles the pair (a, b), and the pair (b, below) too, since b's
  // split no longer describes the merged row. A row that is also the upper
  // or lower row of another pair keeps that pair.
  const aIsLowerOfPair = i >= 2 && !!s.rows[i - 2]?.split;
  if (a.split) {
    delete a.split;
    if (!aIsLowerOfPair) delete a.join_uncertain;
  }
  if (b.split && below && !below.split) clearJoin(below);
  delete a.confirmed;
  s.rows.splice(i, 1);
  return s;
}

/** Remove row i: a line that is not a transaction (a total, a note, a page footer). */
export function deleteRow(state: TableState, i: number): TableState {
  const s = clone(state);
  if (i < 0 || i >= s.rows.length) return s;
  s.table.splice(s.headerRows + i, 1);
  const above = s.rows[i - 1];
  const row = s.rows[i];
  const below = s.rows[i + 1];
  // A pair that this row was part of has nothing left to decide.
  if (above?.split && row.join_uncertain) {
    delete above.split;
    if (!(i >= 2 && s.rows[i - 2]?.split)) delete above.join_uncertain;
  }
  if (row.split && below && !below.split) clearJoin(below);
  s.rows.splice(i, 1);
  return s;
}

/** Swap the row's debit and credit cells. */
export function swapDebitCredit(state: TableState, i: number, debit: number, credit: number): TableState {
  const s = clone(state);
  const row = s.table[s.headerRows + i];
  while (row.length <= Math.max(debit, credit)) row.push("");
  [row[debit], row[credit]] = [row[credit], row[debit]];
  delete s.rows[i].confirmed;
  return s;
}

/** Replace the row's cells with the user's edits. */
export function editRow(state: TableState, i: number, cells: string[]): TableState {
  const s = clone(state);
  s.table[s.headerRows + i] = cells.map((c) => c.trim());
  delete s.rows[i].confirmed;
  return s;
}

/** The user says the row is right as printed (for example, the bank misprinted a balance). */
export function confirmRow(state: TableState, i: number): TableState {
  const s = clone(state);
  if (s.rows[i].join_uncertain) settleJoin(s, i);
  s.rows[i].confirmed = true;
  return s;
}
