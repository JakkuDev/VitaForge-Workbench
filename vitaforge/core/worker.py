"""Generate a bounded result in a private job directory without modifying the project."""

import json
import sys
from pathlib import Path

from .limits import DEFAULT_LIMITS
from .projects import ProjectError, ProjectStore, atomic_write_text
from .service import InspectionService


def main(args: list[str]) -> int:
    project_root, kind, output = args
    try:
        store = ProjectStore()
        result = InspectionService(store).inspect(store.open(project_root), kind)
        payload = json.dumps({"result": result}, ensure_ascii=False, allow_nan=False)
        if len(payload.encode("utf-8")) > DEFAULT_LIMITS.max_report_bytes:
            raise ProjectError("Inspection result exceeds the local report size limit.")
    except (Exception, SystemExit) as exc:
        payload = json.dumps({"error": f"{type(exc).__name__}: {str(exc)[:2000]}"})
    atomic_write_text(Path(output), payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
