wit_bindgen::generate!({ path: "wit", world: "panel-plugin" });

use craft::plugin::files;
use craft::plugin::types::{Datum, FieldFailure, PluginError, Value};
use craft::plugin::ui::{
    self, ButtonSpec, Column, Declarations, DockZone, Layout, Node, PanelSpec, SelectionMode,
    TableSpec, UiEvent, Widget,
};

struct Viewer;
const PANEL: &str = "report";
const NOTICE: &str = "Last exported file only. Check the name and mesh ID after each send.";

// Strict four-line ASCII format emitted by the desktop launcher. Never infer success
// from a prefix, a truncated record or the absence of a failed check.
fn parse(bytes: &[u8]) -> Option<(&str, &str, &str)> {
    if bytes.len() > 800 {
        return None;
    }
    let mut lines = std::str::from_utf8(bytes)
        .ok()?
        .strip_suffix('\n')?
        .split('\n');
    if lines.next()? != "MESH-CHECK/1" {
        return None;
    }
    let (status, file, summary) = (lines.next()?, lines.next()?, lines.next()?);
    let printable = |s: &str| !s.trim().is_empty() && s.bytes().all(|b| (32..=126).contains(&b));
    if !matches!(status, "ready" | "failed" | "needs_review" | "error")
        || !printable(file)
        || file.len() > 255
        || !printable(summary)
        || summary.len() > 512
        || lines.next().is_some()
    {
        return None;
    }
    Some((status, file, summary))
}

// The first part is the original human-readable summary. Recognize only
// known fields in new summaries, never a second verdict or file name.
fn rows<'a>(
    status: &'a str,
    file: &'a str,
    summary: &'a str,
    details: bool,
) -> Vec<(&'a str, &'a str)> {
    let mut result = vec![("Verdict", status), ("STL file", file)];
    for part in summary.splitn(20, " | ") {
        match part.split_once('=') {
            Some((key @ ("Run" | "Mesh" | "Spacing" | "Failed" | "Unresolved"), value)) => {
                result.push((key, value));
            }
            Some((
                key @ ("Triangles" | "Open edges" | "Abs. error" | "Tolerance" | "Holes" | "Hole 1"
                | "Hole 2" | "Hole 3" | "Hole 4" | "More"),
                value,
            )) => {
                if details {
                    result.push((key, value));
                }
            }
            _ => result.push(("Summary", part)),
        }
    }
    result
}

impl exports::craft::plugin::entry::Guest for Viewer {
    fn execute(entry: String, _: String) -> Result<String, PluginError> {
        if entry == "clear" {
            ui::clear_data(PANEL)?;
            return Ok(serde_json::json!({"status": "cleared"}).to_string());
        }
        if entry != "refresh" && entry != "details" {
            return Err(PluginError::InvalidInput(FieldFailure {
                field: "entry".into(),
                reason: "Use refresh, details or clear".into(),
            }));
        }
        let bytes = match files::read_file("reports", "mesh-check.txt") {
            Ok(data) => Some(data),
            Err(PluginError::InvalidInput(_)) => None,
            Err(e) => return Err(e),
        };
        // A missing or damaged file must overwrite any previous green result.
        let (status, file, summary) = match bytes {
            Some(ref data) => parse(data).unwrap_or((
                "unavailable",
                "-",
                "Invalid report. Run the desktop check again.",
            )),
            None => (
                "unavailable",
                "-",
                "No report. Send an STL to mesh-repair-view first.",
            ),
        };
        let expanded = entry == "details";
        let display = rows(status, file, summary, expanded);
        let mut cells = Vec::new();
        for (n, &(field, value)) in display.iter().enumerate() {
            for (key, text) in [
                ("id", n.to_string()),
                ("field", field.into()),
                ("value", value.into()),
            ] {
                cells.push(Datum {
                    path: format!("/rows/{n}/{key}"),
                    value: Value::Text(text),
                });
            }
        }
        ui::clear_data(PANEL)?;
        ui::set_data(PANEL, &cells)?;
        ui::show_panel(PANEL, true)?;
        let reply = if expanded {
            serde_json::json!({"status": status, "file": file, "summary": summary, "rows": display})
        } else {
            serde_json::json!({"status": status, "file": file, "summary": summary})
        };
        Ok(reply.to_string())
    }
}

impl exports::craft::plugin::ui_provider::Guest for Viewer {
    fn describe() -> Declarations {
        let columns = [("field", "Field"), ("value", "Result")].map(|(key, label)| Column {
            key: key.into(),
            label: label.into(),
            unit: None,
        });
        let nodes = [
            Widget::Group(vec![1, 2, 3]),
            Widget::Text(NOTICE.into()),
            Widget::Toolbar(
                [
                    ("Refresh report", "refresh"),
                    ("Details", "details"),
                    ("Clear panel", "clear"),
                ]
                .map(|(label, entry)| ButtonSpec {
                    label: label.into(),
                    entry: entry.into(),
                    icon: None,
                })
                .into(),
            ),
            Widget::Table(TableSpec {
                bind: "/rows".into(),
                row_id: "id".into(),
                columns: columns.into(),
                select: SelectionMode::None,
                on_select: None,
                on_edit: None,
            }),
        ]
        .into_iter()
        .map(|widget| Node { widget })
        .collect();
        let panel = PanelSpec {
            id: PANEL.into(),
            title: "Last STL check".into(),
            zones: vec![DockZone::Bottom, DockZone::Right],
            layout: Layout { root: 0, nodes },
        };
        Declarations {
            ui_version: 1,
            panels: vec![panel],
            workspaces: vec![],
        }
    }

    fn on_event(_: UiEvent) -> Result<(), PluginError> {
        Ok(())
    }
    fn on_enter(_: String) -> Result<(), PluginError> {
        Ok(())
    }
    fn on_exit(_: String) -> Result<(), PluginError> {
        Ok(())
    }
}

export!(Viewer);
