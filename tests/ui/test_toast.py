from __future__ import annotations

import pytest

from meloreel.ui.toast import ToastNotification


@pytest.mark.ui
def test_toast_displays_message_and_dismisses_automatically(qtbot) -> None:
    toast = ToastNotification()
    qtbot.addWidget(toast)

    toast.show_message("Scan complete.", timeout_ms=900)

    assert toast.isVisible()
    assert toast.message_label.text() == "Scan complete."
    assert toast._hide_timer.isActive()

    qtbot.waitUntil(lambda: not toast.isVisible(), timeout=1800)
