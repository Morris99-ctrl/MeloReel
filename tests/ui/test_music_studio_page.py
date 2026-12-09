from __future__ import annotations

import pytest
from PySide6.QtWebEngineCore import QWebEngineSettings

from meloreel.ui.studio.page import MusicStudioBridge, MusicStudioPage


def test_music_studio_bridge_validates_navigation_and_reports_audio_state() -> None:
    bridge = MusicStudioBridge()
    navigation: list[str] = []
    started: list[bool] = []
    stopped: list[bool] = []
    bridge.navigate_requested.connect(navigation.append)
    bridge.playback_started.connect(lambda: started.append(True))
    bridge.playback_stopped.connect(lambda: stopped.append(True))

    bridge.navigate("Music")
    bridge.navigate("Studio")
    bridge.navigate("https://example.com")
    bridge.navigate("file:///C:/private/audio.wav")
    bridge.playbackStarted()
    bridge.playbackStopped()

    assert navigation == ["Music", "Studio"]
    assert started == [True]
    assert stopped == [True]


@pytest.mark.ui
def test_music_studio_page_loads_bundled_local_assets_and_restricted_bridge(qtbot) -> None:
    page = MusicStudioPage()
    qtbot.addWidget(page)

    assert page.html_path.is_file()
    assert (page.html_path.parent / "studio.css").is_file()
    assert (page.html_path.parent / "studio.js").is_file()
    assert page.url().isLocalFile()

    html = page.html_path.read_text(encoding="utf-8")
    javascript = (page.html_path.parent / "studio.js").read_text(encoding="utf-8")
    stylesheet = (page.html_path.parent / "studio.css").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html
    assert page.settings().testAttribute(
        QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls
    ) is False
    assert page.settings().testAttribute(
        QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows
    ) is False
    assert "media-src 'self' blob:" in html
    assert "https://" not in html
    assert "http://" not in html
    assert "https://" not in javascript
    assert "http://" not in javascript
    assert "URL.revokeObjectURL" in javascript
    assert "pointercancel" in javascript
    assert "setInterval(scheduleSynth, 25)" in javascript
    assert "function scheduleRenderFrame()" in javascript
    assert javascript.count("window.requestAnimationFrame(renderFrame)") == 1
    assert "DynamicsCompressor" in javascript
    assert "https://" not in stylesheet
    assert "http://" not in stylesheet
    assert "http://" not in stylesheet

    qtbot.waitUntil(lambda: page.is_loaded, timeout=15000)

    ready = {"value": False}
    page.page().runJavaScript(
        'document.documentElement.dataset.bridgeReady === "true"',
        lambda value: ready.update(value=bool(value)),
    )
    qtbot.waitUntil(lambda: ready["value"], timeout=10000)

    api_ready = {"value": False}
    page.page().runJavaScript(
        'Boolean(window.meloreelStudio && '
        'typeof window.meloreelStudio.pause === "function" && '
        'typeof window.meloreelStudio.shutdown === "function")',
        lambda value: api_ready.update(value=bool(value)),
    )
    qtbot.waitUntil(lambda: api_ready["value"], timeout=5000)

    requested: list[str] = []
    page.navigate_requested.connect(requested.append)
    page.bridge.navigate("Music")
    page.bridge.navigate("Unknown")
    assert requested == ["Music"]

    page.shutdown()
