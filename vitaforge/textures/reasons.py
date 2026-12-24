"""Why a file failed, worded for the reports, which are meant to be shared."""


def failure_reason(exc: BaseException) -> str:
    """The reason without the file's full path, which Pillow and the system put in their messages."""
    # Matched by name so this module, and its tests, work without Pillow.
    if type(exc).__name__ == "UnidentifiedImageError":
        return "this is not an image that can be read."
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    return str(exc) or type(exc).__name__
