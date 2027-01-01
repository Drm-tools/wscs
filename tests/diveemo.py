"""Replay the synthetic Diveemo profile via the ordinary WSCS File encoder."""
import argparse
import binascii
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TYPE5 = bytes.fromhex("1c 50 00 54 56 00 00 30 00 05 80 90 20 19 20 0c")


def frames(raw):
    """Read byte-aligned AF packets from the finite MDI recording."""
    while raw:
        end = 10 + int.from_bytes(raw[2:6], "big")
        if raw[:2] != b"AF" or raw[8:10] != b"\x90T" or len(raw) < end+2:
            raise ValueError("Invalid AF frame")
        if binascii.crc_hqx(raw[:end], 0xffff) ^ 0xffff != int.from_bytes(raw[end:end+2], "big"):
            raise ValueError("AF CRC mismatch")
        tags = {}
        pos = 10
        while pos < end:
            bits = int.from_bytes(raw[pos+4:pos+8], "big")
            stop = pos + 8 + bits // 8
            if bits % 8 or stop > end:
                raise ValueError("Invalid MDI tag length")
            tags[raw[pos:pos+4]] = raw[pos+8:stop]
            pos = stop
        yield tags
        raw = raw[end+2:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="DRTV/vectors/diveemo-lab.mdi")
    args = parser.parse_args()
    source = list(frames(args.reference.read_bytes()))
    if len(source) != 51 or TYPE5 not in source[0][b"sdc_"]:
        raise ValueError("Expected the Mode A Diveemo lab vector with SDC TV")
    for frame in source:
        service = (int.from_bytes(frame[b"fac_"][:8], "big") >> 7) & 0x3f
        if service != (0x20 | 27) or len(frame[b"str0"]) != 2749:
            raise ValueError("Expected a data service with FAC 27 and 2749 bytes per frame")
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        xml = "services-diveemo.xml"
        shutil.copy(ROOT / "examples" / xml, work)
        (work / "diveemo.bin").write_bytes(b"".join(f[b"str0"] for f in source))
        # max_frames is inclusive. Stop before FileSCE rewinds.
        (work / "run.conf").write_text(
            f"<drm><main_config>{xml}</main_config><utco>0</utco>"
            f"<max_frames>{len(source)-1}</max_frames></drm>")
        subprocess.run([ROOT / "mdigen/mdigen", work / "run.conf"], cwd=work, check=True, timeout=40)
        output = list(frames((work / "dump.mdi").read_bytes()))
    if len(output) != len(source):
        raise ValueError("Unexpected frame count")
    for index, (expected, actual) in enumerate(zip(source, output)):
        for tag in (b"robm", b"fac_", b"sdc_", b"sdci", b"str0"):
            if actual.get(tag) != expected.get(tag):
                raise ValueError(f"Frame {index}: {tag!r} differs from the reference")
    print(f"{len(output)} matching frames, FAC 27, SDC TV (0x5456)")


if __name__ == "__main__":
    main()
