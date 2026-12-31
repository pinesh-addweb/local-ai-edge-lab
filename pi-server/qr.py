"""A QR code as SVG, made here: no library, no internet. Text up to 213 bytes, error correction M (15 % may be dirty)."""

# version: (correction bytes per block, [data bytes of each block], centres of the small squares)
_SIZES = {1: (10, [16], []), 2: (16, [28], [6, 18]), 3: (26, [44], [6, 22]), 4: (18, [32] * 2, [6, 26]), 5: (24, [43] * 2, [6, 30]),
          6: (16, [27] * 4, [6, 34]), 7: (18, [31] * 4, [6, 22, 38]), 8: (22, [38] * 2 + [39] * 2, [6, 24, 42]),
          9: (22, [36] * 3 + [37] * 2, [6, 26, 46]), 10: (26, [43] * 4 + [44], [6, 28, 50])}
_MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3, lambda r, c: (r // 2 + c // 3) % 2,
          lambda r, c: r * c % 2 + r * c % 3, lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)
_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x = _x << 1 ^ (0x11D if _x & 128 else 0)
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def correction(data, n):
    """The n Reed-Solomon bytes of a block."""
    gen = [1]
    for i in range(n):
        gen = [a ^ (_EXP[_LOG[b] + i] if b else 0) for a, b in zip(gen + [0], [0] + gen)]
    rest = list(data) + [0] * n
    for i in range(len(data)):
        lead = rest[i]
        for j, g in enumerate(gen) if lead else ():
            rest[i + j] ^= _EXP[_LOG[g] + _LOG[lead]]
    return rest[-n:]


def _bch(value, poly, extra):
    """The value followed by its check bits."""
    rest = value << extra
    while rest.bit_length() > extra:
        rest ^= poly << rest.bit_length() - extra - 1
    return value << extra | rest


def format_bits(mask):
    return _bch(mask, 0x537, 10) ^ 0x5412  # level M is 00


def _codewords(raw):
    version = next((v for v, (_, blocks, _) in _SIZES.items() if len(raw) + (2 if v < 10 else 3) <= sum(blocks)), None)
    if not version:
        raise ValueError("Too long for a QR code.")
    n, blocks, _ = _SIZES[version]
    size = sum(blocks)
    bits = "0100" + format(len(raw), "08b" if version < 10 else "016b") + "".join(format(b, "08b") for b in raw)
    bits += "0" * min(4, size * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(size - len(data))]
    parts, at = [], 0
    for b in blocks:
        parts.append(data[at:at + b])
        at += b
    fix = [correction(p, n) for p in parts]
    return version, [p[i] for i in range(max(blocks)) for p in parts if i < len(p)] + [f[i] for i in range(n) for f in fix]


def _penalty(m):
    n, bad = len(m), 0
    for lines in (m, list(zip(*m))):
        for line in lines:
            s = "".join("1" if x else "0" for x in line)
            run = 1
            for a, b in zip(s, s[1:] + "x"):
                if a == b:
                    run += 1
                else:
                    bad += run - 2 if run >= 5 else 0
                    run = 1
            bad += 40 * sum(s.startswith(p, i) for i in range(n - 10) for p in ("10111010000", "00001011101"))
    bad += 3 * sum(m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
    dark = sum(map(sum, m)) * 100 / n / n
    return bad + int(abs(dark - 50) / 5) * 10


def matrix(text):
    """Rows of True (dark) and False."""
    version, words = _codewords(text.encode("utf8"))
    n, centres = version * 4 + 17, _SIZES[version][2]
    m, fixed = [[False] * n for _ in range(n)], [[False] * n for _ in range(n)]

    def put(r, c, dark):
        if 0 <= r < n and 0 <= c < n:
            m[r][c], fixed[r][c] = bool(dark), True
    for i in range(n):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for r0, c0 in ((3, 3), (3, n - 4), (n - 4, 3)):
        for r in range(-4, 5):
            for c in range(-4, 5):
                put(r0 + r, c0 + c, max(abs(r), abs(c)) not in (2, 4))
    for r0 in centres:
        for c0 in centres:
            if (r0, c0) not in ((6, 6), (6, n - 7), (n - 7, 6)):
                for r in range(-2, 3):
                    for c in range(-2, 3):
                        put(r0 + r, c0 + c, max(abs(r), abs(c)) != 1)
    if version >= 7:
        bits = _bch(version, 0x1F25, 12)
        for i in range(18):
            put(i // 3, n - 11 + i % 3, bits >> i & 1)
            put(n - 11 + i % 3, i // 3, bits >> i & 1)

    def put_format(mask):
        bits = format_bits(mask)
        for i in range(15):
            on = bits >> i & 1
            put(i if i < 6 else i + 1 if i < 8 else n - 15 + i, 8, on)
            put(8, n - 1 - i if i < 8 else 7 if i == 8 else 14 - i, on)
        put(n - 8, 8, True)
    put_format(0)
    stream = "".join(format(w, "08b") for w in words)
    at, up, c = 0, True, n - 1
    while c > 0:
        c -= c == 6
        for r in range(n - 1, -1, -1) if up else range(n):
            for x in (c, c - 1):
                if not fixed[r][x]:
                    m[r][x] = at < len(stream) and stream[at] == "1"
                    at += 1
        up, c = not up, c - 2
    plain, best = [row[:] for row in m], None
    for k, mask in enumerate(_MASKS):
        m[:] = [[x != (not fixed[r][c] and mask(r, c) == 0) for c, x in enumerate(row)] for r, row in enumerate(plain)]
        put_format(k)
        score = _penalty(m)
        if best is None or score < best[0]:
            best = score, [row[:] for row in m]
    return best[1]


def svg(text, size=130):
    m = matrix(text)
    n = len(m) + 8  # four empty squares around it
    path = "".join(f"M{c + 4} {r + 4}h1v1h-1z" for r, row in enumerate(m) for c, x in enumerate(row) if x)
    return f'<svg role="img" aria-label="QR code" width="{size}" height="{size}" viewBox="0 0 {n} {n}" shape-rendering="crispEdges"><path fill="#fff" d="M0 0h{n}v{n}H0z"/><path d="{path}"/></svg>'
