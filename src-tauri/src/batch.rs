//! Several statements at once: one combined table, file names for one file per
//! statement, and the payload for the engine's sequence check.

use std::collections::HashSet;
use std::path::{Path, PathBuf};

use serde_json::Value;

use crate::exporter::{NumberFormat, Sheet};

/// One read statement, as the batch exports see it.
pub struct Statement<'a> {
    /// The statement's number in the sequence check (`order`, `from`, `to`).
    pub index: usize,
    pub file_name: &'a str,
    pub table: &'a [Vec<String>],
    pub engine: &'a Value,
}

impl Statement<'_> {
    fn has_header(&self) -> bool {
        self.engine.get("header_rows").and_then(|h| h.as_u64()).is_none_or(|h| h > 0)
            && !self.table.is_empty()
    }

    fn number_format(&self) -> NumberFormat {
        NumberFormat::from_engine(
            self.engine
                .get("verification")
                .and_then(|v| v.get("number_format"))
                .and_then(|f| f.as_str()),
        )
    }

    fn body(&self) -> &[Vec<String>] {
        if self.has_header() { &self.table[1..] } else { self.table }
    }

    fn header(&self) -> Option<Vec<String>> {
        self.has_header()
            .then(|| self.table[0].iter().map(|c| c.trim().to_string()).collect())
    }

    /// The column the engine read as `role` ("date", "description").
    fn column(&self, role: &str) -> Option<usize> {
        self.engine
            .get("verification")
            .and_then(|v| v.get("column_index"))
            .and_then(|c| c.get(role))
            .and_then(|k| k.as_u64())
            .map(|k| k as usize)
    }

    pub fn stem(&self) -> String {
        Path::new(self.file_name)
            .file_stem()
            .map(|s| s.to_string_lossy().into_owned())
            .unwrap_or_else(|| "statement".to_string())
    }
}

/// Every statement's rows in one table, with a first column naming the statement.
///
/// Statements with the same layout (the same header and number format) keep
/// their columns as printed. Statements from different layouts can't share
/// columns, so each row becomes Date, Description, Amount (money in positive)
/// and Balance, with the amount and balance the engine checked, written as
/// plain numbers (`-1234.56`).
pub fn combined_table(statements: &[Statement]) -> (Vec<Vec<String>>, NumberFormat) {
    let first = statements.first();
    let same_layout = first.is_none_or(|f| {
        f.header().is_some()
            && statements
                .iter()
                .all(|s| s.header() == f.header() && s.number_format() == f.number_format())
    });

    if let (true, Some(f)) = (same_layout, first) {
        let mut out = vec![std::iter::once("Statement".to_string()).chain(f.header().unwrap()).collect()];
        for s in statements {
            let name = s.stem();
            for row in s.body() {
                out.push(std::iter::once(name.clone()).chain(row.iter().cloned()).collect());
            }
        }
        return (out, f.number_format());
    }

    let mut out: Vec<Vec<String>> = vec![["Statement", "Date", "Description", "Amount", "Balance"]
        .iter()
        .map(|h| h.to_string())
        .collect()];
    for s in statements {
        let name = s.stem();
        let meta = s.engine.get("rows").and_then(|r| r.as_array());
        let (date, desc) = (s.column("date"), s.column("description"));
        for (i, row) in s.body().iter().enumerate() {
            let cell = |k: Option<usize>| k.and_then(|k| row.get(k)).cloned().unwrap_or_default();
            let num = |key: &str| {
                meta.and_then(|m| m.get(i))
                    .and_then(|r| r.get(key))
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string()
            };
            out.push(vec![name.clone(), cell(date), cell(desc), num("amount"), num("balance")]);
        }
    }
    (out, NumberFormat::Us)
}

/// The combined workbook: all statements on the first sheet, then one sheet per
/// statement as printed, then the checks (when the sequence check ran).
pub fn combined_sheets(statements: &[Statement], sequence: Option<&Value>) -> Vec<Sheet> {
    let (table, fmt) = combined_table(statements);
    let mut sheets = vec![Sheet { name: Some("All statements".into()), table, fmt, has_header: true }];
    let mut used: HashSet<String> = HashSet::from(["all statements".to_string(), "checks".to_string()]);
    for s in statements {
        sheets.push(Sheet {
            name: Some(sheet_name(&s.stem(), &mut used)),
            table: s.table.to_vec(),
            fmt: s.number_format(),
            has_header: s.has_header(),
        });
    }
    if let Some(seq) = sequence {
        sheets.push(Sheet { name: Some("Checks".into()), table: checks_table(statements, seq), fmt: NumberFormat::Us, has_header: true });
    }
    sheets
}

/// The sequence check as a table: each statement in order, then each step between two.
fn checks_table(statements: &[Statement], seq: &Value) -> Vec<Vec<String>> {
    let s = |v: Option<&Value>| v.and_then(|v| v.as_str()).unwrap_or("").to_string();
    let mut out = vec![vec!["Statement".into(), "First date".into(), "Last date".into(),
                            "Opening balance".into(), "Closing balance".into(), "Rows".into(), "Rows to review".into()]];
    let summaries = seq.get("statements").and_then(|v| v.as_array());
    let by_index = |i: usize| statements.iter().find(|st| st.index == i);
    // `statements` is already in the order to export; list them that way.
    for st in statements {
        let sum = summaries.and_then(|a| a.get(st.index));
        let rows = st.engine.get("rows").and_then(|r| r.as_array());
        let review = rows.map_or(0, |r| {
            r.iter()
                .filter(|r| r.get("status").and_then(|s| s.as_str()) == Some("review")
                    && r.get("confirmed").and_then(|c| c.as_bool()) != Some(true))
                .count()
        });
        out.push(vec![
            st.stem(),
            s(sum.and_then(|v| v.get("first_date"))),
            s(sum.and_then(|v| v.get("last_date"))),
            s(sum.and_then(|v| v.get("opening"))),
            s(sum.and_then(|v| v.get("closing"))),
            st.body().len().to_string(),
            review.to_string(),
        ]);
    }
    if let Some(seams) = seq.get("seams").and_then(|v| v.as_array()) {
        if !seams.is_empty() {
            out.push(vec![]);
            out.push(vec!["Between statements".into(), "Result".into(), "Details".into()]);
            for seam in seams {
                let name = |k: &str| {
                    seam.get(k)
                        .and_then(|i| i.as_u64())
                        .and_then(|i| by_index(i as usize))
                        .map(|st| st.stem())
                        .unwrap_or_default()
                };
                out.push(vec![
                    format!("{} → {}", name("from"), name("to")),
                    s(seam.get("status")),
                    s(seam.get("message")),
                ]);
            }
        }
    }
    out
}

/// An Excel sheet name: at most 31 characters, none of []:*?/\, unique in the workbook.
fn sheet_name(stem: &str, used: &mut HashSet<String>) -> String {
    let clean: String = stem
        .chars()
        .map(|c| if "[]:*?/\\".contains(c) { '_' } else { c })
        .collect::<String>()
        .trim_matches('\'')
        .to_string();
    let clean = if clean.trim().is_empty() { "Statement".to_string() } else { clean };
    let mut n = 1;
    loop {
        let suffix = if n == 1 { String::new() } else { format!(" ({})", n) };
        let base: String = clean.chars().take(31 - suffix.chars().count()).collect();
        let name = format!("{}{}", base, suffix);
        if used.insert(name.to_lowercase()) {
            return name;
        }
        n += 1;
    }
}

/// A path in `dir` for `stem.ext` that no file has and this export hasn't used:
/// "March.xlsx", then "March (2).xlsx". Existing files are never overwritten.
pub fn unique_path(dir: &Path, stem: &str, ext: &str, used: &mut HashSet<PathBuf>) -> PathBuf {
    let mut n = 1;
    loop {
        let name = if n == 1 { format!("{}.{}", stem, ext) } else { format!("{} ({}).{}", stem, n, ext) };
        let path = dir.join(name);
        if !path.exists() && used.insert(path.clone()) {
            return path;
        }
        n += 1;
    }
}

/// What the engine's sequence check needs from one statement: its table, row
/// numbers and verification block, without the page crops (images, large).
pub fn sequence_input(file_name: &str, engine: &Value) -> Value {
    let rows: Vec<Value> = engine
        .get("rows")
        .and_then(|r| r.as_array())
        .map(|rows| {
            rows.iter()
                .map(|r| {
                    let mut r = r.clone();
                    if let Some(o) = r.as_object_mut() {
                        o.remove("crop");
                    }
                    r
                })
                .collect()
        })
        .unwrap_or_default();
    serde_json::json!({
        "name": file_name,
        "result": {
            "tables": engine.get("tables").cloned().unwrap_or(Value::Array(vec![])),
            "header_rows": engine.get("header_rows").cloned().unwrap_or(Value::from(0)),
            "rows": rows,
            "verification": engine.get("verification").cloned().unwrap_or(Value::Null),
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn t(rows: &[&[&str]]) -> Vec<Vec<String>> {
        rows.iter().map(|r| r.iter().map(|c| c.to_string()).collect()).collect()
    }

    #[test]
    fn same_layout_keeps_columns() {
        let a = t(&[&["Date", "Details", "Amount", "Balance"], &["01/01", "SHOP", "-1,000.00", "5.00"]]);
        let b = t(&[&["Date", "Details", "Amount", "Balance"], &["01/02", "PAY", "10.00", "15.00"]]);
        let e = json!({"header_rows": 1, "verification": {"number_format": "us"}});
        let (table, fmt) = combined_table(&[
            Statement { index: 0, file_name: "jan.pdf", table: &a, engine: &e },
            Statement { index: 1, file_name: "feb.pdf", table: &b, engine: &e },
        ]);
        assert_eq!(fmt, NumberFormat::Us);
        assert_eq!(table[0], vec!["Statement", "Date", "Details", "Amount", "Balance"]);
        assert_eq!(table[1], vec!["jan", "01/01", "SHOP", "-1,000.00", "5.00"]);
        assert_eq!(table[2][0], "feb");
        assert_eq!(table.len(), 3);
    }

    #[test]
    fn different_layouts_use_checked_numbers() {
        let a = t(&[&["Date", "Details", "Amount", "Balance"], &["01/01", "SHOP", "-1.000,00", "5,00"]]);
        let b = t(&[&["Booked", "Text", "Out", "In", "Bal"], &["02/01", "PAY", "", "10.00", "15.00"]]);
        let ea = json!({"header_rows": 1, "rows": [{"amount": "-1000.00", "balance": "5.00"}],
                        "verification": {"number_format": "eu", "column_index": {"date": 0, "description": 1}}});
        let eb = json!({"header_rows": 1, "rows": [{"amount": "10.00", "balance": "15.00"}],
                        "verification": {"number_format": "us", "column_index": {"date": 0, "description": 1}}});
        let (table, fmt) = combined_table(&[
            Statement { index: 0, file_name: "a.pdf", table: &a, engine: &ea },
            Statement { index: 1, file_name: "b.pdf", table: &b, engine: &eb },
        ]);
        assert_eq!(fmt, NumberFormat::Us);
        assert_eq!(table[0], vec!["Statement", "Date", "Description", "Amount", "Balance"]);
        assert_eq!(table[1], vec!["a", "01/01", "SHOP", "-1000.00", "5.00"]);
        assert_eq!(table[2], vec!["b", "02/01", "PAY", "10.00", "15.00"]);
    }

    #[test]
    fn checks_sheet_names_statements_by_their_number() {
        let a = t(&[&["Date", "Amount", "Balance"], &["01/03", "1.00", "2.00"]]);
        let b = t(&[&["Date", "Amount", "Balance"], &["01/01", "1.00", "2.00"]]);
        let e = json!({"header_rows": 1});
        // Opened as [march, january]; exported in statement order.
        let stmts = [
            Statement { index: 1, file_name: "january.pdf", table: &b, engine: &e },
            Statement { index: 0, file_name: "march.pdf", table: &a, engine: &e },
        ];
        let seq = json!({"order": [1, 0], "statements": [{"opening": "9.00"}, {"opening": "1.00"}],
                         "seams": [{"from": 1, "to": 0, "status": "gap", "message": "m"}]});
        let table = checks_table(&stmts, &seq);
        assert_eq!(table[1][0], "january");
        assert_eq!(table[1][3], "1.00");
        assert_eq!(table[2][0], "march");
        assert_eq!(table.last().unwrap()[0], "january → march");
    }

    #[test]
    fn sheet_names_are_valid_and_unique() {
        let mut used = HashSet::new();
        assert_eq!(sheet_name("Statement [March]: 2025/03", &mut used), "Statement _March__ 2025_03");
        let long = "a".repeat(40);
        assert_eq!(sheet_name(&long, &mut used).chars().count(), 31);
        let again = sheet_name(&long, &mut used);
        assert!(again.ends_with(" (2)") && again.chars().count() == 31);
    }

    #[test]
    fn unique_paths_never_overwrite() {
        let dir = std::env::temp_dir().join("tablestitcher_batch_test");
        let _ = std::fs::create_dir_all(&dir);
        std::fs::write(dir.join("march.csv"), "x").unwrap();
        let mut used = HashSet::new();
        assert_eq!(unique_path(&dir, "march", "csv", &mut used), dir.join("march (2).csv"));
        assert_eq!(unique_path(&dir, "march", "csv", &mut used), dir.join("march (3).csv"));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn sequence_input_drops_crops() {
        let e = json!({"tables": [[["a"]]], "header_rows": 0, "rows": [{"amount": "1.00", "crop": {"src": "data:..."}}]});
        let v = sequence_input("a.pdf", &e);
        assert!(v["result"]["rows"][0].get("crop").is_none());
        assert_eq!(v["result"]["rows"][0]["amount"], "1.00");
    }
}
