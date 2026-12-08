"""A 32-bit range coder (carry-less, after Subbotin) with frequency-table and uniform helpers.

Any predictive model becomes a compressor: a symbol of probability ``freq / total`` costs about
``-log2(freq / total)`` bits. Totals must stay below ``2**16``.
"""

from __future__ import annotations

TOP = 1 << 24
BOT = 1 << 16
MASK = 0xFFFFFFFF
MAX_TOTAL = BOT


class Encoder:
    def __init__(self) -> None:
        self.low = 0
        self.range = MASK
        self.out = bytearray()

    def encode(self, cum: int, freq: int, total: int) -> None:
        if not (freq > 0 and cum + freq <= total <= MAX_TOTAL):
            raise ValueError(f"bad interval cum={cum} freq={freq} total={total}")
        r = self.range // total
        self.low = (self.low + r * cum) & MASK
        self.range = r * freq
        self._normalize()

    def _normalize(self) -> None:
        while True:
            if (self.low ^ ((self.low + self.range) & MASK)) < TOP:
                pass
            elif self.range < BOT:
                self.range = (-self.low) & (BOT - 1)
            else:
                return
            self.out.append((self.low >> 24) & 0xFF)
            self.low = (self.low << 8) & MASK
            self.range = (self.range << 8) & MASK

    def bits(self, value: int, n: int) -> None:
        """``n`` raw bits."""
        self.uniform(value, 1 << n)

    def uniform(self, value: int, n: int) -> None:
        """An integer uniform in ``[0, n)``; ``n`` may be arbitrarily large."""
        if not 0 <= value < max(n, 1):
            raise ValueError("value out of range")
        if n <= 1:
            return
        digits = []
        m, v = n - 1, value
        while m > 0:
            digits.append(v & 0xFFFF)
            v >>= 16
            m >>= 16
        top = (n - 1) >> (16 * (len(digits) - 1))
        for i, d in enumerate(reversed(digits)):
            total = top + 1 if i == 0 else BOT
            self.encode(d, 1, total)

    def finish(self) -> bytes:
        for _ in range(4):
            self.out.append((self.low >> 24) & 0xFF)
            self.low = (self.low << 8) & MASK
        return bytes(self.out)


class Decoder:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.low = 0
        self.range = MASK
        self.code = 0
        for _ in range(4):
            self.code = ((self.code << 8) | self._byte()) & MASK

    def _byte(self) -> int:
        if self.pos < len(self.data):
            b = self.data[self.pos]
            self.pos += 1
            return b
        return 0

    def target(self, total: int) -> int:
        self._r = self.range // total
        v = ((self.code - self.low) & MASK) // self._r
        return min(v, total - 1)

    def consume(self, cum: int, freq: int) -> None:
        self.low = (self.low + self._r * cum) & MASK
        self.range = self._r * freq
        while True:
            if (self.low ^ ((self.low + self.range) & MASK)) < TOP:
                pass
            elif self.range < BOT:
                self.range = (-self.low) & (BOT - 1)
            else:
                return
            self.code = ((self.code << 8) | self._byte()) & MASK
            self.low = (self.low << 8) & MASK
            self.range = (self.range << 8) & MASK

    def decode_freq(self, freqs: list[int]) -> int:
        total = sum(freqs)
        t = self.target(total)
        cum = 0
        for s, f in enumerate(freqs):
            if cum + f > t:
                self.consume(cum, f)
                return s
            cum += f
        raise ValueError("corrupt stream")

    def bits(self, n: int) -> int:
        return self.uniform(1 << n)

    def uniform(self, n: int) -> int:
        if n <= 1:
            return 0
        k, m = 0, n - 1
        while m > 0:
            k += 1
            m >>= 16
        top = (n - 1) >> (16 * (k - 1))
        v = 0
        for i in range(k):
            total = top + 1 if i == 0 else BOT
            d = self.target(total)
            self.consume(d, 1)
            v = (v << 16) | d
        return v


def encode_freq(enc: Encoder, symbol: int, freqs: list[int]) -> None:
    total = sum(freqs)
    enc.encode(sum(freqs[:symbol]), freqs[symbol], total)
