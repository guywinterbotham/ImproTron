# practice_audio.py
# This Python file uses the following encoding: utf-8
import logging
import math
import threading
from array import array
from collections import deque

from PySide6.QtCore import QObject, QTimer
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices, QtAudio

from rap_beats import BEATS, BEATS_PER_BAR, BeatMaker

logger = logging.getLogger(__name__)

SILENCE = -90.0     # The level in decibels given to no sound at all. The loudest possible sound is 0.

# Works out how loud an audio input is
class SoundMeter:
    # For each sample format, the array type that holds it and its largest value
    FORMATS = {QAudioFormat.UInt8: ('B', 128.0), QAudioFormat.Int16: ('h', 32768.0),
               QAudioFormat.Int32: ('i', 2147483648.0), QAudioFormat.Float: ('f', 1.0)}

    def __init__(self):
        self._source = None
        self._stream = None

    def running(self):
        return self._source is not None

    # Returns whether the input could be opened
    def start(self, device):
        self.stop()
        if device.isNull():
            logger.warning("Loudness meter: there is no audio input")
            return False

        audio_format = device.preferredFormat()
        if audio_format.sampleFormat() not in self.FORMATS:
            audio_format.setSampleFormat(QAudioFormat.Int16)
        self._sample_type, self._full_scale = self.FORMATS[audio_format.sampleFormat()]

        source = QAudioSource(device, audio_format)
        stream = source.start()
        if stream is None or source.error() != QtAudio.Error.NoError:
            logger.warning(f"Loudness meter: could not open {device.description()}: {source.error()}")
            source.stop()
            return False

        self._source, self._stream = source, stream
        logger.info(f"Loudness meter listening to {device.description()}")
        return True

    def stop(self):
        if self._source is not None:
            self._source.stop()
            self._source = self._stream = None

    # An input that is unplugged stops by itself
    def failed(self):
        return self._source is not None and self._source.error() not in (QtAudio.Error.NoError, QtAudio.Error.UnderrunError)

    # The level of everything heard since the last call, or None if nothing has arrived yet
    def read_level(self):
        if self._stream is None:
            return None

        data = self._stream.readAll().data()
        samples = array(self._sample_type)
        samples.frombytes(data[:len(data) - len(data) % samples.itemsize])
        if not samples:
            return None
        if self._sample_type == 'B':
            samples = array('h', (sample - 128 for sample in samples))

        power = math.sumprod(samples, samples) / len(samples) / self._full_scale ** 2
        return max(SILENCE, 10 * math.log10(power)) if power > 0 else SILENCE

# Plays a beat, and knows which beat of the bar is being heard so that the screen can follow it. The sound is
# written ahead of time in single beats, so the control panel can be briefly busy without a gap in the beat.
class BeatPlayer(QObject):
    BUFFER_SECONDS = 0.4
    BLEND_SECONDS = 0.01    # How long one beat takes to turn into another when the tempo or beat is changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pattern = next(iter(BEATS))
        self.tempo = 90
        self._volume = 0.7
        self._sink = None
        self._stream = None
        self._maker = None

        # Making the sounds takes a second or two, so do it now in the background instead of when Start Beat is pressed
        self._rate = self._output_rate(QMediaDevices.defaultAudioOutput())
        self._maker_thread = threading.Thread(target=self._make_sounds, args=(self._rate,), daemon=True)
        self._maker_thread.start()

        self._feed_timer = QTimer(self)
        self._feed_timer.setInterval(30)
        self._feed_timer.timeout.connect(self._feed)

    def _output_rate(self, device):
        return device.preferredFormat().sampleRate() or 48000

    def _make_sounds(self, rate):
        self._maker = BeatMaker(rate)

    def playing(self):
        return self._sink is not None

    # Returns whether the speakers could be opened
    def start(self):
        self.stop()
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            logger.warning("Rap beat: there is no audio output")
            return False

        audio_format = QAudioFormat()
        audio_format.setSampleRate(self._output_rate(device))
        audio_format.setChannelCount(2)
        audio_format.setSampleFormat(QAudioFormat.Int16)
        self._maker_thread.join()
        if self._maker is None or audio_format.sampleRate() != self._rate:
            self._rate = audio_format.sampleRate()
            self._make_sounds(self._rate)

        sink = QAudioSink(device, audio_format)
        sink.setBufferSize(audio_format.bytesForDuration(int(self.BUFFER_SECONDS * 1000000)))
        sink.setVolume(self._volume)
        self._next_beat = -BEATS_PER_BAR      # The bar before the first one is the count-in
        self._frames_written = 0
        self._pending = b""
        self._last_choice = (self.pattern, self.tempo)
        self._timeline = deque()    # The first frame and number of each beat, starting with the one being heard

        stream = sink.start()
        if stream is None or sink.error() != QtAudio.Error.NoError:
            logger.warning(f"Rap beat: could not open {device.description()}: {sink.error()}")
            sink.stop()
            return False

        self._sink, self._stream = sink, stream
        self._feed()
        self._feed_timer.start()
        return True

    def stop(self):
        self._feed_timer.stop()
        if self._sink is not None:
            self._sink.reset()      # Stops at once, without playing what is left
            self._sink = self._stream = None

    def failed(self):
        return self._sink is not None and self._sink.error() not in (QtAudio.Error.NoError, QtAudio.Error.UnderrunError)

    def set_volume(self, volume):
        self._volume = volume
        if self._sink is not None:
            self._sink.setVolume(volume)

    # The number of the beat being heard. The four beats of the count-in are -4 to -1.
    def current_beat(self):
        if self._sink is None or not self._timeline:
            return None
        frames_heard = self._sink.processedUSecs() * self._rate // 1000000
        while len(self._timeline) > 1 and self._timeline[1][0] <= frames_heard:
            self._timeline.popleft()
        return self._timeline[0][1]

    # Top up the sound waiting to be played
    def _feed(self):
        space = self._sink.bytesFree()
        while space > 0:
            if not self._pending:
                self._pending = self._beat_sound(self._next_beat)
                self._timeline.append((self._frames_written, self._next_beat))
                self._frames_written += len(self._pending) // 4
                self._next_beat += 1
            written = self._stream.write(self._pending[:space])
            if written <= 0:
                break
            self._pending = self._pending[written:]
            space -= written

    # The sound of one beat. A new tempo or pattern starts with the next beat written.
    def _beat_sound(self, beat):
        choice = (self.pattern, self.tempo)
        sound = self._cut_beat(choice, beat)
        if choice != self._last_choice:
            # Notes may still be ringing, and cutting them off would click, so fade from the old beat to the new one
            old = self._cut_beat(self._last_choice, beat)
            frames = int(self.BLEND_SECONDS * self._rate)
            for i in range(frames * 2):
                new_share = i // 2 / frames
                sound[i] = int(old[i] * (1 - new_share) + sound[i] * new_share)
            self._last_choice = choice
        return sound.tobytes()

    def _cut_beat(self, choice, beat):
        bar = self._maker.bar(*choice, beat // BEATS_PER_BAR)
        length = len(bar) // BEATS_PER_BAR
        start = beat % BEATS_PER_BAR * length
        return bar[start:start + length]
