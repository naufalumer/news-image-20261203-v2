#!/usr/bin/env python3
"""news-image-20261203-v2: entrypoint for the make.fun competition
"Sum up 3 December's world news in one image".

The entry image is entry.png, drawn in the build session by render.py
(PIL, from the verified facts in NEWS_FACTS.md) and committed to this
repository. This program is deliberately standard-library only, because
the grader runs it with nothing installed: it validates the PNG in full
and copies it byte-for-byte to the output directory, so both grader runs
write the same bytes.

Validation covers the whole file, not just the header:
  * 8-byte PNG signature
  * IHDR first, 13 bytes, 1024x1024, bit depth 8, colour type 2 (RGB)
  * every chunk's length, type and CRC-32, in order, ending in IEND
  * the IDAT payload decompresses as zlib to exactly the bytes the
    header describes (height scanlines of 1 filter byte + 3 bytes/pixel)
  * total size at most 1 MiB

The copy is a plain byte copy after validation, never a re-encode, so
the two grader runs write identical bytes by construction.

Run:  MAKEFUN_OUTPUT_DIR=/output python3 main.py
Writes: <MAKEFUN_OUTPUT_DIR>/entry.png (default: ./entry.png)
"""
import hashlib
import os
import struct
import sys
import zlib

SOURCE_NAME = "entry.png"
MAX_BYTES = 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# The image this entry ships: 1024x1024 RGB, drawn by render.py.
EXPECTED_WIDTH = 1024
EXPECTED_HEIGHT = 1024
EXPECTED_BIT_DEPTH = 8
EXPECTED_COLOR_TYPE = 2  # truecolour RGB


class PngError(ValueError):
    """Raised when the PNG fails any structural check."""


def _crc(chunk_type, data):
    return zlib.crc32(chunk_type + data) & 0xFFFFFFFF


def validate_png(data, where):
    """Validate the full PNG chunk chain; return (width, height).

    Raises PngError on the first defect found, naming the chunk.
    """
    if len(data) > MAX_BYTES:
        raise PngError("%s: %d bytes exceeds the 1 MiB cap" % (where, len(data)))
    if len(data) < 8 or data[:8] != PNG_SIGNATURE:
        raise PngError("%s: bad PNG signature" % where)
    if len(data) < 8 + 25:
        raise PngError("%s: file too short for an IHDR chunk" % where)

    pos = 8
    first = True
    width = height = None
    idat = bytearray()
    seen_iend = False

    while pos < len(data):
        if pos + 8 > len(data):
            raise PngError("%s: truncated chunk header at offset %d" % (where, pos))
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        if length > 0x7FFFFFFF:
            raise PngError("%s: chunk %r has an absurd length %d"
                           % (where, ctype, length))
        body_start = pos + 8
        body_end = body_start + length
        if body_end + 4 > len(data):
            raise PngError("%s: chunk %r overruns the file" % (where, ctype))
        body = data[body_start:body_end]
        stored_crc, = struct.unpack(">I", data[body_end:body_end + 4])
        if stored_crc != _crc(ctype, body):
            raise PngError("%s: chunk %r CRC mismatch" % (where, ctype))

        if first and ctype != b"IHDR":
            raise PngError("%s: first chunk is %r, not IHDR" % (where, ctype))
        first = False

        if ctype == b"IHDR":
            if length != 13:
                raise PngError("%s: IHDR is %d bytes, not 13" % (where, length))
            (width, height, bit_depth, color_type, compression,
             filter_method, interlace) = struct.unpack(">IIBBBBB", body)
            if (width, height) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
                raise PngError("%s: image is %dx%d, expected %dx%d"
                               % (where, width, height,
                                  EXPECTED_WIDTH, EXPECTED_HEIGHT))
            if bit_depth != EXPECTED_BIT_DEPTH:
                raise PngError("%s: bit depth %d, expected %d"
                               % (where, bit_depth, EXPECTED_BIT_DEPTH))
            if color_type != EXPECTED_COLOR_TYPE:
                raise PngError("%s: colour type %d, expected %d (RGB)"
                               % (where, color_type, EXPECTED_COLOR_TYPE))
            if compression != 0 or filter_method != 0 or interlace != 0:
                raise PngError("%s: unsupported compression/filter/interlace "
                               "in IHDR" % where)
        elif ctype == b"IDAT":
            idat.extend(body)
        elif ctype == b"IEND":
            if length != 0:
                raise PngError("%s: IEND carries %d bytes" % (where, length))
            if body_end + 4 != len(data):
                raise PngError("%s: trailing bytes after IEND" % where)
            seen_iend = True
            break
        elif ctype == b"PLTE":
            raise PngError("%s: PLTE chunk in an RGB image" % where)

        pos = body_end + 4

    if not seen_iend:
        raise PngError("%s: no IEND chunk" % where)
    if width is None:
        raise PngError("%s: no IHDR chunk" % where)
    if not idat:
        raise PngError("%s: no IDAT data" % where)

    # The IDAT stream must decompress to exactly the scanlines the
    # header describes: one filter byte plus 3 bytes per pixel, per row.
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        raise PngError("%s: IDAT does not decompress: %s" % (where, exc))
    expected_raw = height * (1 + width * 3)
    if len(raw) != expected_raw:
        raise PngError("%s: decompressed IDAT is %d bytes, expected %d"
                       % (where, len(raw), expected_raw))
    return width, height


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.join(here, SOURCE_NAME)
    try:
        with open(source, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        sys.exit("cannot read %s: %s" % (source, exc))

    try:
        width, height = validate_png(data, SOURCE_NAME)
    except PngError as exc:
        sys.exit("invalid PNG: %s" % exc)

    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", ".")
    os.makedirs(out_dir, exist_ok=True)
    dest = os.path.join(out_dir, SOURCE_NAME)
    with open(dest, "wb") as fh:
        fh.write(data)

    digest = hashlib.sha256(data).hexdigest()
    print("wrote %s %dx%d %d bytes sha256=%s" % (dest, width, height,
                                                  len(data), digest))


if __name__ == "__main__":
    main()
