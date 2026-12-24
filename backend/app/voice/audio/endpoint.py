"""Endpointing: watch a nonstop stream of microphone audio and decide when the customer starts and stops talking.

    frames in (16 kHz, 16-bit) ─► chunk ─► "is this speech?" ─► "speech_start" ... quiet for N ms ─► "speech_end"

Two judges answer "is this speech?", behind the same feed() interface:

    EnergyEndpointer   loudness (RMS). No model, but a fan, traffic or the TV counts as "speech", so it needs a
                       long silence window (700 ms) to be safe.
    SileroEndpointer   Silero VAD, a 2 MB neural network trained to tell VOICE from noise. Because it rarely
                       mistakes noise for speech, or a soft syllable for silence, we can end the turn sooner (400 ms).

The silence window is the biggest single latency knob in the whole agent: every turn waits for it.
Time here is counted in SAMPLES, not the wall clock: 16,000 samples = 1 second, whatever the network does.
Copied from Earshot (backend/app/duplex/endpoint.py); only the model path changed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

RATE = 16_000
SILERO_MODEL = Path(__file__).resolve().parents[3] / "models" / "silero_vad.onnx"  # backend/models (MIT, Silero)


@dataclass
class Event:
    kind: str  # "speech_start" | "speech_confirmed" | "maybe_end" | "speech_end"
    audio: bytes = b""  # the utterance so far (int16 PCM), including a little before the start
    speech_ms: float = 0.0
    pause: int = 0  # a speech_end with the same pause number as a maybe_end ended at that same pause
    quiet_ms: float = 0.0  # speech_end: how much silence ended the turn (400 ms, or up to max_silence_ms if held)


@dataclass
class Endpointer:
    """The turn logic. Subclasses only decide, chunk by chunk, whether a chunk is speech."""

    silence_ms: int = 700  # this much non-speech after speech = the turn is over
    min_speech_ms: int = 200  # shorter blips (a cough, a click) are not speech
    preroll_ms: int = 300  # keep this much audio from just before speech_start, so the first syllable survives
    max_ms: int = 25_000  # the transcriber takes at most 30 s
    chunk: int = 320  # samples per judgement (20 ms)
    early_ms: int = 200  # this much quiet = "maybe done": the caller may start transcribing early (0 = off)
    confirm_ms: int = 500  # this much speech = really talking (not a cough, an echo of the agent, a voice nearby)
    max_silence_ms: int = 1200  # a HELD pause ("Thursday and…") ends after this much silence at the latest

    _pending: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int16))
    _pre: list[np.ndarray] = field(default_factory=list)
    _utt: list[np.ndarray] = field(default_factory=list)
    _speaking: bool = False
    _voiced: int = 0  # chunks judged speech, in this utterance
    _quiet: int = 0  # chunks of non-speech since the last speech chunk
    _pause: int = 0  # counts pauses; never reset, so an old maybe_end can never match a later speech_end
    _early_sent: bool = False
    _hold: bool = False  # the caller asked to wait longer in this pause (smart turn: "not finished yet")
    _hold_ms: int = 0  # how long, at most, while held

    @property
    def speaking(self) -> bool:
        return self._speaking

    @property
    def chunk_ms(self) -> float:
        return self.chunk * 1000 / RATE

    def feed(self, pcm: bytes) -> list[Event]:
        """Give it any amount of audio; get back the events it caused (usually none)."""
        self._pending = np.concatenate([self._pending, np.frombuffer(pcm, np.int16)])
        events: list[Event] = []
        while len(self._pending) >= self.chunk:
            chunk, self._pending = self._pending[: self.chunk], self._pending[self.chunk :]
            event = self._step(chunk)
            if event:
                events.append(event)
        return events

    def so_far(self) -> bytes:
        """The utterance up to now (for live words on screen); empty when nobody is talking."""
        return np.concatenate(self._utt).tobytes() if self._speaking and self._utt else b""

    @property
    def quiet_ms(self) -> float:
        return self._quiet * self.chunk_ms

    def reset(self) -> None:
        self._utt, self._speaking, self._voiced, self._quiet, self._early_sent = [], False, 0, 0, False
        self._hold = False

    def hold(self, max_ms: int | None = None) -> None:
        """Do not end this pause at silence_ms: wait for release()/end_now(), more speech, or max_ms of silence."""
        if self._speaking:
            self._hold, self._hold_ms = True, max_ms or self.max_silence_ms

    def release(self) -> Event | None:
        """Undo hold(): the pause ends at silence_ms as usual, or now if that much silence has already passed."""
        self._hold = False
        if self._speaking and self._quiet * self.chunk_ms >= self.silence_ms:
            return self._finish(self._voiced * self.chunk_ms)
        return None

    def end_now(self) -> Event | None:
        """End the turn at once (the caller decided the speaker has finished). None if they are talking again."""
        if not self._speaking or self._quiet == 0:
            return None
        return self._finish(self._voiced * self.chunk_ms)

    @property
    def pause(self) -> int:
        return self._pause

    def is_speech(self, chunk: np.ndarray) -> bool:
        raise NotImplementedError

    def _step(self, chunk: np.ndarray) -> Event | None:
        speech = self.is_speech(chunk)
        if not self._speaking:
            self._pre.append(chunk)
            if len(self._pre) * self.chunk_ms > self.preroll_ms:
                self._pre.pop(0)
            if not speech:
                return None
            self._speaking, self._utt, self._voiced, self._quiet = True, list(self._pre), 0, 0
            return Event("speech_start")
        self._utt.append(chunk)
        if speech:
            self._voiced += 1
            self._quiet = 0
            if self._early_sent:  # they kept talking: that "maybe" was wrong
                self._pause, self._early_sent = self._pause + 1, False
            self._hold = False  # a new pause will be judged again
            if self._voiced == round(self.confirm_ms / self.chunk_ms):
                return Event("speech_confirmed", speech_ms=self._voiced * self.chunk_ms)
        else:
            self._quiet += 1
        too_long = len(self._utt) * self.chunk_ms >= self.max_ms
        speech_ms = self._voiced * self.chunk_ms
        limit = self._hold_ms if self._hold else self.silence_ms
        if self._quiet * self.chunk_ms < limit and not too_long:
            early = 0 < self.early_ms < self.silence_ms and self._quiet == round(self.early_ms / self.chunk_ms)
            if early and speech_ms >= self.min_speech_ms:
                self._early_sent = True
                return Event("maybe_end", np.concatenate(self._utt).tobytes(), speech_ms, self._pause)
            return None
        return self._finish(speech_ms)

    def _finish(self, speech_ms: float) -> Event:
        audio, pause, quiet_ms = np.concatenate(self._utt).tobytes(), self._pause, self._quiet * self.chunk_ms
        self.reset()
        self._pre = []
        self._pause += 1
        if speech_ms < self.min_speech_ms:
            return Event("speech_end", b"", speech_ms, pause, quiet_ms)  # a blip: the caller ignores empty audio
        return Event("speech_end", audio, speech_ms, pause, quiet_ms)


@dataclass
class EnergyEndpointer(Endpointer):
    """Loudness: speech = clearly louder than the room's noise floor, learned in the first 200 ms."""

    floor: float = 0.006  # never treat anything quieter than this as speech (RMS of float audio, 0..1)
    _noise: float = 0.0
    _chunks_seen: int = 0

    def is_speech(self, chunk: np.ndarray) -> bool:
        level = float(np.sqrt(np.mean((chunk.astype(np.float32) / 32768) ** 2)))
        self._chunks_seen += 1
        if self._chunks_seen <= 10:  # the first 200 ms: learn how loud the room is
            self._noise += level / 10
            return False
        return level > max(self.floor, self._noise * 3)


@dataclass
class SileroEndpointer(Endpointer):
    """Silero VAD v5: a speech probability for every 32 ms chunk.

    Hysteresis, like Silero's own helper: a chunk STARTS speech at p >= 0.5, but while someone is talking it
    only counts as silence below 0.35. So a soft syllable in the middle of a word doesn't end the turn.
    """

    # 400, not 300: Earshot's test clip paused 288 ms mid-sentence; real people pause longer than that.
    silence_ms: int = 400
    chunk: int = 512  # the model takes exactly 512 samples at 16 kHz
    threshold: float = 0.5
    _session: object = None
    _state: np.ndarray = field(default_factory=lambda: np.zeros((2, 1, 128), np.float32))
    _context: np.ndarray = field(default_factory=lambda: np.zeros((1, 64), np.float32))  # last 64 samples
    last_p: float = 0.0

    def __post_init__(self) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = opts.intra_op_num_threads = 1  # tiny model: one thread is fastest
        self._session = ort.InferenceSession(str(SILERO_MODEL), sess_options=opts, providers=["CPUExecutionProvider"])

    def probability(self, chunk: np.ndarray) -> float:
        x = np.concatenate([self._context, (chunk.astype(np.float32) / 32768)[None, :]], axis=1)
        out, self._state = self._session.run(  # type: ignore[attr-defined]
            None, {"input": x, "state": self._state, "sr": np.array(RATE, dtype=np.int64)}
        )
        self._context = x[:, -64:]
        return float(out[0][0])

    def is_speech(self, chunk: np.ndarray) -> bool:
        self.last_p = self.probability(chunk)
        return self.last_p >= (self.threshold - 0.15 if self._speaking else self.threshold)


def make_endpointer(kind: str = "silero", silence_ms: int | None = None) -> Endpointer:
    ep: Endpointer = SileroEndpointer() if kind == "silero" else EnergyEndpointer()
    if silence_ms is not None:
        ep.silence_ms = silence_ms
    return ep
