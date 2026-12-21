use std::path::Path;

use rust_xlsxwriter::{Format, Workbook};

/// Formats a stitched table as clean tab-separated text for clipboard pasting into Excel/Numbers/Sheets.
pub fn build_tsv(table: &[Vec<String>]) -> String {
    table
        .iter()
        .map(|row| {
            row.iter()
                .map(|cell| {
                    cell.replace(['\t', '\r', '\n'], " ")
                        .trim()
                        .to_string()
                })
                .collect::<Vec<_>>()
                .join("\t")
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// Exports a stitched table as UTF-8 CSV using standard quoting.
pub fn write_csv(table: &[Vec<String>], dest_path: &Path) -> Result<(), String> {
    let mut writer = csv::Writer::from_path(dest_path)
        .map_err(|e| format!("Failed to create CSV file {}: {}", dest_path.display(), e))?;

    for row in table {
        writer
            .write_record(row)
            .map_err(|e| format!("Failed to write CSV record: {}", e))?;
    }

    writer
        .flush()
        .map_err(|e| format!("Failed to flush CSV file: {}", e))?;
    Ok(())
}

/// How a statement prints its numbers. The engine detects this
/// (`verification.number_format`); the exporter must read amounts the same way.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NumberFormat {
    /// `1,234.56`: comma groups thousands, dot is the decimal point.
    Us,
    /// `1.234,56` or `1 234,56`: dot or space groups thousands, comma is the decimal point.
    Eu,
    /// Not known: a cell becomes a number only when both readings agree or just one fits.
    Unknown,
}

impl NumberFormat {
    /// Reads the engine's `"us"` / `"eu"` value; anything else is `Unknown`.
    pub fn from_engine(value: Option<&str>) -> Self {
        match value {
            Some("eu") => NumberFormat::Eu,
            Some("us") => NumberFormat::Us,
            _ => NumberFormat::Unknown,
        }
    }
}

enum ParsedCell<'a> {
    Number(f64),
    Currency(f64, char),
    Percent(f64),
    Text(&'a str),
}

fn parse_excel_cell(raw: &str, fmt: NumberFormat) -> ParsedCell<'_> {
    let t = raw.trim();
    if t.is_empty() {
        return ParsedCell::Text("");
    }

    // Percentage (e.g. "12.5%", "-3%", "12,5 %")
    if let Some(body) = t.strip_suffix('%') {
        if let Some(val) = parse_plain_number(body, fmt) {
            return ParsedCell::Percent(val / 100.0);
        }
    }

    // A DR/CR suffix ("316.43 DR", "50.00 cr."): DR is money out, CR money in.
    let (body, dr_sign) = strip_dr_cr(t);
    // An ISO code in front or behind ("USD 50.00", "50.00 EUR"): the value as a plain number.
    let (body, coded) = strip_currency_code(body);

    // Currency (e.g. "$1,234.50", "-$45.00", "($45.00)", "€99,00", "£12.30", "₹1,234.56")
    if !coded {
        if let Some((val, sym)) = parse_currency_number(body, fmt) {
            return ParsedCell::Currency(val * dr_sign, sym);
        }
    }

    // Plain number (e.g. "42", "-1,200.50", "(15.00)", "1.234,56", "37,68-")
    if let Some(val) = parse_plain_number(body, fmt) {
        return ParsedCell::Number(val * dr_sign);
    }

    ParsedCell::Text(t)
}

/// "316.43 DR" -> ("316.43", -1.0); "50.00 CR" -> ("50.00", 1.0); anything else unchanged.
fn strip_dr_cr(t: &str) -> (&str, f64) {
    let trimmed = t.trim_end_matches('.').trim_end();
    if trimmed.len() > 2 && trimmed.is_char_boundary(trimmed.len() - 2) {
        let (rest, suffix) = trimmed.split_at(trimmed.len() - 2);
        let rest = rest.trim_end();
        if rest.ends_with(|c: char| c.is_ascii_digit() || c == ')') {
            match suffix.to_ascii_uppercase().as_str() {
                "DR" => return (rest, -1.0),
                "CR" => return (rest, 1.0),
                _ => {}
            }
        }
    }
    (t, 1.0)
}

const CURRENCY_CODES: [&str; 17] = [
    "EUR", "USD", "GBP", "CHF", "INR", "JPY", "CAD", "AUD", "NZD", "SGD", "HKD", "SEK", "NOK", "DKK",
    "PLN", "CZK", "ZAR",
];

/// "USD 50.00" or "50.00 USD" -> ("50.00", true).
fn strip_currency_code(t: &str) -> (&str, bool) {
    for code in CURRENCY_CODES {
        if let Some(rest) = t.strip_prefix(code) {
            return (rest.trim_start(), true);
        }
        if let Some(rest) = t.strip_suffix(code) {
            return (rest.trim_end(), true);
        }
    }
    (t, false)
}

fn parse_plain_number(s: &str, fmt: NumberFormat) -> Option<f64> {
    let t = s.trim();
    if t.is_empty() {
        return None;
    }
    let (negative, inner) = if t.starts_with('(') && t.ends_with(')') && t.len() > 2 {
        (true, t[1..t.len() - 1].trim())
    } else if let Some(rest) = t.strip_prefix('-') {
        (true, rest.trim())
    } else if let Some(rest) = t.strip_prefix('+') {
        (false, rest.trim())
    } else if let Some(rest) = t.strip_suffix('-') {
        // Trailing minus, common on German statements ("37,68-")
        (true, rest.trim())
    } else {
        (false, t)
    };

    if inner.is_empty() {
        return None;
    }

    let val = match fmt {
        NumberFormat::Us => parse_digits(inner, &[','], '.')?,
        NumberFormat::Eu => parse_digits(inner, &['.', ' ', '\u{a0}', '\u{202f}'], ',')?,
        NumberFormat::Unknown => {
            let us = parse_digits(inner, &[','], '.');
            let eu = parse_digits(inner, &['.', ' ', '\u{a0}', '\u{202f}'], ',');
            match (us, eu) {
                (Some(a), Some(b)) if a == b => a,
                (Some(a), None) => a,
                (None, Some(b)) => b,
                // "1.000" or "1,000" could be either: keep the text rather than guess.
                _ => return None,
            }
        }
    };
    Some(if negative { -val } else { val })
}

/// Strict number reading: digits with thousands groups of three after the first
/// group (Indian two-digit groups allowed with a decimal dot), then an optional decimal part. Anything else is not a number.
fn parse_digits(s: &str, group_seps: &[char], decimal: char) -> Option<f64> {
    let (int_part, frac_part) = match s.split_once(decimal) {
        Some((i, f)) => (i, Some(f)),
        None => (s, None),
    };
    if let Some(f) = frac_part {
        if f.is_empty() || !f.chars().all(|c| c.is_ascii_digit()) {
            return None;
        }
    }

    let groups: Vec<&str> = int_part.split(|c| group_seps.contains(&c)).collect();
    if groups.iter().any(|g| !g.chars().all(|c| c.is_ascii_digit())) {
        return None;
    }
    if groups.len() > 1 {
        let first = groups[0].len();
        let last = groups.len() - 1;
        // Groups of three; Indian statements group lakhs and crores in twos
        // ("1,23,456.00"), so with a decimal dot the middle groups may have two.
        let middle_ok = |g: &&str| g.len() == 3 || (decimal == '.' && g.len() == 2);
        if !(1..=3).contains(&first)
            || groups[last].len() != 3
            || !groups[1..last].iter().all(middle_ok)
        {
            return None;
        }
    }
    let digits: String = groups.concat();
    if digits.is_empty() {
        return None;
    }
    // Keep IDs like "00123" as text so they don't lose leading zeros.
    if digits.len() > 1 && digits.starts_with('0') {
        return None;
    }

    let normalized = match frac_part {
        Some(f) => format!("{}.{}", digits, f),
        None => digits,
    };
    normalized.parse().ok()
}

fn parse_currency_number(s: &str, fmt: NumberFormat) -> Option<(f64, char)> {
    let t = s.trim();
    let (paren_neg, core) = if t.starts_with('(') && t.ends_with(')') && t.len() > 2 {
        (true, t[1..t.len() - 1].trim())
    } else {
        (false, t)
    };

    let (sign_neg, after_sign) = if let Some(rest) = core.strip_prefix('-') {
        (true, rest.trim())
    } else if let Some(rest) = core.strip_prefix('+') {
        (false, rest.trim())
    } else {
        (false, core)
    };

    let is_sym = |c: char| matches!(c, '$' | '€' | '£' | '¥' | '₹');
    // Symbol in front ("€99,50") or behind ("99,50 €", common in Europe).
    let (sym, rest) = if let Some(c) = after_sign.chars().next().filter(|c| is_sym(*c)) {
        (c, after_sign[c.len_utf8()..].trim())
    } else if let Some(c) = after_sign.chars().last().filter(|c| is_sym(*c)) {
        (c, after_sign[..after_sign.len() - c.len_utf8()].trim())
    } else {
        return None;
    };

    let val = parse_plain_number(rest, fmt)?;
    // "(-$25.00)" is one negative written two ways, not a double negative.
    let total_neg = paren_neg || sign_neg;
    Some((if total_neg { -val } else { val }, sym))
}

/// Exports a single stitched table as `.xlsx` with a bold header row, auto-typed numeric/currency
/// cells, and auto-fitted column widths. `fmt` says how the statement prints its numbers;
/// `has_header` makes the first row a bold header (otherwise it is typed like the rest).
pub fn write_xlsx(
    table: &[Vec<String>],
    dest_path: &Path,
    fmt: NumberFormat,
    has_header: bool,
) -> Result<(), String> {
    write_xlsx_workbook(&[table.to_vec()], dest_path, fmt, has_header)
}

/// Exports one or more stitched tables into an `.xlsx` workbook (one worksheet per table).
pub fn write_xlsx_workbook(
    tables: &[Vec<Vec<String>>],
    dest_path: &Path,
    fmt: NumberFormat,
    has_header: bool,
) -> Result<(), String> {
    let many = tables.len() > 1;
    let sheets: Vec<Sheet> = tables
        .iter()
        .enumerate()
        .map(|(idx, table)| Sheet {
            name: many.then(|| format!("Table {}", idx + 1)),
            table: table.clone(),
            fmt,
            has_header,
        })
        .collect();
    write_xlsx_sheets(&sheets, dest_path)
}

/// One worksheet: its table, how its numbers are printed, and whether row 0 is a header.
pub struct Sheet {
    /// `None` keeps Excel's default name (Sheet1).
    pub name: Option<String>,
    pub table: Vec<Vec<String>>,
    pub fmt: NumberFormat,
    pub has_header: bool,
}

/// Writes a workbook with one worksheet per `Sheet`, each read with its own number format.
pub fn write_xlsx_sheets(sheets: &[Sheet], dest_path: &Path) -> Result<(), String> {
    let mut workbook = Workbook::new();

    let header_format = Format::new().set_bold();
    let usd_format = Format::new().set_num_format("$#,##0.00");
    let eur_format = Format::new().set_num_format("€#,##0.00");
    let gbp_format = Format::new().set_num_format("£#,##0.00");
    let jpy_format = Format::new().set_num_format("¥#,##0");
    let inr_format = Format::new().set_num_format("₹#,##0.00");
    let pct_format = Format::new().set_num_format("0.00%");

    for sheet in sheets {
        let (table, fmt, has_header) = (&sheet.table, sheet.fmt, sheet.has_header);
        let worksheet = workbook.add_worksheet();
        if let Some(name) = &sheet.name {
            worksheet
                .set_name(name)
                .map_err(|e| format!("XLSX sheet name error: {}", e))?;
        }

        for (row_idx, row) in table.iter().enumerate() {
            let r =
                u32::try_from(row_idx).map_err(|_| "Table exceeds Excel row limit".to_string())?;
            for (col_idx, cell) in row.iter().enumerate() {
                let c = u16::try_from(col_idx)
                    .map_err(|_| "Table exceeds Excel column limit".to_string())?;
                if row_idx == 0 && has_header {
                    worksheet
                        .write_string_with_format(r, c, cell.trim(), &header_format)
                        .map_err(|e| format!("XLSX write error: {}", e))?;
                    continue;
                }

                match parse_excel_cell(cell, fmt) {
                    ParsedCell::Number(val) => {
                        worksheet
                            .write_number(r, c, val)
                            .map_err(|e| format!("XLSX write number error: {}", e))?;
                    }
                    ParsedCell::Currency(val, sym) => {
                        let fmt = match sym {
                            '€' => &eur_format,
                            '£' => &gbp_format,
                            '¥' => &jpy_format,
                            '₹' => &inr_format,
                            _ => &usd_format,
                        };
                        worksheet
                            .write_number_with_format(r, c, val, fmt)
                            .map_err(|e| format!("XLSX write currency error: {}", e))?;
                    }
                    ParsedCell::Percent(val) => {
                        worksheet
                            .write_number_with_format(r, c, val, &pct_format)
                            .map_err(|e| format!("XLSX write percent error: {}", e))?;
                    }
                    ParsedCell::Text(text) => {
                        worksheet
                            .write_string(r, c, text)
                            .map_err(|e| format!("XLSX write string error: {}", e))?;
                    }
                }
            }
        }

        worksheet.autofit();
    }

    workbook
        .save(dest_path)
        .map_err(|e| format!("Failed to save XLSX file {}: {}", dest_path.display(), e))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builds_clean_tsv_and_writes_csv_and_xlsx() {
        let table = vec![
            vec!["Date".into(), "Description".into(), "Amount".into(), "Tax".into(), "Code".into()],
            vec![
                "2026-01-15".into(),
                "Coffee\tBeans".into(),
                "$1,234.50".into(),
                "8.5%".into(),
                "0042".into(),
            ],
            vec![
                "2026-01-16".into(),
                "Refund".into(),
                "($25.00)".into(),
                "0%".into(),
                "105".into(),
            ],
        ];

        let tsv = build_tsv(&table);
        assert_eq!(
            tsv,
            "Date\tDescription\tAmount\tTax\tCode\n2026-01-15\tCoffee Beans\t$1,234.50\t8.5%\t0042\n2026-01-16\tRefund\t($25.00)\t0%\t105"
        );

        let csv_path = std::env::temp_dir().join("tablestitcher_test_export.csv");
        write_csv(&table, &csv_path).expect("write_csv");
        let csv_content = std::fs::read_to_string(&csv_path).expect("read csv");
        let _ = std::fs::remove_file(&csv_path);
        assert!(csv_content.contains("\"$1,234.50\""));
        assert!(csv_content.contains("0042"));

        let xlsx_path = std::env::temp_dir().join("tablestitcher_test_export.xlsx");
        write_xlsx(&table, &xlsx_path, NumberFormat::Us, true).expect("write_xlsx");
        let xlsx_bytes = std::fs::read(&xlsx_path).expect("read xlsx");
        let _ = std::fs::remove_file(&xlsx_path);
        // Valid .xlsx is a ZIP archive starting with PK\x03\x04
        assert!(xlsx_bytes.starts_with(b"PK\x03\x04"));
        assert!(xlsx_bytes.len() > 1000);

        let multi_path = std::env::temp_dir().join("tablestitcher_test_multi.xlsx");
        let second_table = vec![
            vec!["A".into(), "B".into()],
            vec!["1".into(), "2".into()],
        ];
        write_xlsx_workbook(&[table, second_table], &multi_path, NumberFormat::Unknown, true).expect("write_xlsx_workbook");
        let multi_bytes = std::fs::read(&multi_path).expect("read multi xlsx");
        let _ = std::fs::remove_file(&multi_path);
        assert!(multi_bytes.starts_with(b"PK\x03\x04"));
        assert!(multi_bytes.len() > xlsx_bytes.len());
    }

    fn num(cell: &str, fmt: NumberFormat) -> Option<f64> {
        match parse_excel_cell(cell, fmt) {
            ParsedCell::Number(v) | ParsedCell::Currency(v, _) | ParsedCell::Percent(v) => Some(v),
            ParsedCell::Text(_) => None,
        }
    }

    #[test]
    fn reads_european_amounts_when_statement_is_eu() {
        let eu = NumberFormat::Eu;
        assert_eq!(num("1.105,30", eu), Some(1105.30));
        assert_eq!(num("1.651,71", eu), Some(1651.71));
        assert_eq!(num("258,25", eu), Some(258.25));
        assert_eq!(num("-37,68", eu), Some(-37.68));
        assert_eq!(num("37,68-", eu), Some(-37.68));
        assert_eq!(num("€99,50", eu), Some(99.50));
        assert_eq!(num("99,50 €", eu), Some(99.50));
        assert_eq!(num("1.000", eu), Some(1000.0));
        assert_eq!(num("1.234.567,89", eu), Some(1234567.89));
        assert_eq!(num("1 234,56", eu), Some(1234.56));
        assert_eq!(num("1\u{a0}234,56", eu), Some(1234.56));
        assert_eq!(num("12,5%", eu), Some(0.125));
        // Dates and IDs stay text
        assert_eq!(num("01.06.2026", eu), None);
        assert_eq!(num("0042", eu), None);
    }

    #[test]
    fn reads_us_amounts_when_statement_is_us() {
        let us = NumberFormat::Us;
        assert_eq!(num("1,234.50", us), Some(1234.50));
        assert_eq!(num("$1,234.50", us), Some(1234.50));
        assert_eq!(num("($25.00)", us), Some(-25.0));
        assert_eq!(num("1.000", us), Some(1.0));
        assert_eq!(num("1,234,567.89", us), Some(1234567.89));
        assert_eq!(num("258,25", us), None);
        assert_eq!(num("1,23,456.00", us), Some(123456.0));
        assert_eq!(num("12,34,56", us), None);
        assert_eq!(num("8.5%", us), Some(0.085));
        assert_eq!(num("0.75", us), Some(0.75));
    }

    #[test]
    fn unknown_format_keeps_ambiguous_cells_as_text() {
        let unk = NumberFormat::Unknown;
        assert_eq!(num("1.000", unk), None);
        assert_eq!(num("1,000", unk), None);
        assert_eq!(num("1,234.50", unk), Some(1234.50));
        assert_eq!(num("1.234,50", unk), Some(1234.50));
        assert_eq!(num("258,25", unk), Some(258.25));
        assert_eq!(num("12.50", unk), Some(12.50));
        assert_eq!(num("105", unk), Some(105.0));
        assert_eq!(NumberFormat::from_engine(Some("eu")), NumberFormat::Eu);
        assert_eq!(NumberFormat::from_engine(None), NumberFormat::Unknown);
    }

    #[test]
    fn signs_suffixes_and_codes() {
        let us = NumberFormat::Us;
        assert_eq!(num("(-$25.00)", us), Some(-25.0));
        assert_eq!(num("316.43 DR", us), Some(-316.43));
        assert_eq!(num("316.43 dr", us), Some(-316.43));
        assert_eq!(num("50.00 CR", us), Some(50.0));
        assert_eq!(num("50.00 CR.", us), Some(50.0));
        assert_eq!(num("USD 50.00", us), Some(50.0));
        assert_eq!(num("50.00 EUR", us), Some(50.0));
        assert_eq!(num("₹1,234.56", us), Some(1234.56));
        assert_eq!(num("1,234.56-", us), Some(-1234.56));
        assert_eq!(num("CARD", us), None);
        assert_eq!(num("ABCDR", us), None);
    }
}
