"""Check the Ginga example on the wire, including a receiver joining late."""
import binascii
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def number(data):
    return int.from_bytes(data, 'big')


def check_crc(data):
    assert binascii.crc_hqx(data[:-2], 0xffff) ^ 0xffff == number(data[-2:])


def frames(data):
    while data:
        size = number(data[2:6]) + 12
        af, data = data[:size], data[size:]
        assert af[:2] == b'AF' and len(af) == size
        check_crc(af)
        pos = 10
        tags = {}
        while pos < size - 2:
            name = af[pos:pos+4]
            length = number(af[pos+4:pos+8])
            assert length % 8 == 0
            pos += 8
            tags[name] = af[pos:pos+length//8]
            pos += length // 8
        yield tags


def check(work):
    stream = list(frames((work / 'dump.mdi').read_bytes()))
    # SDC type 5, packet mode with data units, DRM domain, 128 bytes, ID 1.
    assert bytes.fromhex('08 50 c0 80 00 01') in stream[0][b'sdc_']
    # Drop the first frame including its directory. The small example has
    # one packet per group, two files, and a single directory segment.
    bodies = {}
    directory = None
    for tags in stream[1:]:
        data = tags[b'str0']
        assert len(data) == 1048
        for pos in range(0, len(data), 131):
            packet = data[pos:pos+131]
            check_crc(packet)
            assert packet[0] & 0xf0 == 0xc0
            group = packet[2:2+packet[1]] if packet[0] & 8 else packet[1:-2]
            check_crc(group)
            payload = group[9:-2]
            assert number(group[7:9]) == len(payload)
            if group[0] == 0x76:
                assert b'\xe2\x09\x01main.ncl' in payload
                assert b'scripts/radio.lua' in payload
                directory = payload
                bodies.clear()
            elif directory and group[0] == 0x74:
                tid = number(group[5:7])
                body = bodies.setdefault(tid, bytearray())
                body.extend(payload)
                if group[2] & 128 and len(bodies) == 2:
                    files = [work / 'ginga' / path for path in ('main.ncl', 'scripts/radio.lua')]
                    assert sorted(bodies.values()) == sorted(path.read_bytes() for path in files)
                    return
    raise AssertionError('no complete carousel after late tune-in')


with tempfile.TemporaryDirectory() as temp:
    work = Path(temp)
    shutil.copytree(ROOT / 'examples/ginga', work / 'ginga')
    shutil.copy(ROOT / 'examples/services-ginga.xml', work)
    (work / 'mdigen.conf').write_text(
        '<drm><main_config>services-ginga.xml</main_config><utco>0</utco>'
        '<max_frames>6</max_frames></drm>')
    subprocess.run([ROOT / 'mdigen/mdigen', work / 'mdigen.conf'], cwd=work, check=True, timeout=15)
    check(work)
