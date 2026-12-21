//! Starts the bundled Python engine and reads its one line of JSON.
//!
//! In the app bundle the engine is `Resources/engine/engine` (a PyInstaller
//! folder) and its models are `Resources/models`. Two environment variables
//! override that for development:
//! - `TABLE_STITCHER_ENGINE`: the engine executable to run instead.
//! - `TABLE_STITCHER_MODELS`: the Docling models folder (passed through).

use std::path::{Path, PathBuf};
use std::process::Command;

use tauri::Manager;

#[derive(Clone, Debug)]
pub struct EngineCommand {
    pub program: PathBuf,
    pub models: Option<PathBuf>,
}

impl EngineCommand {
    pub fn for_app(app: &tauri::AppHandle) -> Result<Self, String> {
        let resources = app
            .path()
            .resource_dir()
            .map_err(|e| format!("Can't find the app's resources: {}", e))?;
        Self::from_env_or(&resources)
    }

    /// Use the environment overrides, else the engine inside `resources`.
    pub fn from_env_or(resources: &Path) -> Result<Self, String> {
        let program = match std::env::var_os("TABLE_STITCHER_ENGINE") {
            Some(p) => PathBuf::from(p),
            None => resources.join("engine").join("engine"),
        };
        if !program.is_file() {
            return Err(format!(
                "The extraction engine is missing ({}). Build it with scripts/build-engine.sh.",
                program.display()
            ));
        }
        let models = match std::env::var_os("TABLE_STITCHER_MODELS") {
            Some(m) => Some(PathBuf::from(m)),
            None => {
                let m = resources.join("models");
                if m.is_dir() { Some(m) } else { None }
            }
        };
        Ok(Self { program, models })
    }

    /// Read one PDF: the full pipeline (models load, takes seconds).
    pub fn run(&self, pdf_path: &Path) -> Result<serde_json::Value, String> {
        self.exec(&[pdf_path.as_os_str()], None)
    }

    /// Re-run only the balance checks on a table the user fixed (`engine --recheck`,
    /// payload on stdin; see `engine.recheck`). Loads no model, so it is quick.
    pub fn recheck(&self, payload: &serde_json::Value) -> Result<serde_json::Value, String> {
        let input = serde_json::to_vec(payload).map_err(|e| e.to_string())?;
        self.exec(&[std::ffi::OsStr::new("--recheck")], Some(&input))
    }

    /// Check that several read statements follow on from each other (`engine --sequence`,
    /// statements on stdin; see `engine.sequence`). Loads no model.
    pub fn sequence(&self, payload: &serde_json::Value) -> Result<serde_json::Value, String> {
        let input = serde_json::to_vec(payload).map_err(|e| e.to_string())?;
        self.exec(&[std::ffi::OsStr::new("--sequence")], Some(&input))
    }

    fn exec(&self, args: &[&std::ffi::OsStr], stdin: Option<&[u8]>) -> Result<serde_json::Value, String> {
        use std::io::Write;
        use std::process::Stdio;

        let mut cmd = Command::new(&self.program);
        cmd.args(args)
            // Belt and braces: the engine already sets these, never download anything.
            .env("HF_HUB_OFFLINE", "1")
            .env("TRANSFORMERS_OFFLINE", "1")
            .env("HF_HUB_DISABLE_TELEMETRY", "1")
            .stdin(if stdin.is_some() { Stdio::piped() } else { Stdio::null() })
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        if let Some(models) = &self.models {
            cmd.env("TABLE_STITCHER_MODELS", models);
        }
        let mut child = cmd
            .spawn()
            .map_err(|e| format!("Couldn't start the extraction engine: {}", e))?;
        if let (Some(input), Some(mut pipe)) = (stdin, child.stdin.take()) {
            pipe.write_all(input)
                .map_err(|e| format!("Couldn't send the table to the engine: {}", e))?;
            // pipe drops here, closing stdin so the engine sees end of input
        }
        let output = child
            .wait_with_output()
            .map_err(|e| format!("The extraction engine stopped unexpectedly: {}", e))?;
        let stdout = String::from_utf8_lossy(&output.stdout);
        // The engine prints exactly one JSON line; take the last non-empty one
        // in case a library printed something before it.
        let line = stdout.lines().rev().find(|l| !l.trim().is_empty()).unwrap_or("");
        let value: serde_json::Value = serde_json::from_str(line).map_err(|_| {
            let stderr = String::from_utf8_lossy(&output.stderr);
            let tail: String = stderr.lines().rev().take(5).collect::<Vec<_>>().into_iter().rev().collect::<Vec<_>>().join("\n");
            format!("The extraction engine failed (exit {}). {}", output.status, tail)
        })?;
        if let Some(err) = value.get("error").and_then(|e| e.as_str()) {
            return Err(format!("Couldn't read this PDF: {}", err));
        }
        Ok(value)
    }
}
