# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

ImproTron is a Windows PySide6 (Qt) desktop app that runs screens and sound for live improv shows. One operator control panel drives two audience windows, Main and Auxiliary. See `README.md` for features, the OSC command table and file formats.

## Commands

Python 3.12, PySide6 6.10+ (the only dependency). On the maintainer's machine the virtual environment is `.qtcreator\venv3.12`.

```powershell
# Generate the gitignored modules: required in a fresh clone, and after editing ImproTron.ui or the icons
pyside6-uic ImproTron.ui -o ui_ImproTron.py
pyside6-rcc -g python ImproTronIcons.qrc -o ImproTronIcons.py

# Run from the repo root (ImproTronControlPanel.ui is loaded by relative path)
python main.py --log-level DEBUG

# Build the executable into ImproTron.dist (x64 Native Tools prompt for VS 2022; python_path in the spec is machine-specific)
pyside6-deploy -c ImproTron.spec
```

There is no test suite or linter.

### Checking changes without the real app

`python main.py` opens full-screen windows, indexes the user's Pictures and Music folders, and reads and writes their real preferences in the registry. For scripted checks, set `QT_QPA_PLATFORM=offscreen` and redirect settings before creating the board:

```python
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tmp_dir)
```

Then set the organization to `ComedySportz` and the application to `ImproTron`, and preset `mediaDirectory`, `soundDirectory`, `configDir` (temporary folders) and `oscPort` (unused port) through `QSettings()`. Construct `ImproTronControlBoard()`, use `board.ui.grab()` for screenshots, and finish with `board.shutdown()`. For text to render in screenshots, also set `QT_QPA_FONTDIR=C:/Windows/Fonts`.

## Architecture

**Two kinds of UI file.** `ImproTronControlPanel.ui` (the operator panel) is loaded at runtime with `QUiLoader`, so widgets are attributes of `board.ui` and edits need no build step. `ImproTron.ui` (the audience window) is compiled to `ui_ImproTron.py`.

**`ImproTronControlBoard` is the coordinator.** Its `__init__` builds everything and connects the signals. It also directly owns scores, timer, slide shows, promos, video, webcam and preferences. The `*_feature(s).py` classes each take the shared `ui`, `Settings` and both `ImproTron` displays, and connect their own widgets.

**Displays and previews are separate and must be updated together.** `mainDisplay`/`auxiliaryDisplay` (`ImproTron` in `Improtronics.py`) are what the audience sees; `main_preview`/`aux_preview` (`MonitorPreview`, also reachable as `ui.imagePreviewMain`/`ui.imagePreviewAuxiliary`) are the operator's copies. Nothing syncs them automatically. To show a file, use the board's `showMediaOnMain`/`showMediaOnAux`, which update both; code outside the board emits its `mainMediaShow`/`auxMediaShow` signals to reach them. For text or overlays, call the display, then either make the matching call on the preview or use its `capture_window()` to copy the display.

**`SmartOverlayLabel`** (`monitor_preview.py`) does all image, animation and overlay-text drawing, for displays and previews alike. Placeholder `QLabel`s from the `.ui` files are swapped for it at runtime, so a label's type in Designer is not its type in the running app.

**Widget object names are an external interface.** OSC `/button/press` and `/spinbox/change` find widgets by name, and hot buttons are looked up by numbered names (`hotPB1`, `titleHotButton1`, and so on). Renaming one can break users' control software setups.

**OSC flow.** `OSCServer` parses UDP datagrams by hand and emits a typed signal for each command. The board connects those signals to `onOSCServer*Action` slots, mostly in `MediaFeatures`. A new command needs an address constant, a dispatch branch, a signal and a connection in the board.

**Audio and video use separate players.** Music is one `QMediaPlayer` in `MediaFeatures`; video is another in the board. Sound effects are `QSoundEffect` objects, either `SoundFX` palette buttons or temporary ones kept in `active_sound_effects` until they finish. That is what lets effects play over music.

**Media search has two matching rules.** `MediaFileDatabase.py` splits file names into tags. The search tabs match partial tags (`TagFilterProxyModel`), while OSC commands match whole tags (`search_media`/`search_sounds`).

**Persistence.** `Settings` wraps `QSettings` (registry), with defaults in `Settings.DEFAULTS`. Lists, palettes and the log go in the config folder, `%LOCALAPPDATA%\ImproTron`.

## Project conventions

- New Python modules must be added to `ImproTron.pyproject`. Data files needed at runtime must be added to `extra_args` in `ImproTron.spec`.
- The version shown in the About dialog is in `icons/about.txt`; regenerate `ImproTronIcons.py` after changing it.
