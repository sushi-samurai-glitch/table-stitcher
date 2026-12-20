use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct WordBox {
    pub text: String,
    pub x: f32,          // 0.0 (left) .. 1.0 (right)
    pub y: f32,          // 0.0 (top)  .. 1.0 (bottom)
    pub width: f32,
    pub height: f32,
    pub confidence: f32, // 1.0 for native vector text; Vision score for OCR
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub enum ExtractionSource {
    NativeVector,
    AppleVisionOcr,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct PageTable {
    pub page_index: usize,          // 0-based
    pub source: ExtractionSource,
    pub headers: Vec<String>,
    pub rows: Vec<Vec<String>>,
    pub column_x_centers: Vec<f32>, // Normalized X centers for drift detection
    #[serde(default)]
    pub extra_tables: Vec<PageTable>,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
#[serde(tag = "type")]
pub enum SeamAction {
    Merge,
    DropRepeatedHeader { header_rows: usize },
    FuseSplitRow,
    KeepSeparate,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct SanityWarning {
    pub row_index: usize,
    pub col_index: Option<usize>,
    pub message: String,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct PageSeam {
    pub seam_id: String,            // e.g., "p0-p1"
    pub upper_page: usize,
    pub lower_page: usize,
    pub upper_crop_base64: String,  // Bottom 22% of upper page as PNG data URL
    pub lower_crop_base64: String,  // Top 22% of lower page as PNG data URL
    pub upper_tail_rows: Vec<Vec<String>>,
    pub lower_head_rows: Vec<Vec<String>>,
    pub suggested_action: SeamAction,
    pub active_action: SeamAction,
    pub column_drift_warning: bool,
    pub column_mapping: Vec<Option<usize>>, // Maps lower_page col idx -> upper_page col idx
    pub warnings: Vec<SanityWarning>,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
pub struct DocumentSession {
    pub file_name: String,
    pub page_count: usize,
    pub pages: Vec<PageTable>,
    pub seams: Vec<PageSeam>,
    pub stitched_tables: Vec<Vec<Vec<String>>>,
    /// The engine's full JSON (row statuses, verification block, warnings),
    /// for the row-level review in Phase 5.
    #[serde(default)]
    pub engine: serde_json::Value,
}

impl DocumentSession {
    /// Build the session from the engine's output. `pages` and `seams` stay
    /// empty: the engine stitches pages itself, so there are no seams to review.
    pub fn from_engine(file_name: String, engine: serde_json::Value) -> Result<Self, String> {
        let stitched_tables: Vec<Vec<Vec<String>>> = serde_json::from_value(
            engine.get("tables").cloned().unwrap_or(serde_json::Value::Array(vec![])),
        )
        .map_err(|e| format!("Unexpected engine output: {}", e))?;
        let page_count = engine
            .get("rows")
            .and_then(|r| r.as_array())
            .map(|rows| {
                rows.iter()
                    .filter_map(|r| r.get("page").and_then(|p| p.as_u64()))
                    .max()
                    .unwrap_or(0) as usize
            })
            .unwrap_or(0);
        Ok(Self {
            file_name,
            page_count,
            pages: vec![],
            seams: vec![],
            stitched_tables,
            engine,
        })
    }

    /// Take a re-check result: the fixed table and fresh row statuses replace
    /// the old ones; everything else from the first read (warnings, OCR pages) stays.
    pub fn apply_recheck(&mut self, recheck: serde_json::Value) -> Result<(), String> {
        let tables: Vec<Vec<Vec<String>>> = serde_json::from_value(
            recheck.get("tables").cloned().unwrap_or(serde_json::Value::Array(vec![])),
        )
        .map_err(|e| format!("Unexpected engine output: {}", e))?;
        if !self.engine.is_object() {
            self.engine = serde_json::json!({});
        }
        for key in ["tables", "rows", "verification"] {
            if let Some(v) = recheck.get(key) {
                self.engine[key] = v.clone();
            }
        }
        self.stitched_tables = tables;
        Ok(())
    }
}

