# rap_beats.py
# This Python file uses the following encoding: utf-8
import math
import operator
import random
from array import array

BEATS_PER_BAR = 4
BARS_IN_LOOP = 4

# Every sound is worked out from sine waves and noise, so there are no recordings to license.
#
# To add a beat, copy one of these and change it. Its name appears in the list on the Rap tool by itself.
# - Drums have a line for each bar, or one line for every bar. A line is one bar cut into equal steps, usually 16.
#   X is a hard hit, x is a medium one, o is a soft one and . is silence.
# - The number starts the beat with the OSC command /rap/play. Control software setups depend on it, so never change
#   one or give a dropped beat's number to another. Basic beats count from 1, Groove from 11 and Battle from 21.
# - The tempo is the beats a minute it starts at, from 60 to 160.
# - The group is the button on the Rap tool that plays it: Basic, Groove or Battle.
# - The instruments, such as bass and keys, have a list of notes for each bar: the step from 0 to 15, the notes as MIDI numbers
#   (60 is middle C), and how many steps they last.
# - Swing moves every second step later, as a part of a step, which makes the beat less stiff.
BEATS = {
    "Boom Bap": {
        'number': 11,
        'tempo': 90,
        'group': "Groove",
        'swing': 0.24,
        'drums': {
            'kick':  ("X......x..X.....", "X......x..X..x..", "X......x..X.....", "X..x...x..X..x.."),
            'snare': ("....X.......X...", "....X.......X..o", "....X.......X...", "....X..o....X.oo"),
            'hat':   ("X.x.X.x.X.x.X.x.", "X.x.X.x.X.xoX...", "X.x.X.x.X.x.X.x.", "X.x.X.xoX.x.X.x."),
            'open':  ("................", "..............x.", "................", "................"),
        },
        'bass': ([(0, 33, 5), (7, 33, 2), (10, 40, 3), (14, 43, 2)], [(0, 33, 5), (7, 33, 2), (10, 36, 3), (13, 38, 3)],
                 [(0, 29, 5), (7, 29, 2), (10, 36, 3), (14, 33, 2)], [(0, 28, 5), (7, 28, 2), (10, 35, 3), (13, 32, 3)]),
        'keys': ([(0, (57, 60, 64, 67), 9), (10, (57, 60, 64, 67), 4)], [(0, (57, 60, 64, 67), 9), (11, (59, 62, 66), 3)],
                 [(0, (57, 60, 64, 65), 9), (10, (57, 60, 64, 65), 4)], [(0, (56, 59, 62, 64), 9), (10, (56, 59, 62, 67), 5)]),
    },
    "Golden Era": {
        'number': 12,
        'tempo': 95,
        'group': "Groove",
        'swing': 0.3,
        'drums': {
            'kick':  ("X.x....x..X.....", "X.x....x.xX.....", "X.x....x..X.....", "X.x....x.xX...x."),
            'snare': ("....X..o.o..X...", "....X..o.o..X...", "....X..o.o..X...", "....X..o.o..X..x"),
            'hat':   ("X.x.X.x.X.x.X.x.",),
            'shaker': ("xoxoxoxoxoxoxoxo",),
        },
        'bass': ([(0, 38, 2), (3, 38, 2), (6, 41, 2), (8, 43, 2), (10, 45, 3), (14, 36, 2)],
                 [(0, 31, 2), (3, 31, 2), (6, 35, 2), (8, 38, 3), (13, 37, 3)]) * 2,
        'keys': ([(2, (60, 64, 65, 69), 2), (6, (60, 64, 65, 69), 3), (11, (60, 64, 65, 69), 4)],
                 [(2, (59, 64, 65, 69), 2), (6, (59, 64, 65, 69), 3), (11, (59, 63, 65, 68), 4)]) * 2,
    },
    "West Coast": {
        'number': 13,
        'tempo': 95,
        'group': "Groove",
        'swing': 0.1,
        'drums': {
            'kick':  ("X.....x.X.x.....", "X.....x.X.x...x."),
            'snare': ("....X.......X...",),
            'clap':  ("....X.......X...",),
            'hat':   ("X.x.X.x.X.x.X.x.", "X.x.X.x.X.x.X.xx"),
            'shaker': ("o.x.o.x.o.x.o.x.",),
        },
        'bass': ([(0, 31, 3), (3, 31, 2), (6, 43, 2), (8, 31, 2), (10, 34, 2), (12, 36, 4)],
                 [(0, 31, 3), (3, 31, 2), (6, 43, 2), (8, 29, 2), (10, 29, 2), (12, 30, 4)]) * 2,
        'keys': ([(0, (58, 62, 65), 6), (8, (58, 62, 67), 6)], [(0, (58, 62, 65), 6), (8, (57, 60, 65), 6)]) * 2,
        'lead': ([(0, 86, 6), (6, 84, 2), (8, 82, 8)], [(0, 79, 6), (6, 82, 2), (8, 81, 8)],
                 [(0, 86, 6), (6, 87, 2), (8, 86, 8)], [(0, 82, 4), (4, 81, 4), (8, 79, 8)]),
    },
    "Trap": {
        'number': 14,
        'tempo': 140,
        'group': "Groove",
        'swing': 0.0,
        'drums': {
            'kick':  ("X.....x...x.....", "X.....x....x..x."),
            'clap':  ("........X.......",),
            'snare': ("........x.......", "........x.....o."),
            'hat':   ("X.x.x.x.X.x.x.x.x.x.x.x.X.xxxxx.", "X.x.x.x.X.xxx.x.x.x.x.x.Xoxoxoxo"),
            'open':  ("................", "......x........."),
        },
        'sub': ([(0, 36, 6), (6, 36, 4), (10, 39, 6)], [(0, 36, 6), (6, 36, 5), (11, 34, 5)],
                [(0, 32, 6), (6, 32, 4), (10, 39, 6)], [(0, 31, 6), (6, 31, 5), (11, 35, 5)]),
        'bell': ([(0, 72, 3), (3, 75, 3), (6, 79, 4), (10, 75, 6)], [(0, 72, 3), (3, 75, 3), (6, 74, 4), (10, 70, 6)],
                 [(0, 72, 3), (3, 75, 3), (6, 80, 4), (10, 75, 6)], [(0, 71, 3), (3, 74, 3), (6, 79, 4), (10, 74, 6)]),
    },
    "Old School": {
        'number': 15,
        'tempo': 105,
        'group': "Groove",
        'swing': 0.0,
        'drums': {
            'kick':  ("X.....X...X.....", "X.....X...X..x.."),
            'snare': ("....X.......X...",),
            'clap':  ("....X.......X...",),
            'hat':   ("X.x.X.x.X.x.X.x.", "X.x.X.x.X.xxX.x."),
            'cowbell': ("x..x..x...x.x...", "x..x..x...x..x.."),
        },
        'bass': ([(0, 28, 2), (3, 28, 1), (6, 40, 2), (10, 38, 2), (13, 35, 2)],
                 [(0, 28, 2), (3, 28, 1), (6, 40, 2), (10, 31, 2), (13, 33, 2)]) * 2,
    },
    "Simple Clap": {
        'number': 16,
        'tempo': 90,
        'group': "Groove",
        'swing': 0.0,
        'drums': {'kick': ("X.x.....X.x.....",), 'clap': ("....X.......X...",)},
    },
    # Hard drums and short, tense notes for elimination battles
    "Battle Brass": {
        'number': 21,
        'tempo': 95,
        'group': "Battle",
        'swing': 0.1,
        'drums': {
            'kick':  ("X..X....X.X.....", "X..X....X.X..X..", "X..X....X.X.....", "X..X..X.X.X.X.X."),
            'snare': ("....X.......X...", "....X.......X...", "....X.......X...", "....X.......XxXX"),
            'clap':  ("....X.......X...",),
            'stomp': ("X...............",),
            'hat':   ("X.x.X.x.X.x.X.xx",),
        },
        'growl': ([(0, 28, 2), (3, 28, 3), (8, 28, 2), (10, 31, 3)], [(0, 29, 2), (3, 29, 3), (8, 29, 2), (10, 28, 3), (13, 26, 2)],
                  [(0, 28, 2), (3, 28, 3), (8, 28, 2), (10, 31, 3)], [(0, 24, 2), (3, 24, 3), (8, 26, 2), (10, 27, 5)]),
        'brass': ([(0, (52, 59, 64), 2), (3, (52, 59, 64), 3), (14, (50, 57, 62), 2)], [(0, (53, 60, 65), 2), (3, (53, 60, 65), 5)],
                  [(0, (52, 59, 64), 2), (3, (52, 59, 64), 3), (10, (55, 62, 67), 3)],
                  [(0, (48, 55, 60), 2), (3, (48, 55, 60), 3), (8, (50, 57, 62), 2), (10, (51, 58, 63), 5)]),
    },
    "Battle Strings": {
        'number': 22,
        'tempo': 95,
        'group': "Battle",
        'swing': 0.0,
        'drums': {
            'kick':  ("X.....X.X..X....", "X.....X.X..X..X."),
            'snare': ("....X.......X...", "....X.......X..x"),
            'clap':  ("....X.......X...",),
            'stomp': ("X...............", "................"),
            'hat':   ("x.x.x.x.x.x.x.x.", "x.x.x.x.x.x.xxxx"),
        },
        'growl': ([(0, 28, 5), (6, 28, 2), (8, 28, 3), (11, 28, 4)], [(0, 28, 5), (6, 28, 2), (8, 28, 3), (11, 31, 4)],
                  [(0, 24, 5), (6, 24, 2), (8, 24, 3), (11, 24, 4)], [(0, 23, 5), (6, 23, 2), (8, 23, 3), (11, 27, 4)]),
        'strings': tuple([(step * 2, (note - 12, note), 2) for step, note in enumerate(notes)] for notes in
                         ((64, 67, 71, 67, 72, 71, 67, 66), (64, 67, 71, 67, 76, 74, 71, 67),
                          (64, 67, 72, 67, 76, 72, 67, 64), (63, 66, 71, 66, 75, 71, 66, 63))),
    },
    "Battle Stomp": {
        'number': 23,
        'tempo': 90,
        'group': "Battle",
        'swing': 0.0,
        'drums': {
            'stomp': ("X.X.....X.X.....", "X.X.....X.X.....", "X.X.....X.X.....", "X.X.....X.X.X.X."),
            'kick':  ("X.X.....X.X.....", "X.X.....X.X...x."),
            'clap':  ("....X.......X...",),
            'snare': ("....X.......X...", "....X.......X...", "....X.......X...", "....X.......XxXX"),
        },
        'growl': ([(0, 28, 2), (2, 28, 2), (6, 31, 2), (8, 28, 2), (10, 28, 2), (14, 26, 2)],
                  [(0, 28, 2), (2, 28, 2), (6, 34, 1), (7, 33, 1), (8, 31, 3), (14, 26, 2)]) * 2,
        'brass': ([], [(8, (55, 62, 67), 3)], [], [(8, (53, 60, 65), 3), (12, (54, 61, 66), 3)]),
    },
    "Battle Grime": {
        'number': 24,
        'tempo': 140,
        'group': "Battle",
        'swing': 0.0,
        'drums': {
            'kick':  ("X.....X...X.....", "X..X..X...X..X.."),
            'snare': ("........X.......", "........X......x"),
            'clap':  ("........X.......",),
            'hat':   ("x.xxx.x.x.xxx.x.", "x.xxx.x.x.xxxxxx"),
        },
        'square': ([(0, 40, 2), (3, 40, 2), (6, 41, 2), (10, 40, 1), (12, 35, 3)], [(0, 40, 2), (3, 43, 2), (6, 41, 2), (10, 40, 1), (12, 46, 3)]) * 2,
        'sub': ([(0, 28, 6), (6, 29, 4), (10, 28, 6)], [(0, 28, 6), (6, 29, 4), (10, 34, 6)]) * 2,
        'strings': ([(8, (64, 65, 71), 2)], [(8, (64, 65, 71), 2), (11, (64, 65, 71), 1), (14, (63, 64, 70), 2)]) * 2,
    },
    # Plain drums for beginners, with nothing else to listen to and every bar the same
    "Basic Boom Bap": {
        'number': 1,
        'tempo': 90,
        'group': "Basic",
        'swing': 0.0,
        'drums': {'basic_kick': ("X......X..X.....",), 'basic_snare': ("....X.......X...",), 'basic_hat': ("X.X.X.X.X.X.X.X.",)},
    },
    "Basic Trap": {
        'number': 2,
        'tempo': 90,
        'group': "Basic",
        'swing': 0.0,
        'drums': {'basic_kick': ("X.....X....X....",), 'basic_snare': ("........X.......",),
                  'basic_hat': ("X...X...X...X.X.X...X...X.X.XXXX",)},
    },
    "Basic Clap": {
        'number': 3,
        'tempo': 90,
        'group': "Basic",
        'swing': 0.0,
        'drums': {'basic_kick': ("X.......X.......",), 'basic_snare': ("....X.......X...",)},
    },
}

# Four solid hits that are the same for every beat, with a drum roll into the first bar
COUNT_IN = {
    'swing': 0.0,
    'drums': {'kick': ("X...X...X...X...",), 'clap': ("X...X...X...X...",), 'stick': ("X...X...X...X...",),
              'tom': ("X...X...X...X...",), 'snare': ("..............xX",)},
}

HIT = {'X': 1.0, 'x': 0.65, 'o': 0.35}

# How loud each sound is in the mix
LEVELS = {'kick': 0.72, 'snare': 0.85, 'clap': 0.8, 'hat': 0.34, 'open': 0.28, 'shaker': 0.18, 'cowbell': 0.26,
          'stick': 0.5, 'tom': 0.4, 'crash': 0.3, 'bass': 0.3, 'sub': 0.42, 'keys': 0.15, 'bell': 0.2, 'lead': 0.1,
          'stomp': 0.6, 'growl': 0.27, 'brass': 0.19, 'strings': 0.23, 'square': 0.36,
          'basic_kick': 0.8, 'basic_snare': 0.65, 'basic_hat': 0.17}
INSTRUMENTS = ('bass', 'sub', 'keys', 'bell', 'lead', 'growl', 'brass', 'strings', 'square')

# Draws up the sound of each bar of a beat. The sounds are made once, then only have to be added together.
class BeatMaker:
    def __init__(self, rate):
        self.rate = rate
        self._noise = random.Random(1)
        self._sounds = {name: getattr(self, '_' + name)() for name in
                        ('kick', 'snare', 'clap', 'hat', 'open', 'shaker', 'cowbell', 'stick', 'tom', 'crash', 'stomp',
                         'basic_kick', 'basic_snare', 'basic_hat')}
        for beat in BEATS.values():
            for name in INSTRUMENTS:
                for bar in beat.get(name, ()):
                    for _, notes, _ in bar:
                        for note in notes if isinstance(notes, tuple) else (notes,):
                            if (name, note) not in self._sounds:
                                self._sounds[name, note] = getattr(self, '_' + name)(440 * 2 ** ((note - 69) / 12))
        self._bars = {}     # Bars already drawn up

    # One bar as 16-bit stereo. Bar -1 is the count-in, and the bars after it go round the loop.
    def bar(self, name, tempo, number):
        if number > BARS_IN_LOOP:       # The first bar is different because it follows the count-in
            number = (number - 1) % BARS_IN_LOOP + 1
        key = (name, tempo, number)
        if key not in self._bars:
            if len(self._bars) > 40:
                self._bars.clear()
            self._bars[key] = self._draw_bar(name, tempo, number)
        return self._bars[key]

    # Every sound in a bar: the step it starts on, the sound, how loud it is, and how many steps it lasts
    def _hits(self, name, number):
        beat = COUNT_IN if number < 0 else BEATS[name]
        for drum, bars in beat['drums'].items():
            line = bars[number % len(bars)]
            for i, mark in enumerate(line):
                if mark in HIT:
                    yield self._swing(i * 16 / len(line), beat['swing']), self._sounds[drum], LEVELS[drum] * HIT[mark], None
        for instrument in INSTRUMENTS:
            if instrument in beat:
                bars = beat[instrument]
                for step, notes, length in bars[number % len(bars)]:
                    for note in notes if isinstance(notes, tuple) else (notes,):
                        yield self._swing(step, beat['swing']), self._sounds[instrument, note], LEVELS[instrument], length
        if number == 0:
            yield 0, self._sounds['crash'], LEVELS['crash'], None

    def _swing(self, step, swing):
        return step + swing if step % 2 == 1 else step

    def _draw_bar(self, name, tempo, number):
        frames = round(self.rate * 60 / tempo) * BEATS_PER_BAR
        step_frames = frames / 16
        fade = int(self.rate * 0.012)
        mix = [0.0] * frames

        # Sounds from the bar before can still be ringing
        for bar, offset in ((number - 1, -frames), (number, 0)):
            if bar < -1:
                continue
            for step, sound, level, length in self._hits(name, bar):
                start = offset + int(step * step_frames)
                if length is not None and int(length * step_frames) < len(sound):
                    end = int(length * step_frames)
                    sound = sound[:end] + [sound[end + i] * (1 - i / fade) for i in range(min(fade, len(sound) - end))]
                skip = max(0, -start)
                start = max(0, start)
                part = sound[skip:skip + frames - start]
                if part:
                    mix[start:start + len(part)] = map(operator.add, mix[start:start + len(part)], [level * x for x in part])

        # Rounding off the peaks instead of cutting them keeps a loud mix from crackling
        tanh = math.tanh
        mono = array('h', [int(tanh(value) * 32000) for value in mix])
        stereo = array('h', bytes(len(mono) * 4))
        stereo[0::2] = mono
        stereo[1::2] = mono
        return stereo

    # -------------------------------------------------------------------------
    # The sounds. Each is a list of numbers that is loudest at about 1.
    # -------------------------------------------------------------------------
    def _make(self, seconds, sound):
        return self._finish([sound(i / self.rate) for i in range(int(seconds * self.rate))])

    # Make the sound the same loudness as the others, and end it without a click
    def _finish(self, samples):
        loudest = max(map(abs, samples))
        fade = min(len(samples), int(self.rate * 0.01))
        for i in range(1, fade + 1):
            samples[-i] *= (i - 1) / fade
        return [value / loudest for value in samples]

    # Noise with the frequencies below one limit and above another taken out
    def _hiss(self, seconds, above, below=20000):
        low_step = 1 - math.exp(-2 * math.pi * above / self.rate)
        high_step = 1 - math.exp(-2 * math.pi * min(below, self.rate * 0.45) / self.rate)
        low = low2 = high = 0.0
        samples = []
        for _ in range(int(seconds * self.rate)):
            high += high_step * (self._noise.uniform(-1, 1) - high)
            low += low_step * (high - low)
            first = high - low
            low2 += low_step * (first - low2)
            samples.append(first - low2)
        return samples

    def _shape(self, samples, *decays):
        rate = self.rate
        return [value * sum(level * math.exp(-i / rate * speed) for level, speed in decays) for i, value in enumerate(samples)]

    # A thump that drops in pitch, with a knock at the front
    def _kick(self):
        sin, exp, tau = math.sin, math.exp, 2 * math.pi
        return self._make(0.38, lambda t: math.tanh(2.2 * exp(-t * 9) * sin(tau * (47 * t + 3.4 * (1 - exp(-t * 32)))))
                          + 0.35 * exp(-t * 300) * sin(tau * 1800 * t))

    # A drum skin, with the rattle of the wires under it
    def _snare(self):
        wires = self._shape(self._hiss(0.3, 1200, 9000), (1.0, 17), (0.8, 60))
        skin = self._make(0.3, lambda t: math.exp(-t * 26) * (math.sin(2 * math.pi * (185 * t + 0.8 * (1 - math.exp(-t * 60))))
                                                             + 0.5 * math.sin(2 * math.pi * 331 * t)))
        loudest = max(map(abs, wires))
        return self._finish([math.tanh(1.5 * (0.8 * wire / loudest + 0.7 * tone)) for wire, tone in zip(wires, skin)])

    # Several hands that don't quite land together
    def _clap(self):
        samples = self._hiss(0.32, 700, 4500)
        for i in range(len(samples)):
            t = i / self.rate
            burst = sum(math.exp(-(t - start) * 220) for start in (0, 0.011, 0.021) if t >= start)
            samples[i] *= burst + (1.1 * math.exp(-(t - 0.03) * 17) if t >= 0.03 else 0)
        return self._finish(samples)

    def _hat(self):
        return self._finish(self._shape(self._hiss(0.08, 7000), (1.0, 65)))

    def _open(self):
        return self._finish(self._shape(self._hiss(0.35, 6500), (1.0, 11)))

    def _shaker(self):
        samples = self._hiss(0.09, 5000, 11000)
        return self._finish([value * math.sin(math.pi * i / len(samples)) ** 2 for i, value in enumerate(samples)])

    def _crash(self):
        return self._finish(self._shape(self._hiss(1.6, 4000), (0.7, 2.6), (0.5, 12)))

    def _cowbell(self):
        return self._make(0.25, lambda t: math.exp(-t * 16) * (math.tanh(3 * math.sin(2 * math.pi * 562 * t))
                                                              + math.tanh(3 * math.sin(2 * math.pi * 845 * t))))

    def _stick(self):
        return self._make(0.07, lambda t: math.exp(-t * 70) * (math.sin(2 * math.pi * 1750 * t)
                                                              + 0.6 * math.sin(2 * math.pi * 2630 * t)))

    def _tom(self):
        return self._make(0.4, lambda t: math.exp(-t * 9) * math.sin(2 * math.pi * (105 * t + 1.2 * (1 - math.exp(-t * 25)))))

    # The simpler drums that the basic beats use
    def _basic_kick(self):
        return self._make(0.30, lambda t: math.exp(-t * 11) * math.sin(2 * math.pi * (50 * t + 4 * (1 - math.exp(-t * 30)))))

    def _basic_snare(self):
        return self._make(0.20, lambda t: math.exp(-t * 22) * (0.4 * self._noise.uniform(-1, 1)
                                                               + 0.25 * math.sin(2 * math.pi * 190 * t)))

    def _basic_hat(self):
        return self._make(0.05, lambda t: math.exp(-t * 80) * self._noise.uniform(-1, 1))

    # The harmonics let small speakers, which can't play the lowest notes, still carry the tune
    def _bass(self, pitch):
        w = 2 * math.pi * pitch
        return self._make(0.9, lambda t: min(1, t * 200) * math.exp(-t * 2.2)
                          * math.tanh(1.6 * (math.sin(w * t) + (0.5 * math.sin(2 * w * t) + 0.25 * math.sin(3 * w * t))
                                             * math.exp(-t * 5))))

    # A boot on a wooden stage
    def _stomp(self):
        thud = self._hiss(0.3, 60, 500)
        loudest = max(map(abs, thud))
        return self._finish([math.tanh(2 * (value / loudest * math.exp(-t * 20) + math.exp(-t * 12) * math.sin(2 * math.pi * 62 * t)))
                             for t, value in ((i / self.rate, value) for i, value in enumerate(thud))])

    # Buzzing waves slightly out of tune with each other, which sound like many players, through a filter that sets
    # how bright they are at each moment. A width of 0.5 gives a hollow square wave instead of a sawtooth.
    def _buzz(self, pitch, seconds, tunings, brightness, loudness, width=None):
        phases = [i * 0.37 % 1 for i in range(len(tunings))]
        steps = [pitch * tuning / self.rate for tuning in tunings]
        first = second = 0.0
        samples = []
        for i in range(int(seconds * self.rate)):
            t = i / self.rate
            total = 0.0
            for n, step in enumerate(steps):
                phases[n] = phase = (phases[n] + step) % 1
                total += 2 * phase - 1 if width is None else (1 if phase < width else -1)
            amount = min(0.9, 2 * math.pi * brightness(t) / self.rate)
            first += amount * (total - first)
            second += amount * (first - second)
            samples.append(second * loudness(t))
        return samples

    # A distorted bass
    def _growl(self, pitch):
        buzz = self._buzz(pitch, 0.8, (1, 1.006), lambda t: 350 + 900 * math.exp(-t * 9),
                          lambda t: min(1, t * 250) * math.exp(-t * 2))
        return self._finish([math.tanh(2.2 * value + 0.8 * math.exp(-i / self.rate * 2) * math.sin(2 * math.pi * pitch * i / self.rate))
                             for i, value in enumerate(buzz)])

    # A brass section, which gets brighter as the note is hit
    def _brass(self, pitch):
        buzz = self._buzz(pitch, 0.8, (1, 1.004, 0.995), lambda t: 500 + 3500 * min(1, t * 35) * math.exp(-t * 5),
                          lambda t: min(1, t * 90) * math.exp(-t * 2.5))
        return self._finish([math.tanh(0.9 * value) for value in buzz])

    # Violins playing short, sharp notes
    def _strings(self, pitch):
        return self._finish(self._buzz(pitch, 0.45, (1, 1.007, 0.993), lambda t: 1500 + 3000 * math.exp(-t * 14),
                                       lambda t: min(1, t * 120) * math.exp(-t * 8)))

    def _square(self, pitch):
        return self._finish(self._buzz(pitch, 0.6, (1, 1.004), lambda t: 500 + 2200 * math.exp(-t * 10),
                                       lambda t: min(1, t * 300) * math.exp(-t * 3), width=0.5))

    # The long, deep note that trap uses in place of a bass guitar
    def _sub(self, pitch):
        w = 2 * math.pi * pitch
        return self._make(1.4, lambda t: min(1, t * 300) * math.exp(-t * 1.6)
                          * math.tanh(2.4 * math.sin(w * t + 5 * (1 - math.exp(-t * 45)))))

    # An electric piano, which starts bright and turns mellow
    def _keys(self, pitch):
        w = 2 * math.pi * pitch
        return self._make(1.6, lambda t: min(1, t * 250) * math.exp(-t * 2.4)
                          * math.sin(w * t + 1.4 * math.exp(-t * 6) * math.sin(w * t) + 0.35 * math.exp(-t * 25) * math.sin(14 * w * t)))

    def _bell(self, pitch):
        w = 2 * math.pi * pitch
        return self._make(1.2, lambda t: min(1, t * 400) * math.exp(-t * 3.5)
                          * math.sin(w * t + 1.8 * math.exp(-t * 7) * math.sin(3.5 * w * t)))

    # A whistling synth with a little vibrato
    def _lead(self, pitch):
        w = 2 * math.pi * pitch
        return self._make(1.8, lambda t: min(1, t * 40) * math.exp(-t * 0.5)
                          * (math.sin(w * t + 0.12 * math.sin(35 * t)) + 0.25 * math.sin(2 * w * t)))
