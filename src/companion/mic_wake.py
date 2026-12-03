"""Wakes the AI when the player has spoken into the microphone.

The player talks to the AI through a voice app, and that app hands his words on to the session that plays the
character. There they only arrive when the WAIT_FOR_EVENT that is open answers, which can take minutes. So the server
listens to the microphone itself: when the player has said something and is quiet again for a moment, it ends the open
WAIT_FOR_EVENT (CompanionCommandQueue.wake_for_player). Nothing is recorded or kept, only how loud each moment is.

The microphone is read through winmm, which every Windows has, so no further package is needed. On other systems
this part stays off. Setting mic_wake in companion.ini switches it on, mic_wake_level says from how loud on it counts
as speech.
"""
import array
import ctypes
import math
import sys
import threading
import time
from typing import Callable, Optional

from src.companion.server_log import log

SAMPLE_RATE: int = 16000
BLOCK_SECONDS: float = 0.05
BLOCK_BYTES: int = int(SAMPLE_RATE * BLOCK_SECONDS) * 2
# How many blocks the system fills ahead, so that nothing is lost while one is looked at
BUFFER_COUNT: int = 8
# From how loud a moment counts as speech: the root mean square of the samples, 1.0 = as loud as it gets
DEFAULT_LEVEL: float = 0.03
LOWEST_LEVEL: float = 0.002
HIGHEST_LEVEL: float = 0.5
# This much loud time makes a sentence (a cough or a click does not wake the AI)
SPEECH_START_SECONDS: float = 0.3
# This long quiet after a sentence and it is over
SPEECH_END_SECONDS: float = 1.0
# How long reading one block may take before the microphone counts as gone
READ_TIMEOUT_SECONDS: float = 2.0
# After the microphone was gone, it is opened again after this long
REOPEN_SECONDS: float = 5.0
# This often the log shows how loud it was at the loudest, for setting mic_wake_level (0.0000 = Windows hands over silence)
LEVEL_LOG_SECONDS: float = 10.0


def block_level(data: bytes) -> float:
    """How loud a block of 16 bit samples is: the root mean square, 1.0 = as loud as it gets"""
    count = len(data) // 2
    if count == 0:
        return 0.0
    samples = array.array("h")
    samples.frombytes(data[:count * 2])
    if sys.byteorder != "little":
        samples.byteswap()
    return math.sqrt(sum(sample * sample for sample in samples) / count) / 32768.0


class SpeechEndDetector:
    """Tells from the loudness of one block after the other when the player has said something and is quiet again"""

    def __init__(self, level: float = DEFAULT_LEVEL, start_seconds: float = SPEECH_START_SECONDS,
                 end_seconds: float = SPEECH_END_SECONDS, block_seconds: float = BLOCK_SECONDS):
        self.level = level
        self.start_seconds = start_seconds
        self.end_seconds = end_seconds
        self.block_seconds = block_seconds
        self.__loud_seconds = 0.0
        self.__quiet_seconds = 0.0
        self.__speech_seconds = 0.0
        self.__loudest = 0.0
        self.__is_speaking = False

    def feed(self, level: float) -> Optional[tuple[float, float]]:
        """The loudness of the next block. Returns (how long the sentence was, how loud it was at the loudest) when a
        sentence has just ended, otherwise None"""
        if level >= self.level:
            self.__loud_seconds += self.block_seconds
            self.__quiet_seconds = 0.0
            self.__loudest = max(self.__loudest, level)
            if not self.__is_speaking and self.__loud_seconds >= self.start_seconds:
                self.__is_speaking = True
        else:
            self.__quiet_seconds += self.block_seconds
        if self.__loud_seconds > 0.0:
            # The sentence counts from its first loud moment on
            self.__speech_seconds += self.block_seconds
        if self.__quiet_seconds + 1e-9 < self.end_seconds:
            return None
        ended = (self.__speech_seconds - self.__quiet_seconds, self.__loudest) if self.__is_speaking else None
        # Quiet long enough: a sentence is over, or what was loud was too short to be one
        self.__loud_seconds = 0.0
        self.__speech_seconds = 0.0
        self.__loudest = 0.0
        self.__is_speaking = False
        self.__quiet_seconds = 0.0
        return ended


class WindowsMicrophone:
    """The default recording device of Windows, read through winmm in blocks of BLOCK_BYTES (16 kHz, mono, 16 bit)"""

    WAVE_MAPPER: int = 0xFFFFFFFF
    WAVE_FORMAT_PCM: int = 1
    WHDR_DONE: int = 0x1

    def __init__(self):
        from ctypes import wintypes

        class WaveFormat(ctypes.Structure):
            _fields_ = [("wFormatTag", wintypes.WORD), ("nChannels", wintypes.WORD), ("nSamplesPerSec", wintypes.DWORD),
                        ("nAvgBytesPerSec", wintypes.DWORD), ("nBlockAlign", wintypes.WORD), ("wBitsPerSample", wintypes.WORD),
                        ("cbSize", wintypes.WORD)]

        class WaveHeader(ctypes.Structure):
            _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", wintypes.DWORD), ("dwBytesRecorded", wintypes.DWORD),
                        ("dwUser", ctypes.c_size_t), ("dwFlags", wintypes.DWORD), ("dwLoops", wintypes.DWORD),
                        ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]

        self.__format_type = WaveFormat
        self.__header_type = WaveHeader
        winmm = ctypes.WinDLL("winmm")
        winmm.waveInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, ctypes.POINTER(WaveFormat), ctypes.c_size_t,
                                     ctypes.c_size_t, wintypes.DWORD]
        for name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
            getattr(winmm, name).argtypes = [ctypes.c_void_p, ctypes.POINTER(WaveHeader), ctypes.c_uint]
        for name in ("waveInStart", "waveInReset", "waveInClose"):
            getattr(winmm, name).argtypes = [ctypes.c_void_p]
        for name in ("waveInOpen", "waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer", "waveInStart", "waveInReset", "waveInClose"):
            getattr(winmm, name).restype = ctypes.c_uint
        self.__winmm = winmm
        self.__handle = ctypes.c_void_p()
        self.__buffers: list = []
        self.__headers: list = []
        self.__next = 0
        self.__is_open = False

    def open(self) -> str:
        """Opens the microphone. Returns why that did not work, or an empty text"""
        wave_format = self.__format_type(self.WAVE_FORMAT_PCM, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16, 0)
        result = self.__winmm.waveInOpen(ctypes.byref(self.__handle), self.WAVE_MAPPER, ctypes.byref(wave_format), 0, 0, 0)
        if result != 0:
            return f"Windows could not open the microphone (winmm error {result}). Is a recording device there and allowed for apps?"
        self.__is_open = True
        header_size = ctypes.sizeof(self.__header_type)
        for _ in range(BUFFER_COUNT):
            buffer = ctypes.create_string_buffer(BLOCK_BYTES)
            header = self.__header_type()
            header.lpData = ctypes.cast(buffer, ctypes.c_void_p)
            header.dwBufferLength = BLOCK_BYTES
            self.__buffers.append(buffer)
            self.__headers.append(header)
            if self.__winmm.waveInPrepareHeader(self.__handle, ctypes.byref(header), header_size) != 0 \
                    or self.__winmm.waveInAddBuffer(self.__handle, ctypes.byref(header), header_size) != 0:
                self.close()
                return "Windows could not hand buffers to the microphone."
        if self.__winmm.waveInStart(self.__handle) != 0:
            self.close()
            return "Windows could not start the microphone."
        return ""

    def read_block(self, timeout_seconds: float) -> Optional[bytes]:
        """The next block, or None if none came in that time"""
        header = self.__headers[self.__next]
        deadline = time.monotonic() + timeout_seconds
        while not header.dwFlags & self.WHDR_DONE:
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.01)
        data = self.__buffers[self.__next].raw[:header.dwBytesRecorded]
        header.dwFlags &= ~self.WHDR_DONE
        header.dwBytesRecorded = 0
        self.__winmm.waveInAddBuffer(self.__handle, ctypes.byref(header), ctypes.sizeof(self.__header_type))
        self.__next = (self.__next + 1) % len(self.__headers)
        return data

    def close(self) -> None:
        if not self.__is_open:
            return
        self.__is_open = False
        self.__winmm.waveInReset(self.__handle)
        for header in self.__headers:
            self.__winmm.waveInUnprepareHeader(self.__handle, ctypes.byref(header), ctypes.sizeof(self.__header_type))
        self.__winmm.waveInClose(self.__handle)
        self.__buffers = []
        self.__headers = []
        self.__next = 0


class MicWake:
    """Listens to the microphone in a thread of its own and calls on_speech_end(seconds, loudest) after every sentence
    of the player"""

    def __init__(self, on_speech_end: Callable[[float, float], None], level: float = DEFAULT_LEVEL,
                 make_microphone: Optional[Callable[[], object]] = None):
        self.on_speech_end = on_speech_end
        self.detector = SpeechEndDetector(min(max(level, LOWEST_LEVEL), HIGHEST_LEVEL))
        self.__make_microphone = make_microphone
        self.__stop = threading.Event()
        self.__thread: Optional[threading.Thread] = None

    def start(self) -> str:
        """Starts listening. Returns what to show at the start of the server"""
        if self.__make_microphone is None:
            if sys.platform != "win32":
                return "off (only on Windows)"
            self.__make_microphone = WindowsMicrophone
        self.__thread = threading.Thread(target=self.__run, name="mic-wake", daemon=True)
        self.__thread.start()
        return f"on, the default recording device of Windows, counts as speech from level {self.detector.level:g}"

    def stop(self) -> None:
        self.__stop.set()
        if self.__thread is not None:
            self.__thread.join(timeout=READ_TIMEOUT_SECONDS + 1.0)

    def __run(self) -> None:
        while not self.__stop.is_set():
            try:
                microphone = self.__make_microphone()
                problem = microphone.open()
            except Exception as error:
                problem = f"The microphone could not be opened: {error}"
                microphone = None
            if problem != "":
                log.info("MIC %s Trying again in %.0f s.", problem, REOPEN_SECONDS)
                self.__stop.wait(REOPEN_SECONDS)
                continue
            log.info("MIC listening: when the player has spoken, the open WAIT_FOR_EVENT ends.")
            try:
                self.__listen(microphone)
            except Exception:
                log.exception("MIC listening broke off.")
            finally:
                microphone.close()
            if not self.__stop.is_set():
                self.__stop.wait(REOPEN_SECONDS)

    def __listen(self, microphone) -> None:
        loudest = 0.0
        next_level_log = time.monotonic() + LEVEL_LOG_SECONDS
        while not self.__stop.is_set():
            data = microphone.read_block(READ_TIMEOUT_SECONDS)
            if data is None:
                log.info("MIC no sound came from the microphone for %.0f s, opening it again.", READ_TIMEOUT_SECONDS)
                return
            level = block_level(data)
            loudest = max(loudest, level)
            if time.monotonic() >= next_level_log:
                log.info("MIC loudest in the last %.0f s: %.4f (speech from %.4f).", LEVEL_LOG_SECONDS, loudest, self.detector.level)
                loudest = 0.0
                next_level_log = time.monotonic() + LEVEL_LOG_SECONDS
            ended = self.detector.feed(level)
            if ended is not None:
                seconds, loudest = ended
                log.info("MIC the player spoke for %.1f s (loudest %.3f): waking the AI.", seconds, loudest)
                self.on_speech_end(seconds, loudest)
