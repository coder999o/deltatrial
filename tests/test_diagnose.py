"""Check fresh encodings without running or reviewing a benchmark."""

from contextlib import redirect_stderr, redirect_stdout
import io
import unittest

from deltatrial.diagnose import first_differing_byte


class DiagnosisTests(unittest.TestCase):
    def test_position_is_a_zero_based_byte_offset_including_prefixes(self):
        for expected, actual, position in (
            (b"", b"", None), (b"", b"x", 0), (b"\xff", b"\x00", 0),
            (b"abc", b"abc", None), (b"abc", b"abcd", 3),
            (b"ab\x00cd", b"ab\x00ed", 3), ("éa".encode(), "éb".encode(), 2),
        ):
            with self.subTest(expected=expected, actual=actual):
                self.assertEqual(first_differing_byte(expected, actual), position)
                self.assertEqual(first_differing_byte(actual, expected), position)

    def test_independent_chunk_boundaries_do_not_change_the_offset(self):
        expected = b"abc\x00def"
        for actual, offset in ((expected, None), (b"abc\x00dex", 6), (b"abc", 3)):
            for i in range(len(expected) + 1):
                for j in range(len(actual) + 1):
                    with self.subTest(actual=actual, i=i, j=j):
                        left = iter([expected[:i], b"", expected[i:]])
                        right = iter([actual[:j], actual[j:], b""])
                        self.assertEqual(first_differing_byte(left, right), offset)

    def test_large_prefix_crosses_blocks_and_unequal_chunks(self):
        prefix = b"abc" * 50000
        for tail, offset in ((b"x", None), (b"y", len(prefix)), (b"", len(prefix))):
            with self.subTest(tail=tail):
                actual = [prefix[:3], prefix[3:], tail]
                self.assertEqual(first_differing_byte(prefix + b"x", actual), offset)

    def test_stops_at_first_difference_without_printing_or_closing_streams(self):
        left = iter([b"private-a", b"unread"])
        right = iter([b"private-", b"b", b"also unread"])
        with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            offset = first_differing_byte(left, right)
        self.assertEqual(offset, 8)
        self.assertEqual((stdout.getvalue(), stderr.getvalue()), ("", ""))
        self.assertEqual(next(left), b"unread")
        self.assertEqual(next(right), b"also unread")

    def test_shared_or_exhausted_iterator_cannot_report_a_match(self):
        shared = iter([b"x", b"x"])
        with self.assertRaises(ValueError):
            first_differing_byte(shared, shared)

        class Wrapped:
            def __iter__(self):
                return shared

        with self.assertRaises(ValueError):
            first_differing_byte(Wrapped(), Wrapped())
        self.assertEqual(list(shared), [b"x", b"x"])
        for empty in (shared, [], [b"", b""]):
            with self.assertRaises(ValueError):
                first_differing_byte(b"", empty)
        reusable = [b"same"]
        self.assertIsNone(first_differing_byte(reusable, reusable))

    def test_invalid_chunk_is_not_a_difference_or_end_of_stream(self):
        for invalid in ("private", bytearray(), memoryview(b""), None, [b"a", "private"]):
            with self.subTest(invalid=invalid), self.assertRaises(TypeError) as exc:
                first_differing_byte(invalid, b"a")
            self.assertNotIn("private", str(exc.exception))

    def test_read_error_after_matching_prefix_propagates(self):
        def interrupted():
            yield b"ab"
            raise OSError("interrupted")

        with self.assertRaisesRegex(OSError, "interrupted"):
            first_differing_byte(b"ab", interrupted())
