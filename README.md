# ImproTron

[![Latest release](https://img.shields.io/github/v/release/guywinterbotham/ImproTron)](https://github.com/guywinterbotham/ImproTron/releases/latest)
[![License: GPL v2](https://img.shields.io/badge/license-GPL%20v2-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-lightgrey.svg)

ImproTron runs the screens and sound for live improv shows. One operator uses a single control panel to send scores, images, video, text and timers to two audience monitors, and to play music and sound effects. It was designed primarily for ComedySportz® matches, but works for other improv shows too.

![ImproTron control panel with the Games tab open](docs/control-panel.png)

## Contents

- [Features](#features)
- [Installation](#installation)
- [First-time setup](#first-time-setup)
- [Remote control with OSC](#remote-control-with-osc)
- [Files and settings](#files-and-settings)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Support](#support)
- [Contributing](#contributing)
- [License](#license)

## Features

**Running the match**

- **Scoreboard:** two teams with their own names and colors, plus quick-add buttons for common scores.
- **Countdown timer:** appears over the main monitor, turns red at a time you choose, and keeps running while hidden.
- **Roster:** introduces players by name and nickname over an animated background, with call-on and call-off ordering.
- **Games:** builds a slide for each game from a list and a background frame. *Whammy* picks a game at random.
- **Thingz:** manages the list for the ComedySportz specialty game, with or without substitutions.

**Screens**

- **Images and GIFs:** search your library, paste from a browser, or drag and drop. You can add a text overlay.
- **Text:** two text boxes, each with its own font and color, that can go to either monitor.
- **Slide shows:** mix images, animations and video. *Promos* plays whatever is in a chosen folder, which can be synced from a cloud drive.
- **Video and webcam:** show either one on a monitor or in the control panel preview.
- **Hot buttons:** ten preset images. Left-click for the main monitor, right-click for the auxiliary.

**Sound**

- **Music:** search, queue, shuffle, loop, fade and start from any point in a track.
- **Sound effects:** play several at once, over music, from saved palettes or straight from search.

**Practice tools**

- **Loudness meter:** shows performers whether they are too quiet, good or too loud, using any audio input, such as one from the sound board.
- **Applause vote:** measures the cheering for each team.
- **Rap:** plays one of several beats at any tempo with a count-in and bar counter, with rhymes for a word if you want them.

**Remote control**

- Control ImproTron from [Bitfocus Companion](https://bitfocus.io/companion), [QLC+](https://www.qlcplus.org/) or other software that sends [OSC](#remote-control-with-osc) messages.

## Installation

You need a Windows PC. Two extra monitors are recommended: one main and one auxiliary.

1. Download the ZIP file from the [latest release](https://github.com/guywinterbotham/ImproTron/releases/latest).
2. Unzip it into a folder of your choice.
3. Run `main.exe`.

A console window opens alongside the application. Leave it open, because closing it closes ImproTron.

Some virus scanners flag the program by mistake. If yours does, check that you downloaded it from this repository's releases page before allowing it.

To run from source instead, see [Development](#development).

## First-time setup

1. Open the **Preferences** tab and choose the team colors and startup image.
2. Click the **Screen Locations** button to unlock the two display windows, and drag each one to its monitor.
3. Click the button again to lock them. ImproTron remembers the positions.
4. On the **Image Search** and **Music** tabs, use **Set Library** to choose your media folders.

Search uses the words in each file name, so descriptive names help. For example, `cat_nope.gif` can be found by searching for `cat`, `nope` or `gif`.

The [User Guide](ImproTronUserGuide.pdf) covers every tab in detail.

## Remote control with OSC

ImproTron listens for OSC messages over UDP on port **9000**. You can change the port in Preferences; restart ImproTron afterward. It only accepts messages from the same computer, so your control software must run on that PC.

| Address | Arguments | Action |
|---|---|---|
| `/sound/play` | tags | Play the first matching sound |
| `/sound/stinger` | tags | Play a random matching sound |
| `/sound/seek` | seconds, tags | Play the first match from a given time |
| `/sound/playlist` | file name | Play a saved queue, such as `Playlist.sdq` |
| `/sound/fade` | seconds | Fade out the music |
| `/sound/stop` | none needed | Stop the music |
| `/soundfx/play` | tags | Play a sound effect over anything already playing |
| `/soundfx/stop` | none needed | Stop all sound effects (does not work in v2.2) |
| `/rap/play` | beat number, beats a minute | Start a rap beat from its count-in. Leave out the second number to use the beat's own tempo. Beat numbers are in the Beat list on the Utilities tab |
| `/rap/tempo` | beats a minute | Change the tempo, from 60 to 160, without stopping the beat |
| `/media/show` | monitor, tags | Show the first matching image on `main`, `aux` or `both` |
| `/media/movie` | monitor, full path, loop | Play a video on `main` or `aux`; loop is `1` or `0` |
| `/button/press` | button ID | Click a control panel button, such as `blackoutBothPB` |
| `/spinbox/change` | spin box ID, amount | Add to a value; `0` resets it. Scores are `teamScoreLeft` and `teamScoreRight` |

**Tags** are words from the file name, separated by spaces. A file must match every tag, and each tag must be a whole word.

Button and spin box IDs are the widget names in [`ImproTronControlPanel.ui`](ImproTronControlPanel.ui).

## Files and settings

| What | Where |
|---|---|
| Lists, palettes and log file | `%LOCALAPPDATA%\ImproTron` |
| Preferences | Windows registry, under `HKEY_CURRENT_USER\Software\ComedySportz\ImproTron` |
| Images, sounds and videos | Your Windows Pictures, Music and Videos folders, unless changed |

| File type | Contents |
|---|---|
| `.ssh` | Slide show |
| `.sdq` | Sound queue |
| `.sfx` | Sound effects palette |
| `.hbt` | Hot buttons |

Games and troupe lists are CSV files saved as UTF-8. The first row is treated as a header and skipped.

| List | Columns | Sample |
|---|---|---|
| Games | Category, Name, Description | [`Games_Database.csv`](Games_Database.csv) |
| Troupe | Last name, First name, Nickname | [`Troupe.csv`](Troupe.csv) |

Use `/` in a nickname to start a new line.

## Troubleshooting

- **Slow to start:** ImproTron indexes your image and sound folders at startup. Large libraries take longer.
- **OSC messages do nothing:** check that the port matches in both programs, that both run on the same PC, and that nothing else is using the port.
- **A file doesn't appear in search:** check that it is inside the library folder and in a supported format.
- **Anything else:** look in `%LOCALAPPDATA%\ImproTron\improtron_error.log`. When running from source, add `--log-level DEBUG` for more detail.

## Development

ImproTron is written in Python with [PySide6](https://doc.qt.io/qtforpython-6/) (Qt for Python), its only required package. Use Python 3.12 and PySide6 6.10 or later.

### Run from source

In PowerShell:

```powershell
git clone https://github.com/guywinterbotham/ImproTron.git
cd ImproTron
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
pip install "PySide6>=6.10"
```

Generate two Python files that are not stored in the repository:

```powershell
pyside6-uic ImproTron.ui -o ui_ImproTron.py
pyside6-rcc -g python ImproTronIcons.qrc -o ImproTronIcons.py
```

Then start the application from the project folder:

```powershell
python main.py
```

Run the matching command again whenever you change `ImproTron.ui` or the icons. `ImproTronControlPanel.ui` is loaded directly and needs no generating.

### Project layout

| File | Purpose |
|---|---|
| `main.py` | Starts the application and logging |
| `ImproTronControlBoard.py` | Connects everything; also handles scores, slide shows, video and webcam |
| `Improtronics.py` | Audience display windows, hot buttons and sound effect buttons |
| `text_feature.py`, `games_feature.py`, `roster_feature.py`, `thingz_feature.py`, `media_features.py`, `practice_feature.py` | Code for the individual tabs |
| `monitor_preview.py` | Draws images, animations and text overlays |
| `practice_audio.py` | Sound level measuring and rap beat playback |
| `rap_beats.py` | The rap beats, and the drums and instruments that play them |
| `MediaFileDatabase.py` | Indexes and searches media files |
| `osc_server.py` | Receives OSC messages |
| `settings.py` | Saves and loads preferences |
| `rhymes.txt` | Rhyming words for the Rap tool |

### Build the executable

Builds use `pyside6-deploy`, which needs the Visual Studio C++ build tools.

1. Complete the [Run from source](#run-from-source) steps.
2. In `ImproTron.spec`, change `python_path` to the Python in your virtual environment.
3. Open an **x64 Native Tools Command Prompt for VS 2022**, activate the virtual environment, and run:

```bat
pyside6-deploy -c ImproTron.spec
```

The result is placed in the `ImproTron.dist` folder.

## Support

Report bugs and request features through [GitHub Issues](https://github.com/guywinterbotham/ImproTron/issues). For a bug, please include:

- what you did, what you expected and what happened
- your ImproTron version, from **About** on the Preferences tab
- any relevant lines from the log file

Issues are public, so remove personal details such as names and folder paths first.

## Contributing

Contributions are welcome. For anything larger than a small fix, please open an issue first to discuss it.

1. Fork the repository and create a branch for your change.
2. Make the change and try it in the running application. There is no automated test suite yet.
3. Open a pull request that explains what changed and how you checked it.

You can also help without writing code by sharing game lists or suggesting improvements to the User Guide.

## License

ImproTron is released under the [GNU General Public License v2.0](LICENSE).

ComedySportz is a registered trademark of its owner.

`rhymes.txt` is based on the CMU Pronouncing Dictionary and SCOWL. Their license notices are at the top of that file.
