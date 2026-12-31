"""The QR code: against published values, and read back by a small reader written the other way round."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi-server"))
import qr


def read(m):
    """Matrix → text. Finds version and mask in the picture itself, and checks every block's correction bytes."""
    n = len(m)
    v = (n - 17) // 4
    f = sum(m[i if i < 6 else i + 1 if i < 8 else n - 15 + i][8] << i for i in range(15))
    f2 = sum(m[8][n - 1 - i if i < 8 else 7 if i == 8 else 14 - i] << i for i in range(15))
    assert f == f2
    mask = next(k for k in range(8) if qr.format_bits(k) == f)
    centres = qr._SIZES[v][2]

    def taken(r, c):
        if r == 6 or c == 6 or r < 9 and (c < 9 or c >= n - 8) or r >= n - 8 and c < 9:
            return True
        if v >= 7 and (r < 6 and n - 11 <= c < n - 8 or c < 6 and n - 11 <= r < n - 8):
            return True
        return any(abs(r - a) < 3 and abs(c - b) < 3 for a in centres for b in centres if (a, b) not in ((6, 6), (6, n - 7), (n - 7, 6)))
    bits, col, up = [], n - 1, True
    while col > 0:
        if col == 6:
            col = 5
        for r in (reversed(range(n)) if up else range(n)):
            bits += [m[r][c] ^ (qr._MASKS[mask](r, c) == 0) for c in (col, col - 1) if not taken(r, c)]
        up, col = not up, col - 2
    words = [sum(b << 7 - j for j, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits) // 8 * 8, 8)]
    ecc, sizes, _ = qr._SIZES[v]
    blocks, at = [[] for _ in sizes], 0
    for i in range(max(sizes)):
        for k, s in enumerate(sizes):
            if i < s:
                blocks[k].append(words[at])
                at += 1
    for k, b in enumerate(blocks):
        assert [words[at + k + i * len(sizes)] for i in range(ecc)] == qr.correction(b, ecc)
    s = "".join(format(x, "08b") for b in blocks for x in b)
    size = 8 if v < 10 else 16
    assert s[:4] == "0100"
    length = int(s[4:4 + size], 2)
    return bytes(int(s[4 + size + i * 8:12 + size + i * 8], 2) for i in range(length)).decode("utf8")


class Qr(unittest.TestCase):
    def test_published_values(self):
        self.assertEqual(qr.correction([32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17], 10),
                         [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])  # HELLO WORLD, 1-M
        self.assertEqual(format(qr.format_bits(0), "015b"), "101010000010010")
        self.assertEqual(format(qr.format_bits(5), "015b"), "100000011001110")
        self.assertEqual(format(qr._bch(7, 0x1F25, 12), "018b"), "000111110010010100")

    def test_every_length_reads_back(self):
        for n in list(range(1, 214, 7)) + [14, 26, 42, 62, 84, 106, 122, 152, 180, 213]:
            text = ("upi://pay?pa=shop@bank&am=1250.50&cu=INR&tn=" * 6)[:n]
            self.assertEqual(read(qr.matrix(text)), text)
        self.assertEqual(read(qr.matrix("ગુજરાતી ₹")), "ગુજરાતી ₹")

    def test_too_long(self):
        self.assertRaises(ValueError, qr.matrix, "x" * 214)


if __name__ == "__main__":
    unittest.main()
