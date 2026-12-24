"""Cut a stream of text into sentences, so speech can start before the whole reply is voiced (from Earshot).

    tokens:     "Haan" " ji" "," " aapka" " order" " 10" " minute" " mein" " aa" " jayega" "." " Kuch" ...
    sentences:  "Haan ji, aapka order 10 minute mein aa jayega."   <- speak this now
                "Kuch aur chahiye?"                                 <- then this

A boundary is . ! ? or the Hindi danda । (and ॥), but only once we see what comes next:
    "Rs. 250"   abbreviation, not an end
    "2.5 km"    decimal, not an end
    "order."    end, if followed by a space or a new line (or the stream ends)

If no boundary comes for a long time, cut at the last comma so the speaker is not kept waiting.

early_first (live calls): the FIRST chunk may end sooner, at a comma, a dash or before "kyunki"/"lekin"/"because",
once it has at least first_min_chars. Every ~10 characters the voice waits for is ~50 ms of silence on the line.
"""

from __future__ import annotations

ENDERS = ".!?।॥"
ABBREVIATIONS = set("dr mr mrs ms rs vs etc e.g i.e approx st sr jr hrs a.m p.m".split())
PAUSES = ",;—–"  # a natural pause: fine to start speaking there
JOINERS = set("kyunki kyonki lekin magar क्योंकि लेकिन मगर because but".split())  # a new clause starts here


class SentenceSplitter:
    def __init__(
        self,
        max_chars: int = 160,
        soft_after: int = 90,
        early_first: bool = False,
        first_min_chars: int = 25,
        pause_min_chars: int = 10,
    ):
        self.buf = ""
        self.emitted = 0
        self.early_first, self.first_min_chars = early_first, first_min_chars
        self.pause_min_chars = pause_min_chars
        self.max_chars = max_chars  # force a cut beyond this many characters
        self.soft_after = soft_after  # when forcing, prefer a comma after this many

    def feed(self, piece: str) -> list[str]:
        """Add text; return every sentence that is now complete."""
        self.buf += piece
        out = []
        while True:
            cut = self._boundary()
            if cut is None:
                break
            sentence, self.buf = self.buf[:cut].strip(), self.buf[cut:]
            if sentence:
                out.append(sentence)
                self.emitted += 1
        return out

    def flush(self) -> list[str]:
        """The stream ended: whatever is left is the last sentence."""
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []

    def _boundary(self) -> int | None:
        b = self.buf
        early = self.early_first and self.emitted == 0
        for i, ch in enumerate(b):
            if early and i + 1 < len(b) and b[i + 1].isspace():
                if ch in PAUSES and i >= self.pause_min_chars:
                    return i + 1  # "जी राहुल जी, आपका पार्सल…" → speak "जी राहुल जी," now (a comma is a real pause)
                if not ch.isspace() and i >= self.first_min_chars:
                    word_start = b.rfind(" ", 0, i) + 1
                    if b[word_start : i + 1].lower() in JOINERS and word_start > self.first_min_chars:
                        return word_start  # "…nahi ho paya kyunki …" → speak "…nahi ho paya" now
            if ch == "\n" and b[:i].strip():
                return i + 1
            if ch not in ENDERS:
                continue
            j = i + 1
            while j < len(b) and b[j] in ENDERS + "\"')”’":
                j += 1  # "Sach?!" or a closing quote belongs to this sentence
            if j >= len(b):
                return None  # we cannot know yet: "2." might become "2.5"
            if not b[j].isspace():
                continue  # "2.5", "e.g.", "www.site.in"
            if ch == "." and self._is_abbreviation(b[:i]):
                continue
            return j
        if len(b) > self.max_chars:
            comma = b.rfind(",", self.soft_after, self.max_chars)
            space = b.rfind(" ", 0, self.max_chars)
            return (comma + 1) if comma != -1 else (space + 1 if space > 0 else self.max_chars)
        return None

    @staticmethod
    def _is_abbreviation(before: str) -> bool:
        word = before.rsplit(None, 1)[-1].lower() if before.split() else ""
        return word in ABBREVIATIONS or (len(word) == 1 and word.isalpha())  # "A. Sharma"


def split_all(text: str) -> list[str]:
    s = SentenceSplitter()
    return s.feed(text) + s.flush()
