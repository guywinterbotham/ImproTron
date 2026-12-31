# practice_feature.py
# This Python file uses the following encoding: utf-8
import logging
import random
import re
import time
from collections import defaultdict, deque

from PySide6.QtCore import QObject, QFile, QIODevice, QRectF, QTimer, Qt, Slot
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QAbstractItemView

from monitor_preview import SmartOverlayLabel
from practice_audio import BeatPlayer, SoundMeter, SILENCE
from rap_beats import BEATS, BEATS_PER_BAR

logger = logging.getLogger(__name__)

BACKGROUND = "#101826"
PANEL = "#26324a"
MUTED = "#9fb0c8"
YELLOW = "#f0b429"
GREEN = "#2fb574"
RED = "#e5484d"

# The drawings are laid out on a screen of this size, then scaled to fit the real one
PAGE_WIDTH, PAGE_HEIGHT = 1280, 720

# Draw text as large as asked for, or smaller if it wouldn't fit
def draw_text(painter, x, y, width, height, text, size, color="#ffffff", align=Qt.AlignCenter):
    font = QFont(painter.font())
    font.setBold(True)
    font.setPixelSize(size)
    needed = QFontMetricsF(font).horizontalAdvance(text)
    if needed > width:
        font.setPixelSize(max(8, int(size * width / needed)))
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.drawText(QRectF(x, y, width, height), align, text)

def draw_box(painter, x, y, width, height, color, opacity=1.0):
    fill = QColor(color)
    fill.setAlphaF(opacity)
    painter.setPen(Qt.NoPen)
    painter.setBrush(fill)
    painter.drawRoundedRect(QRectF(x, y, width, height), 12, 12)

# Finds words that rhyme, using the groups in rhymes.txt
class RhymeBook:
    MIN_RHYMES = 6      # A word picked for the performers has at least this many

    def __init__(self, file_name="rhymes.txt"):
        self._groups = []
        self._groups_with = defaultdict(list)
        self._starters = []

        file = QFile(file_name)
        if not file.open(QIODevice.ReadOnly | QIODevice.Text):
            logger.warning(f"Rhymes could not be loaded: {file.errorString()}")
            return

        for line in file.readAll().data().decode('utf-8').splitlines():
            if not line or line.startswith('#'):
                continue
            group = [(int(entry[0]), entry[1:]) for entry in line.split()]
            for _, word in group:
                self._groups_with[word].append(len(self._groups))
            self._groups.append(group)
            if sum(rank < 3 for rank, _ in group) > self.MIN_RHYMES:
                self._starters += [word for rank, word in group if rank == 1 and 3 <= len(word) <= 8]
        file.close()

    # Everyday words come first. Longer words that end with the word itself, such as backstage for stage, come last.
    def rhymes(self, word):
        found = {}
        for number in self._groups_with.get(word, ()):
            for rank, rhyme in self._groups[number]:
                if rhyme != word:
                    found.setdefault(rhyme, (rhyme.endswith(word), rank))
        return sorted(found, key=lambda rhyme: found[rhyme])

    def random_word(self):
        return random.choice(self._starters) if self._starters else ""

# The practice tools on the Utilities tab. Each one is drawn live on the screens it is shown on, and in its own
# preview on the tab, until something else is shown there.
class PracticeFeature(QObject):
    # The meter covers this many decibels either side of the good level, and this much of that counts as good
    BELOW, ABOVE, GOOD_RANGE = 24, 16, 8
    LISTEN_SECONDS = 5      # How long each side has to cheer, and how much Set Good Level looks back over
    BARS = 8
    RHYMES_SHOWN = 8
    MIN_TEMPO, MAX_TEMPO, TEMPO_STEP = 60, 160, 5

    def __init__(self, ui, settings, mainDisplay, auxiliaryDisplay):
        super(PracticeFeature, self).__init__()

        self.ui = ui
        self._settings = settings
        self.mainDisplay = mainDisplay
        self.auxiliaryDisplay = auxiliaryDisplay

        self.meter = SoundMeter()
        self._good_level = self._settings.get_good_sound_level()
        self._reset_levels()
        self._cheers = {'left': None, 'right': None}    # Scores out of 100
        self._cheering = None                           # The side being measured

        self.beat = BeatPlayer(self)
        self.beat.tempo = BEATS[self.beat.pattern]['tempo']
        self._shown_beat = None
        self._last_in_group = {}    # The beat last played from each group, so its button can go back to it

        self.rhyme_book = RhymeBook()
        self._word = ""
        self._rhymes = []
        self._first_rhyme = 0       # Where the rhymes on the screens start in the list

        # Swap the preview labels for ones that can show a live page
        self._screens = [self.mainDisplay.ui.textDisplay, self.auxiliaryDisplay.ui.textDisplay,
                         self.ui.imagePreviewMain, self.ui.imagePreviewAuxiliary]
        for name, page in (("loudnessPreviewLBL", self.paint_loudness),
                           ("applausePreviewLBL", self.paint_applause),
                           ("rapPreviewLBL", self.paint_rap)):
            self._add_preview(name, page)

        # Read the sound on a timer instead of with a signal, so that none of it runs on Qt's audio thread
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self.update_live)

        self._devices = QMediaDevices(self)
        self.list_inputs()
        for name, beat in sorted(BEATS.items(), key=lambda item: item[1]['number']):
            self.ui.rapBeatCB.addItem(f"{beat['number']}  {name}", name)
        self.ui.rapVolumeSL.setValue(self._settings.get_rap_volume())
        self.set_volume(self.ui.rapVolumeSL.value())
        self.ui.rapTempoLBL.setText(str(self.beat.tempo))
        self.ui.utilityToolsLW.setCurrentRow(0)
        self.ui.rapBeatCB.setCurrentIndex(self.ui.rapBeatCB.findData(self.beat.pattern))
        self.connect_slots()
        self.show_rhymes_state()

    def connect_slots(self):
        self.ui.utilityToolsLW.currentRowChanged.connect(self.ui.utilityToolsSW.setCurrentIndex)

        self._devices.audioInputsChanged.connect(self.list_inputs)
        self.ui.loudnessInputCB.activated.connect(self.input_chosen)
        self.ui.loudnessStartPB.clicked.connect(self.start_meter)
        self.ui.loudnessStopPB.clicked.connect(self.stop_meter)
        self.ui.loudnessGoodPB.clicked.connect(self.set_good_level)
        self.ui.loudnessOnMainPB.clicked.connect(lambda: self.show_loudness(self.mainDisplay))
        self.ui.loudnessOnAuxPB.clicked.connect(lambda: self.show_loudness(self.auxiliaryDisplay))

        self.ui.applauseLeftPB.clicked.connect(lambda: self.start_cheer('left'))
        self.ui.applauseRightPB.clicked.connect(lambda: self.start_cheer('right'))
        self.ui.applauseClearPB.clicked.connect(self.clear_cheers)
        self.ui.applauseOnMainPB.clicked.connect(lambda: self.show_page(self.paint_applause, self.mainDisplay))
        self.ui.applauseOnAuxPB.clicked.connect(lambda: self.show_page(self.paint_applause, self.auxiliaryDisplay))
        self.ui.teamNameLeft.textChanged.connect(self.refresh)
        self.ui.teamNameRight.textChanged.connect(self.refresh)

        self.ui.rapStartPB.clicked.connect(self.start_beat)
        self.ui.rapStopPB.clicked.connect(self.stop_beat)
        self.ui.rapSlowerPB.clicked.connect(lambda: self.change_tempo(-self.TEMPO_STEP))
        self.ui.rapFasterPB.clicked.connect(lambda: self.change_tempo(self.TEMPO_STEP))
        self.ui.rapBeatCB.currentIndexChanged.connect(self.change_pattern)
        self.ui.rapNextBeatPB.clicked.connect(self.next_pattern)
        self.ui.rapBasicBeatPB.clicked.connect(lambda: self.next_in_group("Basic"))
        self.ui.rapGrooveBeatPB.clicked.connect(lambda: self.next_in_group("Groove"))
        self.ui.rapBattleBeatPB.clicked.connect(lambda: self.next_in_group("Battle"))
        self.ui.rapVolumeSL.valueChanged.connect(self.set_volume)
        self.ui.rapRhymesPB.toggled.connect(self.show_rhymes_state)
        self.ui.rapNewWordPB.clicked.connect(self.new_word)
        self.ui.rapMoreRhymesPB.clicked.connect(self.more_rhymes)
        self.ui.rapFindPB.clicked.connect(self.find_rhymes)
        self.ui.rapWordLE.returnPressed.connect(self.find_rhymes)
        self.ui.rapOnMainPB.clicked.connect(lambda: self.show_page(self.paint_rap, self.mainDisplay))
        self.ui.rapOnAuxPB.clicked.connect(lambda: self.show_page(self.paint_rap, self.auxiliaryDisplay))

    def shutdown(self):
        self._timer.stop()
        self.meter.stop()
        self.beat.stop()

    # -------------------------------------------------------------------------
    # Screens
    # -------------------------------------------------------------------------
    def _add_preview(self, name, page):
        old_label = getattr(self.ui, name)
        label = SmartOverlayLabel(old_label.parentWidget())
        label.setObjectName(name)
        label.setMinimumSize(old_label.minimumSize())
        label.setSizePolicy(old_label.sizePolicy())
        old_label.parentWidget().layout().replaceWidget(old_label, label)
        old_label.deleteLater()
        setattr(self.ui, name, label)
        label.set_live_page(page)
        self._screens.append(label)

    def show_page(self, page, display):
        display.show_live_page(page)
        preview = self.ui.imagePreviewMain if display is self.mainDisplay else self.ui.imagePreviewAuxiliary
        preview.set_live_page(page)

    # Redraw the practice tools wherever they are showing
    @Slot()
    def refresh(self):
        for screen in self._screens:
            if screen.live_page is not None:
                screen.update()

    # Fill the screen, then scale the drawing to fit in the middle of it
    def _begin_page(self, painter, rect):
        painter.fillRect(rect, QColor(BACKGROUND))
        scale = min(rect.width() / PAGE_WIDTH, rect.height() / PAGE_HEIGHT)
        painter.translate(rect.center())
        painter.scale(scale, scale)
        painter.translate(-PAGE_WIDTH / 2, -PAGE_HEIGHT / 2)

    # Runs while the meter or the beat is on
    @Slot()
    def update_live(self):
        redraw = False
        if self.meter.running():
            self._update_level()
            redraw = True
        if self.beat.playing():
            if self.beat.failed():
                self.stop_beat()
                self.ui.rapStatusLBL.setText("The beat stopped because the speakers were disconnected.")
            beat = self.beat.current_beat()
            redraw = redraw or beat != self._shown_beat
            self._shown_beat = beat
        if redraw:
            self.refresh()
        self._run_timer()

    # Only run the timer when there is something to follow
    def _run_timer(self):
        needed = self.meter.running() or self.beat.playing()
        if needed != self._timer.isActive():
            self._timer.start() if needed else self._timer.stop()

    # -------------------------------------------------------------------------
    # Loudness
    # -------------------------------------------------------------------------
    def _reset_levels(self):
        self._level = SILENCE       # What the bar shows, which falls slowly so that it can be read
        self._steady_level = SILENCE    # Slower still, for the word above the bar
        self._loudest = SILENCE
        self._loudest_at = 0.0
        self._heard_at = time.monotonic()
        self._history = deque()     # Recent levels, each with the time it was heard
        self._said_silent = False

    @Slot()
    def list_inputs(self):
        inputs = QMediaDevices.audioInputs()
        chosen = self._settings.get_sound_input()
        self.ui.loudnessInputCB.clear()
        self.ui.loudnessInputCB.addItem("Windows default input", "")
        for device in inputs:
            self.ui.loudnessInputCB.addItem(device.description(), device.description())
        self.ui.loudnessInputCB.setCurrentIndex(max(0, self.ui.loudnessInputCB.findData(chosen)))

    def _input_device(self):
        name = self.ui.loudnessInputCB.currentData()
        for device in QMediaDevices.audioInputs():
            if device.description() == name:
                return device
        return QMediaDevices.defaultAudioInput()

    @Slot()
    def input_chosen(self):
        self._settings.set_sound_input(self.ui.loudnessInputCB.currentData())
        if self.meter.running():
            self.start_meter()

    @Slot()
    def start_meter(self):
        self._reset_levels()
        if self.meter.start(self._input_device()):
            self._set_sound_status("Listening. Talk at the right level, then press Set Good Level.")
        else:
            self._cheering = None
            self._set_sound_status("That input could not be opened. Check it in Windows Sound settings.")
        self._run_timer()
        self.refresh()

    @Slot()
    def stop_meter(self):
        self.meter.stop()
        self._cheering = None
        self._reset_levels()
        self._set_sound_status("The meter is off.")
        self._run_timer()
        self.refresh()

    def _set_sound_status(self, text):
        self.ui.loudnessStatusLBL.setText(text)
        self.ui.applauseStatusLBL.setText(text if not self.meter.running() else
                                          f"Press a team, then the crowd cheers for {self.LISTEN_SECONDS} seconds.")

    def show_loudness(self, display):
        if not self.meter.running():
            self.start_meter()
        self.show_page(self.paint_loudness, display)

    def _update_level(self):
        if self.meter.failed():
            self.stop_meter()
            self._set_sound_status("The meter stopped because the input was disconnected.")
            return

        now = time.monotonic()
        level = self.meter.read_level()
        if level is not None:
            self._level += (level - self._level) * (0.6 if level > self._level else 0.12)
            self._steady_level += (level - self._steady_level) * (0.25 if level > self._steady_level else 0.04)
            if self._level >= self._loudest or now - self._loudest_at > 3:
                self._loudest, self._loudest_at = self._level, now
            self._history.append((now, level))
            while now - self._history[0][0] > self.LISTEN_SECONDS:
                self._history.popleft()
            if level > SILENCE:
                self._heard_at = now

        # An input that Windows has blocked or muted opens normally but gives no sound at all, not even a faint hiss
        silent = now - self._heard_at > 3
        if silent != self._said_silent:
            self._said_silent = silent
            self._set_sound_status("No sound is coming in. Check the input, and microphone access in Windows Privacy settings."
                                   if silent else "Listening. Talk at the right level, then press Set Good Level.")

        if self._cheering and now >= self._cheer_ends:
            self._finish_cheer()

    # The louder half of what was heard since a time, which leaves out the pauses. None if there was nothing.
    def _typical_level(self, since):
        levels = sorted((level for heard, level in self._history if heard >= since), reverse=True)
        levels = levels[:(len(levels) + 1) // 2]
        return sum(levels) / len(levels) if levels else None

    @Slot()
    def set_good_level(self):
        if not self.meter.running():
            self.start_meter()
            return

        level = self._typical_level(0)
        if level is None or level < -65:
            self.ui.loudnessStatusLBL.setText("Too quiet to set. Talk for a few seconds, then press it again.")
            return

        # Leave room above for Too Loud
        self._good_level = min(-12.0, level)
        self._settings.set_good_sound_level(self._good_level)
        self.ui.loudnessStatusLBL.setText("Good level set to what was just heard.")
        self.refresh()

    # Where a level goes on the meter, from 0 to 1
    def _meter_position(self, level):
        return max(0.0, min(1.0, (level - self._good_level + self.BELOW) / (self.BELOW + self.ABOVE)))

    def paint_loudness(self, painter, rect):
        self._begin_page(painter, rect)
        quiet_ends = (self.BELOW - self.GOOD_RANGE) / (self.BELOW + self.ABOVE)
        loud_starts = (self.BELOW + self.GOOD_RANGE) / (self.BELOW + self.ABOVE)
        zones = ((0.0, quiet_ends, YELLOW, "Too quiet"), (quiet_ends, loud_starts, GREEN, "Good"),
                 (loud_starts, 1.0, RED, "Too loud"))

        steady = self._meter_position(self._steady_level)
        if not self.meter.running():
            word, word_color = "METER OFF", MUTED
        elif steady <= 0:
            word, word_color = "LISTENING", MUTED
        else:
            word, word_color = next((name.upper(), color) for _, end, color, name in zones if steady <= end)
        draw_text(painter, 60, 60, 1160, 200, word, 170, word_color)

        left, width = 100, 1080
        level = self._meter_position(self._level)
        for start, end, color, name in zones:
            x = left + width * start + 3
            zone_width = width * (end - start) - 6
            draw_box(painter, x, 330, zone_width, 170, color, 0.25)
            if level > start:
                draw_box(painter, x, 330, min(zone_width, width * (level - start)), 170, color)
            draw_text(painter, x, 520, zone_width, 70, name, 44, MUTED)

        if self._loudest > SILENCE and self._meter_position(self._loudest) > 0:
            x = left + width * self._meter_position(self._loudest)
            painter.fillRect(QRectF(x - 4, 315, 8, 200), QColor("#ffffff"))

    # -------------------------------------------------------------------------
    # Applause
    # -------------------------------------------------------------------------
    def start_cheer(self, side):
        if not self.meter.running():
            self.start_meter()
            if not self.meter.running():
                return
        if self._cheering:
            self._finish_cheer()
        self._cheers[side] = None
        self._cheering = side
        self._cheer_started = time.monotonic()
        self._cheer_ends = self._cheer_started + self.LISTEN_SECONDS
        self.refresh()

    def _finish_cheer(self):
        self._cheers[self._cheering] = self._cheer_score(self._typical_level(self._cheer_started))
        self._cheering = None

    # Out of 100, where 0 is a quiet room and 100 is as loud as the input can go
    def _cheer_score(self, level):
        return 0 if level is None else round(max(0.0, min(100.0, (level + 50) * 2)))

    @Slot()
    def clear_cheers(self):
        self._cheering = None
        self._cheers = {'left': None, 'right': None}
        self.refresh()

    def paint_applause(self, painter, rect):
        self._begin_page(painter, rect)
        names = {'left': self.ui.teamNameLeft.text(), 'right': self.ui.teamNameRight.text()}
        if self._cheering:
            seconds = max(1, int(self._cheer_ends - time.monotonic() + 0.999))
            title = f"Cheer for {names[self._cheering]}! {seconds}"
        else:
            title = "Make some noise!"
        draw_text(painter, 60, 30, 1160, 100, title, 76)

        for side, x, color in (('left', 230, self._settings.get_left_team_color()),
                               ('right', 730, self._settings.get_right_team_color())):
            draw_box(painter, x, 150, 320, 440, PANEL)
            score = self._cheer_score(self._level) if side == self._cheering else self._cheers[side]
            if score:
                draw_box(painter, x, 590 - 4.4 * score, 320, 4.4 * score, color)
            if side != self._cheering and score is not None:
                # Above a low bar and inside a high one, on a dark plate so it can be read on any team color
                y = min(590 - 4.4 * score + 15, 470)
                draw_box(painter, x + 70, y, 180, 105, BACKGROUND, 0.75)
                draw_text(painter, x + 70, y, 180, 105, str(score), 88)
            draw_text(painter, x - 70, 605, 460, 90, names[side], 58)

    # -------------------------------------------------------------------------
    # Rap
    # -------------------------------------------------------------------------
    @Slot()
    def start_beat(self):
        self.ui.rapStatusLBL.setText("" if self.beat.start() else "The speakers could not be opened.")
        self._shown_beat = self.beat.current_beat()
        self._run_timer()
        self.refresh()

    @Slot()
    def stop_beat(self):
        self.beat.stop()
        self._shown_beat = None
        self._run_timer()
        self.refresh()

    def change_tempo(self, change):
        self.set_tempo(self.beat.tempo + change)

    # Also the slot for the OSC tempo command. A beat that is playing carries on at the new tempo.
    @Slot(int)
    def set_tempo(self, tempo):
        self.beat.tempo = max(self.MIN_TEMPO, min(self.MAX_TEMPO, tempo))
        self.ui.rapTempoLBL.setText(str(self.beat.tempo))
        self.refresh()

    @Slot()
    def change_pattern(self):
        pattern = self.ui.rapBeatCB.currentData()
        self.beat.pattern = pattern
        self._last_in_group[BEATS[pattern]['group']] = pattern
        self.set_tempo(BEATS[pattern]['tempo'])

    @Slot()
    def next_pattern(self):
        self.ui.rapBeatCB.setCurrentIndex((self.ui.rapBeatCB.currentIndex() + 1) % self.ui.rapBeatCB.count())

    # Go to a group of beats, or to the next beat in it if one of them is already chosen
    def next_in_group(self, group):
        names = [name for name, beat in BEATS.items() if beat['group'] == group]
        if self.beat.pattern in names:
            name = names[(names.index(self.beat.pattern) + 1) % len(names)]
        else:
            name = self._last_in_group.get(group, names[0])
        self.ui.rapBeatCB.setCurrentIndex(self.ui.rapBeatCB.findData(name))

    # Start a beat from its count-in, even if another one is playing. A tempo of 0 means the beat's own.
    @Slot(int, int)
    def onOSCServerRapPlayAction(self, number, tempo):
        for name, beat in BEATS.items():
            if beat['number'] == number:
                self.ui.rapBeatCB.setCurrentIndex(self.ui.rapBeatCB.findData(name))
                self.set_tempo(tempo if tempo > 0 else beat['tempo'])
                self.start_beat()
                return
        logger.warning(f"OSC Rap: there is no beat number {number}")

    @Slot(int)
    def set_volume(self, volume):
        self.beat.set_volume(volume / self.ui.rapVolumeSL.maximum())
        self._settings.set_rap_volume(volume)

    @Slot()
    def show_rhymes_state(self):
        on = self.ui.rapRhymesPB.isChecked()
        self.ui.rapRhymesPB.setText("Rhymes: On" if on else "Rhymes: Off")
        self.refresh()

    @Slot()
    def new_word(self):
        self.ui.rapWordLE.setText(self.rhyme_book.random_word())
        self.find_rhymes()

    @Slot()
    def find_rhymes(self):
        word = re.sub(r"[^a-z]", "", self.ui.rapWordLE.text().lower())
        if not word:
            return
        self._word = word
        self._rhymes = self.rhyme_book.rhymes(word)
        self.ui.rapRhymesLW.clear()
        self.ui.rapRhymesLW.addItems(self._rhymes)
        self._show_rhymes_from(0)
        self.ui.rapStatusLBL.setText("" if self._rhymes else f"No common words rhyme with {word}.")

    # Keep the word but show the next rhymes for it, going back to the start after the last one
    @Slot()
    def more_rhymes(self):
        if not self._word:
            self.new_word()
        elif len(self._rhymes) > self.RHYMES_SHOWN:
            self._show_rhymes_from((self._first_rhyme + self.RHYMES_SHOWN) % len(self._rhymes))
            self.ui.rapStatusLBL.setText("")
        elif self._rhymes:
            self.ui.rapStatusLBL.setText(f"These are all the rhymes for {self._word}.")

    # The list shows the rhymes that are on the screens in bold
    def _show_rhymes_from(self, first):
        self._first_rhyme = first
        shown = self._shown_rows()
        for row in range(self.ui.rapRhymesLW.count()):
            item = self.ui.rapRhymesLW.item(row)
            font = self.ui.rapRhymesLW.font()
            font.setBold(row in shown)
            item.setFont(font)
        if shown:
            self.ui.rapRhymesLW.scrollToItem(self.ui.rapRhymesLW.item(shown[0]), QAbstractItemView.PositionAtTop)
        self.refresh()

    def _shown_rows(self):
        count = len(self._rhymes)
        return [(self._first_rhyme + i) % count for i in range(min(self.RHYMES_SHOWN, count))]

    def paint_rap(self, painter, rect):
        self._begin_page(painter, rect)
        with_rhymes = self.ui.rapRhymesPB.isChecked() and self._word != ""

        beat = self._shown_beat
        if beat is None:
            title, bar = "Ready", None
        elif beat < 0:
            title, bar = "Get ready", None
        else:
            bar = beat // BEATS_PER_BAR % self.BARS
            title = f"Bar {bar + 1} of {self.BARS}"
        draw_text(painter, 60, 24, 560, 80, title, 60, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(painter, 640, 24, 580, 80, f"{self.beat.tempo} beats a minute", 40, MUTED, Qt.AlignRight | Qt.AlignVCenter)

        height = 190 if with_rhymes else 380
        for i in range(BEATS_PER_BAR):
            lit = beat is not None and beat % BEATS_PER_BAR == i
            draw_box(painter, 60 + i * 295, 120, 275, height, YELLOW if lit else PANEL)
            draw_text(painter, 60 + i * 295, 120, 275, height, str(i + 1), 150 if with_rhymes else 230, BACKGROUND if lit else MUTED)
        for i in range(self.BARS):
            color = PANEL if bar is None or i > bar else YELLOW if i == bar else GREEN
            draw_box(painter, 60 + i * 146, 120 + height + 30, 138, 34, color)

        if with_rhymes:
            draw_text(painter, 60, 400, 1160, 120, self._word, 96, YELLOW)
            for i, row in enumerate(self._shown_rows()):
                draw_text(painter, 60 + i % 4 * 295, 525 + i // 4 * 88, 275, 80, self._rhymes[row], 52)
