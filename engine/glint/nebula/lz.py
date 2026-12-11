"""`LZString.compressToEncodedURIComponent` (lz-string 1.5.0): the other half of
`glint.api.lzstring`, which only decompresses.

The screener opens a screen from `/screener?s=<compressed Screen JSON>` (SPEC §2.12). A screen
Nebula writes has no preset id to link to, so its card needs this encoding. A direct port of the
reference compressor; lz-string works on UTF-16 code units, so astral characters go in as
surrogate pairs. Tests check it against the vectors the JS library produced
(`tests/api/lz_vectors.json`) and round-trip it through the decompressor.
"""

from glint.api.lzstring import KEY_STR_URI_SAFE

_BITS_PER_CHAR = 6


class _Out:
    def __init__(self) -> None:
        self.chars: list[str] = []
        self.val = 0
        self.position = 0

    def bit(self, b: int) -> None:
        self.val = (self.val << 1) | b
        if self.position == _BITS_PER_CHAR - 1:
            self.position = 0
            self.chars.append(KEY_STR_URI_SAFE[self.val])
            self.val = 0
        else:
            self.position += 1

    def bits(self, value: int, n: int) -> None:
        """`n` bits of `value`, lowest first."""
        for _ in range(n):
            self.bit(value & 1)
            value >>= 1


def _code_units(text: str) -> list[int]:
    raw = text.encode("utf-16-le", "surrogatepass")
    return [int.from_bytes(raw[i : i + 2], "little") for i in range(0, len(raw), 2)]


def compress_to_encoded_uri_component(text: str) -> str:
    dictionary: dict[tuple[int, ...], int] = {}
    to_create: set[tuple[int, ...]] = set()
    w: tuple[int, ...] = ()
    enlarge_in = 2  # the first entry doesn't count
    dict_size = 3
    num_bits = 2
    out = _Out()

    def grow() -> None:
        nonlocal enlarge_in, num_bits
        enlarge_in -= 1
        if enlarge_in == 0:
            enlarge_in = 2**num_bits
            num_bits += 1

    def emit(entry: tuple[int, ...]) -> None:
        if entry in to_create:
            unit = entry[0]
            if unit < 256:
                out.bits(0, num_bits)
                out.bits(unit, 8)
            else:
                out.bits(1, num_bits)
                out.bits(unit, 16)
            grow()
            to_create.discard(entry)
        else:
            out.bits(dictionary[entry], num_bits)
        grow()

    for unit in _code_units(text):
        c = (unit,)
        if c not in dictionary:
            dictionary[c] = dict_size
            dict_size += 1
            to_create.add(c)
        wc = (*w, unit)
        if wc in dictionary:
            w = wc
            continue
        emit(w)
        dictionary[wc] = dict_size
        dict_size += 1
        w = c
    if w:
        emit(w)
    out.bits(2, num_bits)  # the end of the stream
    while True:  # flush the last character
        out.val <<= 1
        if out.position == _BITS_PER_CHAR - 1:
            out.chars.append(KEY_STR_URI_SAFE[out.val])
            break
        out.position += 1
    return "".join(out.chars)
