"""Resource limits for inspecting untrusted local files."""
from dataclasses import dataclass

MIB = 1024 * 1024


@dataclass(frozen=True)
class Limits:
    """Bounded work performed while treating inputs as untrusted data."""

    max_executable_bytes: int = 128 * MIB
    max_import_libraries: int = 512
    max_imports_per_library: int = 4096
    max_imports_total: int = 32768
    max_archive_bytes: int = 512 * MIB
    max_archive_uncompressed_bytes: int = 512 * MIB
    max_archive_entries: int = 20_000
    max_archive_metadata_bytes: int = 8 * MIB
    max_archive_eboot_bytes: int = 64 * MIB
    max_manifest_bytes: int = 1 * MIB
    max_report_bytes: int = 16 * MIB
    max_config_bytes: int = 256 * 1024
    max_workspace_bytes: int = 512 * 1024
    max_source_entries: int = 40_000
    max_source_file_bytes: int = 2 * MIB
    max_source_asset_entries: int = 20_000
    max_source_image_bytes: int = 16 * MIB
    max_source_read_bytes: int = 128 * MIB


DEFAULT_LIMITS = Limits()


def human_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"
