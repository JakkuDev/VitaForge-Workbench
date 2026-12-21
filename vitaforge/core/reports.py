"""Human-readable Markdown and plain-text renderers for structured inspection results."""
from __future__ import annotations

from .inspections import KIND_LABELS

LEVEL_LABELS = {
    "supported": "SUPPORTED",
    "experimental": "EXPERIMENTAL",
    "unsupported": "UNSUPPORTED",
    "unknown": "UNKNOWN",
}
SEVERITY_LABELS = {
    "blocker": "BLOCKER",
    "warning": "WARNING",
    "info": "INFO",
    "pass": "PASS",
}


def _inline(value: object) -> str:
    """Keep untrusted names from breaking the surrounding Markdown layout."""
    return str(value).replace("\r", " ").replace("\n", " ").replace("`", "'")


def _code_block(text: str) -> list[str]:
    fence = "```"
    while fence in text:
        fence += "`"
    return [f"{fence}text", text, fence]


def render_markdown(result: dict) -> str:
    kind = result.get("kind", "unknown")
    artifact = result.get("artifact", {})
    lines = [
        f"# VitaForge inspection: {KIND_LABELS.get(kind, kind)}",
        "",
        f"- **Artifact:** `{_inline(artifact.get('name', 'unknown'))}`",
        f"- **Path:** `{_inline(artifact.get('path', ''))}`",
        f"- **Inspected:** {_inline(result.get('created_at', ''))}",
        f"- **Status:** {_inline(result.get('status', 'unknown'))}",
        "",
        "## Summary",
        "",
        str(result.get("summary", "")),
        "",
        "## Blockers",
        "",
    ]
    blockers = result.get("blockers", [])
    if blockers:
        lines += [f"- **BLOCKER:** {_inline(item)}" for item in blockers]
    else:
        lines.append("No blocking findings were recorded.")
    lines += ["", "## Compatibility findings", ""]
    findings = result.get("findings", [])
    if findings:
        for finding in findings:
            label = SEVERITY_LABELS.get(finding.get("severity"), str(finding.get("severity", "")).upper())
            lines.append(
                f"- **{label} — {_inline(finding.get('category', 'Finding'))}:** {_inline(finding.get('message', ''))}"
            )
    else:
        lines.append("No findings were recorded.")
    lines += ["", "## Capability status", ""]
    capabilities = result.get("capabilities", [])
    if capabilities:
        for capability in capabilities:
            label = LEVEL_LABELS.get(capability.get("level"), str(capability.get("level", "")).upper())
            lines.append(
                f"- **{label} — {_inline(capability.get('name', 'Capability'))}:** "
                f"{_inline(capability.get('detail', ''))}"
            )
    else:
        lines.append("No capability assessment was recorded.")
    lines += ["", "## Details", ""]
    lines += _code_block(str(result.get("details_text", "")))
    lines += ["", "## Limitations", ""]
    limitations = result.get("limitations", [])
    if limitations:
        lines += [f"- {_inline(item)}" for item in limitations]
    else:
        lines.append("No additional limitations were recorded.")
    lines.append("")
    return "\n".join(lines)


def render_text(result: dict) -> str:
    kind = result.get("kind", "unknown")
    artifact = result.get("artifact", {})
    lines = [
        "VitaForge inspection report",
        "===========================",
        f"Kind:       {KIND_LABELS.get(kind, kind)}",
        f"Artifact:   {artifact.get('name', 'unknown')}",
        f"Path:       {artifact.get('path', '')}",
        f"Inspected:  {result.get('created_at', '')}",
        f"Status:     {result.get('status', 'unknown')}",
        "",
        "SUMMARY",
        "-------",
        str(result.get("summary", "")),
        "",
        "BLOCKERS",
        "--------",
    ]
    blockers = result.get("blockers", [])
    if blockers:
        lines += [f"[BLOCKER] {item}" for item in blockers]
    else:
        lines.append("None recorded.")
    lines += ["", "COMPATIBILITY FINDINGS", "----------------------"]
    findings = result.get("findings", [])
    if findings:
        for finding in findings:
            label = SEVERITY_LABELS.get(finding.get("severity"), str(finding.get("severity", "")).upper())
            lines.append(f"[{label}] {finding.get('category', 'Finding')}: {finding.get('message', '')}")
    else:
        lines.append("None recorded.")
    lines += ["", "CAPABILITY STATUS", "-----------------"]
    capabilities = result.get("capabilities", [])
    if capabilities:
        for capability in capabilities:
            label = LEVEL_LABELS.get(capability.get("level"), str(capability.get("level", "")).upper())
            lines.append(f"[{label}] {capability.get('name', 'Capability')}: {capability.get('detail', '')}")
    else:
        lines.append("None recorded.")
    lines += ["", "DETAILS", "-------", str(result.get("details_text", "")), "", "LIMITATIONS", "-----------"]
    limitations = result.get("limitations", [])
    if limitations:
        lines += [f"- {item}" for item in limitations]
    else:
        lines.append("None recorded.")
    lines.append("")
    return "\n".join(lines)
