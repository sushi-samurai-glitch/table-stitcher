//! Runs several PDFs through the same path as the app's batch mode: each PDF
//! through the engine, the sequence check, then the combined and per-statement
//! exports into a folder.
//!
//! Usage: cargo run --example batch_dump -- <resources dir> <out dir> <a.pdf> <b.pdf> [...]
//! Prints the sequence check as JSON and the files it wrote.

use std::collections::HashSet;
use std::path::Path;

use table_stitcher_lib::{batch, engine::EngineCommand, exporter, open_pdf_internal};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() < 4 {
        eprintln!("usage: batch_dump <resources dir> <out dir> <a.pdf> <b.pdf> [...]");
        std::process::exit(2);
    }
    let engine = EngineCommand::from_env_or(Path::new(&args[0])).unwrap_or_else(|e| {
        eprintln!("{}", e);
        std::process::exit(1);
    });
    let out = Path::new(&args[1]);
    std::fs::create_dir_all(out).expect("out dir");
    let sessions: Vec<_> = args[2..]
        .iter()
        .filter_map(|p| match open_pdf_internal(Path::new(p), &engine) {
            Ok(s) => Some(s),
            Err(e) => {
                eprintln!("{}: {}", p, e);
                None
            }
        })
        .collect();
    let stmts: Vec<batch::Statement> = sessions
        .iter()
        .enumerate()
        .filter_map(|(index, s)| {
            Some(batch::Statement {
                index,
                file_name: &s.session.file_name,
                table: s.session.stitched_tables.first()?,
                engine: &s.session.engine,
            })
        })
        .collect();
    let payload: Vec<_> = stmts.iter().map(|s| batch::sequence_input(s.file_name, s.engine)).collect();
    let seq = engine.sequence(&serde_json::Value::Array(payload)).expect("sequence");
    println!("{}", serde_json::to_string_pretty(&seq).unwrap());

    let order: Vec<usize> = seq["order"].as_array().unwrap().iter().map(|v| v.as_u64().unwrap() as usize).collect();
    let ordered: Vec<batch::Statement> = order
        .iter()
        .map(|&i| batch::Statement { index: i, file_name: stmts[i].file_name, table: stmts[i].table, engine: stmts[i].engine })
        .collect();
    let combined = out.join("combined.xlsx");
    exporter::write_xlsx_sheets(&batch::combined_sheets(&ordered, Some(&seq)), &combined).expect("xlsx");
    exporter::write_csv(&batch::combined_table(&ordered).0, &out.join("combined.csv")).expect("csv");
    let mut used = HashSet::new();
    for s in &ordered {
        let p = batch::unique_path(out, &s.stem(), "csv", &mut used);
        exporter::write_csv(s.table, &p).expect("csv");
        println!("wrote {}", p.display());
    }
    println!("wrote {}", combined.display());
}
