//! Tauri shell. Table extraction runs in the bundled Python engine
//! (`engine/`, built by `scripts/build-engine.sh`); Rust only starts it,
//! keeps the result for the open document, and writes the exports.

pub mod batch;
pub mod engine;
pub mod exporter;
pub mod models;

use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem, Submenu};
use tauri::Emitter;

use models::DocumentSession;

pub struct AppSession {
    pub pdf_path: PathBuf,
    pub session: DocumentSession,
}

/// The statements open in the window. One PDF is a batch of one. Each slot is
/// filled when the engine has read that PDF; a slot whose PDF failed stays empty.
#[derive(Default)]
pub struct Batch {
    /// Changes whenever a new set of PDFs is opened, so a late result from an
    /// earlier set is dropped instead of landing in the new one.
    pub id: u64,
    pub slots: Vec<Option<AppSession>>,
}

#[derive(Default)]
pub struct AppState {
    pub batch: Mutex<Batch>,
}

fn lock(state: &AppState) -> Result<MutexGuard<'_, Batch>, String> {
    state.batch.lock().map_err(|_| "Session state lock poisoned".to_string())
}

/// The open statement number `doc` (the first one when not given).
fn doc_ref(batch: &Batch, doc: Option<usize>) -> Result<&AppSession, String> {
    let i = doc.unwrap_or(0);
    batch
        .slots
        .get(i)
        .and_then(|s| s.as_ref())
        .ok_or_else(|| "No PDF document is currently open".to_string())
}

/// Run the engine on one PDF and turn its JSON into the session the UI shows.
pub fn open_pdf_internal(pdf_path: &Path, engine: &engine::EngineCommand) -> Result<AppSession, String> {
    let result = engine.run(pdf_path)?;
    let file_name = pdf_path
        .file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_else(|| "document.pdf".to_string());
    let session = DocumentSession::from_engine(file_name, result)?;
    Ok(AppSession {
        pdf_path: pdf_path.to_path_buf(),
        session,
    })
}

#[tauri::command]
async fn open_pdf(
    path: String,
    app_handle: tauri::AppHandle,
    state: tauri::State<'_, AppState>,
) -> Result<DocumentSession, String> {
    let id = {
        let mut batch = lock(&state)?;
        batch.id += 1;
        batch.slots = vec![None];
        batch.id
    };
    read_batch_item(id, 0, path, app_handle, state).await
}

/// Start a new set of `count` statements; returns its id for `read_batch_item`.
#[tauri::command]
fn start_batch(count: usize, state: tauri::State<'_, AppState>) -> Result<u64, String> {
    let mut batch = lock(&state)?;
    batch.id += 1;
    batch.slots = (0..count).map(|_| None).collect();
    Ok(batch.id)
}

/// Read statement number `slot` of batch `batch_id`. The app reads a batch one
/// PDF at a time, so the user can review the first while the rest are read.
#[tauri::command]
async fn read_batch_item(
    batch_id: u64,
    slot: usize,
    path: String,
    app_handle: tauri::AppHandle,
    state: tauri::State<'_, AppState>,
) -> Result<DocumentSession, String> {
    let engine = engine::EngineCommand::for_app(&app_handle)?;
    // The engine takes seconds; run it off the main thread so the window stays responsive.
    let app_session = tauri::async_runtime::spawn_blocking(move || {
        open_pdf_internal(Path::new(&path), &engine)
    })
    .await
    .map_err(|e| format!("Engine task failed: {}", e))??;
    let session_clone = app_session.session.clone();
    let mut batch = lock(&state)?;
    if batch.id != batch_id {
        return Err("This set of statements was closed".to_string());
    }
    let cell = batch
        .slots
        .get_mut(slot)
        .ok_or_else(|| format!("Statement {} is not in this set", slot + 1))?;
    *cell = Some(app_session);
    Ok(session_clone)
}

/// Re-check the table after a fix on a review card. `table` is the whole
/// transaction table (header row first, when there is one) and `rows` the
/// engine's row list with the card's change applied, one entry per body row.
#[tauri::command]
async fn recheck_rows(
    table: Vec<Vec<String>>,
    rows: Vec<serde_json::Value>,
    doc: Option<usize>,
    app_handle: tauri::AppHandle,
    state: tauri::State<'_, AppState>,
) -> Result<DocumentSession, String> {
    let engine = engine::EngineCommand::for_app(&app_handle)?;
    let (payload, batch_id) = {
        let batch = lock(&state)?;
        let app_session = doc_ref(&batch, doc)?;
        let first = &app_session.session.engine;
        (serde_json::json!({
            "pdf": app_session.pdf_path,
            "tables": [table],
            "header_rows": first.get("header_rows").cloned().unwrap_or(serde_json::json!(0)),
            "rows": rows,
            "verification": first.get("verification").cloned().unwrap_or(serde_json::Value::Null),
        }), batch.id)
    };
    let result = tauri::async_runtime::spawn_blocking(move || engine.recheck(&payload))
        .await
        .map_err(|e| format!("Engine task failed: {}", e))??;
    let mut batch = lock(&state)?;
    if batch.id != batch_id {
        return Err("This statement was closed".to_string());
    }
    let app_session = batch
        .slots
        .get_mut(doc.unwrap_or(0))
        .and_then(|s| s.as_mut())
        .ok_or_else(|| "No PDF document is currently open".to_string())?;
    app_session.session.apply_recheck(result)?;
    Ok(app_session.session.clone())
}

#[tauri::command]
fn get_tsv(table_index: usize, doc: Option<usize>, state: tauri::State<'_, AppState>) -> Result<String, String> {
    let batch = lock(&state)?;
    let app_session = doc_ref(&batch, doc)?;
    let table = app_session
        .session
        .stitched_tables
        .get(table_index)
        .ok_or_else(|| format!("Table index {} out of bounds", table_index))?;
    Ok(exporter::build_tsv(table))
}

#[tauri::command]
fn export_table(
    table_index: usize,
    format: String,
    dest_path: String,
    doc: Option<usize>,
    state: tauri::State<'_, AppState>,
) -> Result<(), String> {
    let batch = lock(&state)?;
    let app_session = doc_ref(&batch, doc)?;
    let table = app_session
        .session
        .stitched_tables
        .get(table_index)
        .ok_or_else(|| format!("Table index {} out of bounds", table_index))?;

    let path = Path::new(&dest_path);
    match format.to_lowercase().as_str() {
        "csv" => exporter::write_csv(table, path),
        "xlsx" => exporter::write_xlsx(table, path, number_format(&app_session.session.engine), has_header(&app_session.session.engine)),
        other => Err(format!("Unsupported export format: {}", other)),
    }
}

#[tauri::command]
fn export_all_xlsx(dest_path: String, doc: Option<usize>, state: tauri::State<'_, AppState>) -> Result<(), String> {
    let batch = lock(&state)?;
    let app_session = doc_ref(&batch, doc)?;
    if app_session.session.stitched_tables.is_empty() {
        return Err("No tables to export".to_string());
    }
    exporter::write_xlsx_workbook(
        &app_session.session.stitched_tables,
        Path::new(&dest_path),
        number_format(&app_session.session.engine),
        has_header(&app_session.session.engine),
    )
}

/// The read statements of the open set, in `order` (slot numbers; the slot
/// order when empty), skipping slots that failed or have no table.
fn statements_in<'a>(batch: &'a Batch, order: &[usize]) -> Vec<(usize, batch::Statement<'a>)> {
    let all: Vec<usize> = (0..batch.slots.len()).collect();
    let order = if order.is_empty() { &all[..] } else { order };
    let mut seen = HashSet::new();
    order
        .iter()
        .filter(|&&i| seen.insert(i))
        .filter_map(|&i| {
            let s = batch.slots.get(i)?.as_ref()?;
            let table = s.session.stitched_tables.first()?;
            Some((i, batch::Statement { index: i, file_name: &s.session.file_name, table, engine: &s.session.engine }))
        })
        .collect()
}

/// Check that the read statements follow on from each other (`engine --sequence`):
/// order, and each closing balance against the next opening balance. Indexes in
/// the answer are slot numbers.
#[tauri::command]
async fn check_sequence(app_handle: tauri::AppHandle, state: tauri::State<'_, AppState>) -> Result<serde_json::Value, String> {
    let engine = engine::EngineCommand::for_app(&app_handle)?;
    let (payload, slots) = {
        let batch = lock(&state)?;
        let stmts = statements_in(&batch, &[]);
        let payload: Vec<serde_json::Value> =
            stmts.iter().map(|(_, s)| batch::sequence_input(s.file_name, s.engine)).collect();
        (serde_json::Value::Array(payload), stmts.iter().map(|(i, _)| *i).collect::<Vec<_>>())
    };
    let mut result = tauri::async_runtime::spawn_blocking(move || engine.sequence(&payload))
        .await
        .map_err(|e| format!("Engine task failed: {}", e))??;
    // Positions in the payload -> slot numbers.
    let to_slot = |v: &serde_json::Value| v.as_u64().and_then(|i| slots.get(i as usize)).map(|&s| serde_json::json!(s));
    if let Some(order) = result.get_mut("order").and_then(|o| o.as_array_mut()) {
        for v in order.iter_mut() {
            *v = to_slot(v).unwrap_or(serde_json::Value::Null);
        }
    }
    if let Some(seams) = result.get_mut("seams").and_then(|o| o.as_array_mut()) {
        for seam in seams.iter_mut() {
            for key in ["from", "to"] {
                if let Some(v) = seam.get(key).and_then(&to_slot) {
                    seam[key] = v;
                }
            }
        }
    }
    if let Some(list) = result.get("statements").and_then(|s| s.as_array()).cloned() {
        let mut by_slot = vec![serde_json::Value::Null; slots.iter().max().map_or(0, |m| m + 1)];
        for (k, v) in list.into_iter().enumerate() {
            if let Some(&s) = slots.get(k) {
                by_slot[s] = v;
            }
        }
        result["statements"] = serde_json::Value::Array(by_slot);
    }
    Ok(result)
}

/// Export every read statement of the open set, in `order` (slot numbers).
/// `mode` "each": one `format` file per statement into the folder `dest_path`,
/// named after its PDF and never overwriting a file; returns the paths written.
/// `mode` "combined": one file at `dest_path` with every statement's rows (and,
/// for xlsx, a sheet per statement and the sequence check in `sequence`).
#[tauri::command]
fn export_batch(
    mode: String,
    format: String,
    dest_path: String,
    order: Vec<usize>,
    sequence: Option<serde_json::Value>,
    state: tauri::State<'_, AppState>,
) -> Result<Vec<String>, String> {
    let batch = lock(&state)?;
    let stmts: Vec<batch::Statement> = statements_in(&batch, &order).into_iter().map(|(_, s)| s).collect();
    if stmts.is_empty() {
        return Err("No statements to export".to_string());
    }
    let format = format.to_lowercase();
    if format != "csv" && format != "xlsx" {
        return Err(format!("Unsupported export format: {}", format));
    }
    let dest = Path::new(&dest_path);
    match mode.as_str() {
        "each" => {
            if !dest.is_dir() {
                return Err(format!("{} is not a folder", dest.display()));
            }
            let mut used = HashSet::new();
            let mut written = vec![];
            for s in &stmts {
                let path = batch::unique_path(dest, &s.stem(), &format, &mut used);
                if format == "csv" {
                    exporter::write_csv(s.table, &path)?;
                } else {
                    exporter::write_xlsx(s.table, &path, number_format(s.engine), has_header(s.engine))?;
                }
                written.push(path.display().to_string());
            }
            Ok(written)
        }
        "combined" => {
            if format == "csv" {
                exporter::write_csv(&batch::combined_table(&stmts).0, dest)?;
            } else {
                exporter::write_xlsx_sheets(&batch::combined_sheets(&stmts, sequence.as_ref()), dest)?;
            }
            Ok(vec![dest_path])
        }
        other => Err(format!("Unsupported export mode: {}", other)),
    }
}

/// How the statement prints its numbers, as the engine's balance check found it
/// ("eu" means 1.234,56). XLSX export must read amounts the same way.
fn number_format(engine: &serde_json::Value) -> exporter::NumberFormat {
    exporter::NumberFormat::from_engine(
        engine
            .get("verification")
            .and_then(|v| v.get("number_format"))
            .and_then(|f| f.as_str()),
    )
}

/// Whether the table's first row is a header ("header_rows" from the engine).
/// Sessions without the field keep the old behaviour (bold first row).
fn has_header(engine: &serde_json::Value) -> bool {
    engine.get("header_rows").and_then(|h| h.as_u64()).map_or(true, |h| h > 0)
}

/// Opened only when someone clicks Buy me a coffee on the About page; the app
/// never asks or reminds. Fixed here, so the UI can't open any other address.
const SUPPORT_URL: &str = "https://buymeacoffee.com/sushi_samurai";

/// Opens the support page in the user's default browser. This is the app's only
/// link to the web, and it runs only when the user clicks it.
#[tauri::command]
fn open_support_page() -> Result<(), String> {
    std::process::Command::new("open")
        .arg(SUPPORT_URL)
        .spawn()
        .map(|_| ())
        .map_err(|e| format!("Couldn't open the browser: {}", e))
}

/// The macOS menu bar: Tauri's default menus, except that TableStitcher > About
/// opens the app's own About page (which has the support link) instead of the
/// system About panel.
fn app_menu<R: tauri::Runtime>(handle: &tauri::AppHandle<R>) -> tauri::Result<Menu<R>> {
    let about = MenuItem::with_id(handle, ABOUT_MENU_ID, "About TableStitcher", true, None::<&str>)?;
    let app_menu = Submenu::with_items(
        handle,
        "TableStitcher",
        true,
        &[
            &about,
            &PredefinedMenuItem::separator(handle)?,
            &PredefinedMenuItem::services(handle, None)?,
            &PredefinedMenuItem::separator(handle)?,
            &PredefinedMenuItem::hide(handle, None)?,
            &PredefinedMenuItem::hide_others(handle, None)?,
            &PredefinedMenuItem::show_all(handle, None)?,
            &PredefinedMenuItem::separator(handle)?,
            &PredefinedMenuItem::quit(handle, None)?,
        ],
    )?;
    // Without an Edit menu, Cmd+C / Cmd+V / Cmd+Z don't work in text fields on macOS.
    let edit_menu = Submenu::with_items(
        handle,
        "Edit",
        true,
        &[
            &PredefinedMenuItem::undo(handle, None)?,
            &PredefinedMenuItem::redo(handle, None)?,
            &PredefinedMenuItem::separator(handle)?,
            &PredefinedMenuItem::cut(handle, None)?,
            &PredefinedMenuItem::copy(handle, None)?,
            &PredefinedMenuItem::paste(handle, None)?,
            &PredefinedMenuItem::select_all(handle, None)?,
        ],
    )?;
    let window_menu = Submenu::with_items(
        handle,
        "Window",
        true,
        &[
            &PredefinedMenuItem::minimize(handle, None)?,
            &PredefinedMenuItem::maximize(handle, None)?,
            &PredefinedMenuItem::separator(handle)?,
            &PredefinedMenuItem::close_window(handle, None)?,
        ],
    )?;
    Menu::with_items(handle, &[&app_menu, &edit_menu, &window_menu])
}

const ABOUT_MENU_ID: &str = "about";

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(AppState::default())
        .menu(app_menu)
        .on_menu_event(|app, event| {
            if event.id() == ABOUT_MENU_ID {
                let _ = app.emit("show-about", ());
            }
        })
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .invoke_handler(tauri::generate_handler![
            open_pdf,
            start_batch,
            read_batch_item,
            recheck_rows,
            check_sequence,
            export_batch,
            get_tsv,
            export_table,
            export_all_xlsx,
            open_support_page,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
