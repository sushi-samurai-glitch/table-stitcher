//! Runs PDFs through the same path as the app's `open_pdf` command (the
//! bundled engine, through Rust) and prints what the app would show.
//!
//! Usage: cargo run --release --example engine_dump -- <resources dir> <file.pdf> [...]
//! (<resources dir> is e.g. TableStitcher.app/Contents/Resources)
//! Prints one JSON object per line: {"pdf": ..., "tables": [[[cell]]]} or {"pdf": ..., "error": ...}

use std::path::Path;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() < 2 {
        eprintln!("usage: engine_dump <resources dir> <file.pdf> [<file.pdf> ...]");
        std::process::exit(2);
    }
    let engine = match table_stitcher_lib::engine::EngineCommand::from_env_or(Path::new(&args[0])) {
        Ok(e) => e,
        Err(e) => {
            eprintln!("{}", e);
            std::process::exit(1);
        }
    };
    for arg in &args[1..] {
        let line = match table_stitcher_lib::open_pdf_internal(Path::new(arg), &engine) {
            Ok(s) => serde_json::json!({ "pdf": arg, "tables": s.session.stitched_tables }),
            Err(e) => serde_json::json!({ "pdf": arg, "error": e }),
        };
        println!("{}", line);
    }
}
