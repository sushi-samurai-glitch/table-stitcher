//! Tauri shell. Table extraction runs in the bundled Python engine
//! (`engine/`, built by `scripts/build-engine.sh`); Rust only starts it,
//! keeps the result for the open document, and writes the exports.

pub mod engine;
pub mod exporter;
pub mod models;

use std::path::{Path, PathBuf};
use std::sync::Mutex;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem, Submenu};
use tauri::Emitter;

use models::DocumentSession;

pub struct AppSession {
    pub pdf_path: PathBuf,
    pub session: DocumentSession,
}

pub struct AppState {
    pub current: Mutex<Option<AppSession>>,
}

impl Default for AppState {
    fn default() -> Self {
        Self {
            current: Mutex::new(None),
        }
    }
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
    let engine = engine::EngineCommand::for_app(&app_handle)?;
    // The engine takes seconds; run it off the main thread so the window stays responsive.
    let app_session = tauri::async_runtime::spawn_blocking(move || {
        open_pdf_internal(Path::new(&path), &engine)
    })
    .await
    .map_err(|e| format!("Engine task failed: {}", e))??;
    let session_clone = app_session.session.clone();
    let mut guard = state
        .current
        .lock()
        .map_err(|_| "Session state lock poisoned".to_string())?;
    *guard = Some(app_session);
    Ok(session_clone)
}

/// Re-check the table after a fix on a review card. `table` is the whole
/// transaction table (header row first, when there is one) and `rows` the
/// engine's row list with the card's change applied, one entry per body row.
#[tauri::command]
async fn recheck_rows(
    table: Vec<Vec<String>>,
    rows: Vec<serde_json::Value>,
    app_handle: tauri::AppHandle,
    state: tauri::State<'_, AppState>,
) -> Result<DocumentSession, String> {
    let engine = engine::EngineCommand::for_app(&app_handle)?;
    let payload = {
        let guard = state
            .current
            .lock()
            .map_err(|_| "Session state lock poisoned".to_string())?;
        let app_session = guard
            .as_ref()
            .ok_or_else(|| "No PDF document is currently open".to_string())?;
        let first = &app_session.session.engine;
        serde_json::json!({
            "pdf": app_session.pdf_path,
            "tables": [table],
            "header_rows": first.get("header_rows").cloned().unwrap_or(serde_json::json!(0)),
            "rows": rows,
            "verification": first.get("verification").cloned().unwrap_or(serde_json::Value::Null),
        })
    };
    let result = tauri::async_runtime::spawn_blocking(move || engine.recheck(&payload))
        .await
        .map_err(|e| format!("Engine task failed: {}", e))??;
    let mut guard = state
        .current
        .lock()
        .map_err(|_| "Session state lock poisoned".to_string())?;
    let app_session = guard
        .as_mut()
        .ok_or_else(|| "No PDF document is currently open".to_string())?;
    app_session.session.apply_recheck(result)?;
    Ok(app_session.session.clone())
}

#[tauri::command]
fn get_tsv(table_index: usize, state: tauri::State<'_, AppState>) -> Result<String, String> {
    let guard = state
        .current
        .lock()
        .map_err(|_| "Session state lock poisoned".to_string())?;
    let app_session = guard
        .as_ref()
        .ok_or_else(|| "No PDF document is currently open".to_string())?;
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
    state: tauri::State<'_, AppState>,
) -> Result<(), String> {
    let guard = state
        .current
        .lock()
        .map_err(|_| "Session state lock poisoned".to_string())?;
    let app_session = guard
        .as_ref()
        .ok_or_else(|| "No PDF document is currently open".to_string())?;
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
fn export_all_xlsx(dest_path: String, state: tauri::State<'_, AppState>) -> Result<(), String> {
    let guard = state
        .current
        .lock()
        .map_err(|_| "Session state lock poisoned".to_string())?;
    let app_session = guard
        .as_ref()
        .ok_or_else(|| "No PDF document is currently open".to_string())?;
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
            recheck_rows,
            get_tsv,
            export_table,
            export_all_xlsx,
            open_support_page,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
