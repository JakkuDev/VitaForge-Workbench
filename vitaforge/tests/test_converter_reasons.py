"""Why the converter could not use a file, as its reports word it. Needs none of the converter's packages."""
import unittest

from vitaforge.textures.reasons import failure_reason

PATH = r"C:\Users\someone\game\images\a.png"


class UnidentifiedImageError(OSError):
    """Stands in for Pillow's, which puts the whole path in its message."""


class FailureReasonTests(unittest.TestCase):
    def test_no_reason_carries_the_files_path(self):
        for error, reason in (
            (UnidentifiedImageError(f"cannot identify image file {PATH!r}"), "this is not an image that can be read."),
            (PermissionError(13, "Permission denied", PATH), "Permission denied"),
            (FileNotFoundError(2, "No such file or directory", PATH), "No such file or directory"),
        ):
            with self.subTest(type(error).__name__):
                self.assertEqual(failure_reason(error), reason)

    def test_other_errors_keep_their_message_or_name(self):
        self.assertEqual(failure_reason(OSError("image file is truncated")), "image file is truncated")
        self.assertEqual(failure_reason(ValueError("the picture is too large.")), "the picture is too large.")
        self.assertEqual(failure_reason(MemoryError()), "MemoryError")
