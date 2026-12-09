from __future__ import annotations

import pytest

from meloreel.ui.web_shell import HtmlNavigationBridge, HtmlNavigationPanel


def test_html_navigation_bridge_only_emits_supported_pages() -> None:
    bridge = HtmlNavigationBridge()
    requested: list[str] = []
    toggles: list[bool] = []
    commands: list[bool] = []
    bridge.navigation_requested.connect(requested.append)
    bridge.toggle_requested.connect(lambda: toggles.append(True))
    bridge.command_palette_requested.connect(lambda: commands.append(True))

    bridge.navigate("Cinema")
    bridge.navigate("https://example.com")
    bridge.navigate("Unknown")
    bridge.toggleSidebar()
    bridge.openCommandPalette()

    assert requested == ["Cinema"]
    assert toggles == [True]
    assert commands == [True]


@pytest.mark.ui
def test_html_navigation_panel_loads_bundled_local_assets(qtbot) -> None:
    panel = HtmlNavigationPanel()
    qtbot.addWidget(panel)

    assert panel.html_path.is_file()
    html_source = panel.html_path.read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html_source
    assert "qrc:///qtwebchannel/qwebchannel.js" in html_source
    assert "https://" not in html_source
    assert (panel.html_path.parent / "tokens.css").is_file()
    assert (panel.html_path.parent / "shell.css").is_file()
    assert (panel.html_path.parent / "shell.js").is_file()
    tokens_source = (panel.html_path.parent / "tokens.css").read_text(encoding="utf-8")
    shell_css = (panel.html_path.parent / "shell.css").read_text(encoding="utf-8")
    home_css = (panel.html_path.parent / "home.css").read_text(encoding="utf-8")
    studio_css = (panel.html_path.parent / "studio.css").read_text(encoding="utf-8")
    assert "--shell-canvas: #0B0A10" in tokens_source
    assert "--shell-music: #FF6B4A" in tokens_source
    assert "--shell-cinema: #8B5CF6" in tokens_source
    assert "https://" not in tokens_source + shell_css + home_css + studio_css
    assert 'url("tokens.css")' in studio_css
    assert panel.url().isLocalFile()

    qtbot.waitUntil(lambda: panel.is_loaded, timeout=15000)

    assert panel.active_page == "Home"
    assert panel.width() == 220

    requested: list[str] = []
    toggles: list[bool] = []
    commands: list[bool] = []
    panel.navigation_requested.connect(requested.append)
    panel.toggle_requested.connect(lambda: toggles.append(True))
    panel.command_palette_requested.connect(lambda: commands.append(True))

    bridge_state = {"ready": False}

    def check_bridge() -> None:
        panel.page().runJavaScript(
            'document.documentElement.dataset.bridgeReady === "true"',
            lambda ready: bridge_state.update(ready=bool(ready)),
        )

    qtbot.waitUntil(
        lambda: (check_bridge(), bridge_state["ready"])[1],
        timeout=10000,
    )
    panel.page().runJavaScript(
        'document.querySelector(\'[data-page="Cinema"]\').click()'
    )
    qtbot.waitUntil(lambda: requested == ["Cinema"], timeout=5000)
    panel.page().runJavaScript(
        'document.getElementById("collapseButton").click()'
    )
    panel.page().runJavaScript(
        'document.getElementById("commandButton").click()'
    )
    qtbot.waitUntil(
        lambda: toggles == [True] and commands == [True],
        timeout=5000,
    )

    panel.request_navigation("Studio")
    assert requested == ["Cinema", "Studio"]

    panel.request_navigation("Not a page")
    assert requested == ["Cinema", "Studio"]

    panel.page().runJavaScript(
        'document.querySelector(\'[data-page="Studio"]\').click()'
    )
    qtbot.waitUntil(
        lambda: requested == ["Cinema", "Studio", "Studio"],
        timeout=5000,
    )

    panel.set_active_page("Studio")
    panel.set_collapsed(True)

    assert panel.active_page == "Studio"
    assert panel.collapsed is True
    assert panel.width() == 68

    panel.set_collapsed(False)
    assert panel.width() == 220
