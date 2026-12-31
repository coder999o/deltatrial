"""Locate differences between fresh local encodings outside measurement."""

from collections.abc import Iterable, Iterator


def _chunks(data: bytes | Iterable[bytes]) -> Iterator[bytes]:
    if isinstance(data, bytes):
        return iter((data,))
    if isinstance(data, (str, bytearray, memoryview)):
        raise TypeError("expected bytes or an iterable of byte chunks")
    return iter(data)


def _views(chunks: Iterator[bytes], *, allow_empty: bool) -> Iterator[memoryview]:
    has_data = False
    for chunk in chunks:
        if not isinstance(chunk, bytes):
            raise TypeError("each encoded chunk must be bytes")
        view = memoryview(chunk)
        if view:
            has_data = True
            yield view
    if not has_data and not allow_empty:
        raise ValueError("empty or exhausted stream, use b'' for an empty encoding")


def first_differing_byte(
    expected: bytes | Iterable[bytes], actual: bytes | Iterable[bytes],
) -> int | None:
    """Return the first zero-based byte offset that differs, or None if equal.

    A shorter matching prefix differs at its length. Each input may be
    bytes or an independent finite stream of bytes containing data. Chunk
    boundaries do not matter. Stop at the first difference without checking
    the rest of either stream. The caller owns the streams and their cleanup.
    """
    expected_chunks = _chunks(expected)
    actual_chunks = _chunks(actual)
    if expected_chunks is actual_chunks:
        raise ValueError("expected and actual must have independent iterators")

    left = _views(expected_chunks, allow_empty=isinstance(expected, bytes))
    right = _views(actual_chunks, allow_empty=isinstance(actual, bytes))
    a, b = next(left, None), next(right, None)
    offset = 0
    while a is not None and b is not None:
        # Skip matching blocks without copying or scanning every byte in Python.
        size = min(len(a), len(b), 64 * 1024)
        if a[:size] != b[:size]:
            return offset + next(i for i in range(size) if a[i] != b[i])
        offset += size
        a = a[size:] if size < len(a) else next(left, None)
        b = b[size:] if size < len(b) else next(right, None)
    return None if a is None and b is None else offset
