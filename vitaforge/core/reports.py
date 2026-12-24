"""Human-readable Markdown and plain-text renderers for structured inspection results."""
from __future__ import annotations

import re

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


def _single_line(value: object) -> str:
    return str(value).replace("\r", " ").replace("\n", " ")


def _inline(value: object) -> str:
    """Render input-derived inline values as literal Markdown text."""
    punctuation = r"\`*_{}[]<>()#+-.!|&~:@"
    return "".join(f"&#{ord(ch)};" if ch in punctuation else ch for ch in _single_line(value))


def _code_span(value: object) -> str:
    return "`" + _single_line(value).replace("`", "'") + "`"


def _code_block(text: str) -> list[str]:
    longest = max((len(match[0]) for match in re.finditer(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"{fence}text", text, fence]


def render_markdown(result: dict) -> str:
    kind = result.get("kind", "unknown")
    artifact = result.get("artifact", {})
    lines = [
        f"# VitaForge inspection: {_inline(result.get('title') or KIND_LABELS.get(kind, kind))}",
        "",
        f"- **Artifact:** {_code_span(artifact.get('name', 'unknown'))}",
        f"- **Path:** {_code_span(artifact.get('path', ''))}",
        f"- **Inspected:** {_inline(result.get('created_at', ''))}",
        f"- **Status:** {_inline(result.get('status', 'unknown'))}",
        "",
        "## Summary",
        "",
        _inline(result.get("summary", "")),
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
                f"- **{_inline(label)} — {_inline(finding.get('category', 'Finding'))}:** {_inline(finding.get('message', ''))}"
            )
    else:
        lines.append("No findings were recorded.")
    lines += ["", "## Capability status", ""]
    capabilities = result.get("capabilities", [])
    if capabilities:
        for capability in capabilities:
            label = LEVEL_LABELS.get(capability.get("level"), str(capability.get("level", "")).upper())
            lines.append(
                f"- **{_inline(label)} — {_inline(capability.get('name', 'Capability'))}:** "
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
        f"Kind:       {result.get('title') or KIND_LABELS.get(kind, kind)}",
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
