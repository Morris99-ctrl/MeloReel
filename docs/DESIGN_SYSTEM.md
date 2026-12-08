# MeloReel Design System

## Direction

The Velvet Vault interface uses a deep obsidian canvas, restrained elevated surfaces, hairline dividers and a consistent typography scale. Artwork remains the visual focus. Controls should be quiet until they are needed.

## Core tokens

| Token | Value | Use |
| --- | --- | --- |
| Canvas | `#0C0F14` | Main application and workspace background |
| Surface | `#141922` | Cards, panels and raised content |
| Music accent | `#63D6B0` | Music workspace and persistent music player |
| Cinema accent | `#E8A849` | Cinema workspace and movie actions |
| Primary text | `#F2F4F7` | Main labels and content |
| Muted text | `#9AA6B5` | Supporting information |
| Hairline border | `rgba(255, 255, 255, 0.07)` | Quiet panel separation |

## Implementation

- `meloreel.ui.theme` owns semantic palettes, the application stylesheet and workspace tagging.
- `install_application_theme()` installs the stylesheet at application startup. It is also safe to call from UI components created by tests.
- `apply_workspace_theme(widget, "music")` or `apply_workspace_theme(widget, "cinema")` tags a root widget. The stylesheet uses that property to apply the correct accent to focus rings, progress indicators and primary actions.
- The persistent music player keeps the Music accent even while Cinema is active.
- `meloreel.ui.icons.svg_icon()` renders bundled monochrome SVG artwork into tintable Qt icons. Icon markup is shipped with the application and does not require network access.

## Rules for subsequent UI work

1. Preserve stable object names where practical, and add tests for interactions when a widget's public behaviour changes.
2. Keep artwork and metadata readable. Accent colours are for emphasis, not large decorative surfaces.
3. Prefer context menus, compact toolbars and progressive disclosure over additional permanent rows of controls.
4. Keep media scanning, playback tracking and watch history in their existing services. Presentation changes must not duplicate those responsibilities.
5. Do not introduce runtime network dependencies or modify source media files for visual effects.
