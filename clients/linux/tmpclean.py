"""Imported by the tests: every temporary folder a test makes is removed when it ends, so that running them again and
again does not fill the disk."""
import atexit
import shutil
import tempfile

_mkdtemp = tempfile.mkdtemp


def _cleaned(*args, **kwargs):
    path = _mkdtemp(*args, **kwargs)
    atexit.register(shutil.rmtree, path, True)
    return path


tempfile.mkdtemp = _cleaned
