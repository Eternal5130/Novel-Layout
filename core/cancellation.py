from __future__ import annotations


class OperationCancelled(Exception):
    """Raised inside a worker loop when the user cancels a scan / layout task.

    Workers catch this and abandon the task silently (no result, no error
    dialog), distinguishing a deliberate cancel from a genuine failure.
    """
