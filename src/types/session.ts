/** What the engine says about one body row of the transaction table (engine/README.md). */
export type RowStatus = "ok" | "review" | "unverified";

export interface RowCrop {
  /** PNG data URL of a strip of the page around the row. */
  src: string;
  /** The strip's top and bottom, in PDF points from the top of the page. */
  top: number;
  bottom: number;
}

export interface EngineRow {
  page: number;
  y0: number;
  y1: number;
  status?: RowStatus;
  reason?: string;
  amount?: string | null;
  balance?: string | null;
  /** A description line sat evenly between this row and the next one. */
  join_uncertain?: boolean;
  /** On the upper row of such a pair: the row without that line, and the line. */
  split?: { keep: string[]; move: string[] };
  crop?: RowCrop;
  /** Set in the app: the user looked at this row and says it is right as printed. */
  confirmed?: boolean;
}

export interface Verification {
  number_format: string;
  columns: Record<string, string | number | null>;
  column_index?: {
    date: number | null;
    description: number | null;
    balance: number | null;
    amount: number | null;
    debit: number | null;
    credit: number | null;
  };
  opening_balance: string | null;
  closing_balance: string | null;
  closing_matches: boolean | null;
  /** Set when the table's last balance and the printed closing balance differ. */
  closing_mismatch?: { closing: string; table_end: string } | null;
  reconciled: boolean;
  rows: Record<RowStatus, number>;
  notes: string[];
}

export interface EngineResult {
  tables?: string[][][];
  header_rows?: number;
  rows?: EngineRow[];
  verification?: Verification;
  warnings?: string[];
  ocr_pages?: number[];
}

export interface DocumentSession {
  file_name: string;
  page_count: number;
  stitched_tables: string[][][];
  engine?: EngineResult;
}

/** How one statement leads into the next (engine/sequence.py). */
export type SeamStatus = "continues" | "gap" | "overlap" | "duplicate" | "unchecked";

export interface Seam {
  /** Statement numbers, in the order the files were opened. */
  from: number;
  to: number;
  status: SeamStatus;
  message: string;
  /** For a gap: next opening minus this closing. */
  difference: string | null;
}

export interface StatementSummary {
  name: string;
  opening: string | null;
  closing: string | null;
  first_date: string | null;
  last_date: string | null;
}

export interface SequenceResult {
  /** Statement numbers in statement order. */
  order: number[];
  ordered_by: "date" | "balance" | "input";
  reordered: boolean;
  /** One per statement number; null for a statement that couldn't be read. */
  statements: (StatementSummary | null)[];
  seams: Seam[];
  ok: boolean;
}
