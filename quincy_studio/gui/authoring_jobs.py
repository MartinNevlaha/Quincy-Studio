"""Run local model and audio work away from the Qt event loop."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from quincy_formats.errors import QuincyError

AUTHORING_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="quincy-authoring")


def bind_authoring_job(widget, button, status, *, success, finished=None, failure="Export sa nepodaril."):
    from PySide6.QtCore import QTimer

    timer = QTimer(widget)
    timer.setInterval(100)
    pending = None

    def finish():
        nonlocal pending
        if pending is None or not pending.done():
            return
        completed, pending = pending, None
        timer.stop()
        button.setEnabled(True)
        try:
            result = completed.result()
        except KeyError as exc:
            status.setText(f"V lokálnom modeli chýba požadovaná kresba. {exc}")
        except (QuincyError, OSError, ImportError, ValueError, RuntimeError) as exc:
            status.setText(f"{failure} {exc}".strip())
        else:
            status.setText(success(result))
        finally:
            if finished is not None:
                finished()

    def start(task, message):
        nonlocal pending
        button.setEnabled(False)
        status.setText(message)
        pending = AUTHORING_EXECUTOR.submit(task)
        timer.start()

    timer.timeout.connect(finish)
    return start
