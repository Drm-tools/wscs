"""Check the Ginga example on the wire, including a receiver joining late."""
import binascii
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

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


def groups(stream, tag, frame_size, packet_size):
    # The directory may span packets in the audio examples. Discard a
    # partial group if we joined partway through it.
    group = None
    for tags in stream:
        data = tags[tag]
        assert len(data) == frame_size
        for pos in range(0, frame_size, packet_size):
            packet = data[pos:pos+packet_size]
            check_crc(packet)
            assert packet[0] & 0x30 == 0  # Packet ID 0
            if packet[0] & 0x80:
                group = bytearray()
            if group is None:
                continue
            if packet[0] & 8:
                assert packet[1] <= packet_size - 4
                group.extend(packet[2:2+packet[1]])
            else:
                group.extend(packet[1:-2])
            if packet[0] & 0x40:
                if group:
                    check_crc(group)
                    yield group
                group = None


def check(work, app, audio_size, entry):
    stream = list(frames((work / 'dump.mdi').read_bytes()))
    # SDC type 5, packet mode with data units, DRM domain, tentative GI.
    if audio_size:
        assert all(len(frame[b'str0']) == audio_size for frame in stream)
        assert bytes.fromhex('08 51 c0 41 47 49') in stream[0][b'sdc_']
        packets = (b'str1', 272, 68)
    else:
        # FAC data service with application signalled only in SDC.
        assert (number(stream[0][b'fac_'][:8]) >> 7) & 0x3f == 0x20
        assert bytes.fromhex('08 50 c0 80 47 49') in stream[0][b'sdc_']
        packets = (b'str0', 1048, 131)
    files = [p for p in app.rglob('*') if p.is_file()]
    bodies = {}
    directory = None
    # Discard the first frame to require another directory transmission.
    for group in groups(stream[1:], *packets):
        payload = group[9:-2]
        assert number(group[7:9]) == len(payload)
        if group[0] == 0x76:
            assert bytes([0xe2, len(entry)+1, 1]) + entry.encode() in payload
            for path in files:
                assert path.relative_to(app).as_posix().encode() in payload
            directory = payload
            bodies.clear()
        elif directory and group[0] == 0x74:
            tid = number(group[5:7])
            bodies.setdefault(tid, bytearray()).extend(payload)
            if group[2] & 128 and len(bodies) == len(files):
                assert sorted(bodies.values()) == sorted(path.read_bytes() for path in files)
                return
    raise AssertionError('no complete carousel after late tune-in')


def run(config, folder, audio_size=0, last_frame=6, entry='main.ncl'):
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        shutil.copytree(ROOT / 'examples' / folder, work / folder)
        shutil.copy(ROOT / 'examples' / config, work)
        if audio_size:
            with wave.open(str(work / 'audio.wav'), 'wb') as audio:
                audio.setparams((1, 2, 48000, 0, 'NONE', 'NONE'))
                audio.writeframes(bytes(48000 * 2))
        (work / 'mdigen.conf').write_text(
            f'<drm><main_config>{config}</main_config><utco>0</utco>'
            f'<max_frames>{last_frame}</max_frames></drm>')
        subprocess.run([ROOT / 'mdigen/mdigen', work / 'mdigen.conf'],
                       cwd=work, check=True, timeout=20)
        check(work, work / folder, audio_size, entry)


run('services-ginga.xml', 'ginga')
run('services-ginga-notice.xml', 'ginga-notice', 776, 11)
run('services-ginga-html.xml', 'ginga-html', 776, 23, 'index.html')
if (ROOT / 'examples/services-mode-e.xml').exists():
    run('services-ginga-mode-e.xml', 'ginga-guide', 349, 31)
