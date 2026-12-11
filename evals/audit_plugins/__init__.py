"""Evaluation plugins for the student bundle protocol 1.3.1."""

def report(plugin, metrics, diagnostics, errors=()):
    return {"plugin_id": plugin, "plugin_version": "1.0.0", "input_schema_version": "1.3.1",
            "metrics": metrics, "diagnostics": diagnostics, "errors": list(errors)}
