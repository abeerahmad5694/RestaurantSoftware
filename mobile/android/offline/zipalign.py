#!/usr/bin/env python3
"""
zipalign clone — rewrites an APK so Android can mmap its entries.

Everything is written STORED (uncompressed) and 4-byte aligned, which satisfies
the two hard requirements:

  * every entry's data starts on a 4-byte boundary
  * `resources.arsc` is stored and 4-byte aligned (mandatory since Android 11)

Shared libraries (`lib/*/*.so`) get 4096-byte alignment. The trade-off is a
slightly larger file (a WebView shell is ~1 MB either way), in exchange for a
predictable, spec-compliant layout.

Usage: python3 zipalign.py -f 4 in.apk out.apk
"""

import argparse
import struct
import zipfile
import zlib

DEFAULT_ALIGN = 4
SO_ALIGN = 4096


def alignment_for(name, stored_align):
    return SO_ALIGN if name.endswith('.so') else stored_align


def realign(source, target, stored_align=DEFAULT_ALIGN):
    with zipfile.ZipFile(source) as src:
        entries = [(info, src.read(info.filename)) for info in src.infolist()]
    # AndroidManifest.xml first: some installers and tools expect it to lead.
    entries.sort(key=lambda pair: (pair[0].filename != 'AndroidManifest.xml',
                                   pair[0].filename))

    with open(target, 'wb') as out:
        central = []
        for info, data in entries:
            name = info.filename.encode('utf-8')
            crc = zlib.crc32(data) & 0xFFFFFFFF
            align = alignment_for(info.filename, stored_align)

            header_len = 30 + len(name)
            extra = b''
            pad = (-(out.tell() + header_len)) % align
            if pad:
                if pad < 4:
                    pad += align          # an extra field is at least 4 bytes
                extra = struct.pack('<HH', 0xD935, pad - 4) + b'\x00' * (pad - 4)

            offset = out.tell()
            out.write(struct.pack(
                '<IHHHHHIIIHH',
                0x04034B50,                  # local file header
                20,                          # version needed
                0,                           # flags
                0,                           # method: stored
                info.date_time[3] << 11 | info.date_time[4] << 5 | info.date_time[5] // 2,
                max(0, info.date_time[0] - 1980) << 9 | info.date_time[1] << 5 | info.date_time[2],
                crc, len(data), len(data), len(name), len(extra)))
            out.write(name)
            out.write(extra)
            out.write(data)
            central.append((info, name, crc, len(data), offset, len(extra)))

        cd_start = out.tell()
        for info, name, crc, size, offset, extra_len in central:
            out.write(struct.pack(
                '<IHHHHHHIIIHHHHHII',
                0x02014B50,                  # central directory header
                20, 20, 0, 0,
                info.date_time[3] << 11 | info.date_time[4] << 5 | info.date_time[5] // 2,
                max(0, info.date_time[0] - 1980) << 9 | info.date_time[1] << 5 | info.date_time[2],
                crc, size, size, len(name), extra_len,
                0, 0, 0, 0, offset))
            out.write(name)
            out.write(b'\x00' * extra_len)
        cd_size = out.tell() - cd_start
        out.write(struct.pack('<IHHHHIIH', 0x06054B50, 0, 0,
                              len(central), len(central), cd_size, cd_start, 0))


def verify(apk_path, stored_align=DEFAULT_ALIGN):
    """Check the two rules Android actually enforces, plus zip integrity."""
    problems = []
    with zipfile.ZipFile(apk_path) as archive:
        bad = archive.testzip()
        if bad:
            problems.append(f'corrupt entry: {bad}')
        infos = archive.infolist()
        archive.fp.seek(0)
        raw = archive.fp.read()
        for info in infos:
            offset = info.header_offset + 30 + len(info.filename.encode('utf-8')) + len(info.extra)
            if info.compress_type == zipfile.ZIP_STORED:
                align = alignment_for(info.filename, stored_align)
                if offset % align:
                    problems.append(f'{info.filename} at {offset} not {align}-byte aligned')
        arsc = next((i for i in infos if i.filename == 'resources.arsc'), None)
        if arsc is None:
            problems.append('resources.arsc missing')
        elif arsc.compress_type != zipfile.ZIP_STORED:
            problems.append('resources.arsc is compressed')
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('-f', action='store_true', help='overwrite output (for parity with zipalign)')
    parser.add_argument('alignment', nargs='?', default='4')
    parser.add_argument('source')
    parser.add_argument('target')
    args = parser.parse_args()
    align = int(args.alignment) if args.alignment.isdigit() else DEFAULT_ALIGN
    realign(args.source, args.target, align)
    problems = verify(args.target, align)
    if problems:
        raise SystemExit('zipalign verify failed:\n  ' + '\n  '.join(problems))
    print(f'zipalign: {args.target} (aligned, verified)')


if __name__ == '__main__':
    main()
