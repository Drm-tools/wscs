"""Generate real Mode E MDI with mdigen and optionally run a Dream loopback."""
import array
import binascii
import math
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
DREAM = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None


def crc16(data):
    return binascii.crc_hqx(data, 0xffff) ^ 0xffff


def packets(data):
    while data:
        size = int.from_bytes(data[2:6], 'big') + 12
        packet, data = data[:size], data[size:]
        assert len(packet) == size and packet[:2] == b'AF'
        assert crc16(packet[:-2]) == int.from_bytes(packet[-2:], 'big')
        tags = {}
        pos = 10
        while pos < size-2:
            name = packet[pos:pos+4].decode()
            bits = int.from_bytes(packet[pos+4:pos+8], 'big')
            assert not bits % 8 and name not in tags
            pos += 8
            tags[name] = packet[pos:pos+bits//8]
            pos += bits//8
        assert pos == size-2
        yield tags


def check(frames, xhe, loudness):
    found_loudness = False
    first = int.from_bytes(frames[0]['dlfc'], 'big')
    text = bytearray()
    for i, tags in enumerate(frames):
        assert tags['*ptr'] == bytes.fromhex('444d444900010000')
        assert tags['robm'] == bytes([4])
        assert int.from_bytes(tags['dlfc'], 'big') == (first+i) % 2**32
        tist = int.from_bytes(tags['tist'], 'big')
        now = ((tist >> 10) % 2**40)*1000 + (tist & 1023)
        if i == 0:
            start = now
            assert not start % 400
        assert now == start + 100*i
        fac = tags['fac_']
        assert len(fac) == 15 and not fac[-1] & 15
        assert fac[0] & 0x9f == 0x10
        assert fac[0] >> 5 in ((0, 3), (1,), (1,), (2,))[i % 4]
        assert (fac[2] >> 5) & 1 == i % 2
        assert fac[1] >> 5 == (0 if xhe else 7)
        word = int.from_bytes(fac, 'big')
        assert ((word >> 56) ^ (word >> 12)) & (2**44-1) == 0
        # The CRC covers the parameters plus four zero bits. In MDI the
        # alignment nibble follows the CRC (TS 102 820, figure 5).
        crc = 255
        for bit in range(119, 7, -1):
            feedback = (crc >> 7) ^ ((word >> bit) & 1 if bit >= 12 else 0)
            crc = ((crc << 1) & 255) ^ (29 if feedback else 0)
        assert (word >> 4) & 255 == crc ^ 255
        assert ('sdc_' in tags) == (i % 4 == 0)
        if 'sdc_' in tags:
            sdc = tags['sdc_']
            assert len(sdc) == (116 if xhe else 58)
            assert crc16(sdc[:-2]) == int.from_bytes(sdc[-2:], 'big')
            # A minute announcement (type 8) can precede the current
            # multiplex description (type 0). Walk the actual entities.
            pos = 1
            descriptions = []
            while pos < len(sdc)-2 and sdc[pos]:
                end = pos + 2 + (sdc[pos] >> 1)
                assert end <= len(sdc)-2
                if not (sdc[pos] & 1) and sdc[pos+1] >> 4 == 0:
                    descriptions.append(sdc[pos+1:end])
                if xhe and sdc[pos+1] >> 4 == 9:
                    # Final xHE-AAC config extension is type 0, length 1,
                    # followed by the quarter-LU code and zero alignment.
                    tail = int.from_bytes(sdc[end-3:end], 'big')
                    extension = 0x10100 + 4*loudness + 231
                    assert any(tail & ((1 << (17+pad))-1) == extension << pad
                               for pad in range(8)), (hex(tail), loudness)
                    found_loudness = True
                pos = end
            assert descriptions == [tags['sdci']]
        assert len(tags['str0']) == (1258 if xhe else 349)
        assert len(tags['str1']) == 272
        text.extend(tags['str0'][-4:])
    assert b'DRM+ from WSCS' in text
    assert found_loudness == xhe


def run(work, profile, setting=None, expected=-20):
    xhe = profile == "xHE-AAC"
    config = (ROOT / 'examples/services-mode-e.xml').read_text()
    if xhe:
        for key, value in [('msc_mode', 0), ('sdc_mode', 0), ('audio_coding', 3),
                           ('sbr', 0), ('sampling_rate', 48000)]:
            config = re.sub(f'<{key}>[0-9]+', f'<{key}>{value}', config)
    elif profile == "AAC-LC":
        config = config.replace('<sbr>1', '<sbr>0').replace('<sampling_rate>24000', '<sampling_rate>48000')
    if setting is not None:
        config = config.replace('</audio_mode>', f'</audio_mode><xhe_loudness>{setting}</xhe_loudness>')
    # Operators copy the annotated export into service. Check the comments
    # and run mdigen again using that copy, including the resolved MSC sizes.
    for source, count in [('services.xml', 8), ('annotated.xml', 64 if DREAM else 8)]:
        (work / source).write_text(config)
        (work / 'mdigen.conf').write_text(
            f'<drm><main_config>{source}</main_config><utco>0</utco>'
            f'<max_frames>{count-1}</max_frames></drm>')
        for name in ('test.xml', 'dump.mdi'):
            (work / name).unlink(missing_ok=True)
        result = subprocess.run([ROOT/'mdigen/mdigen', work/'mdigen.conf'], cwd=work,
                                stderr=subprocess.PIPE, check=True, timeout=20)
        assert b'bad sample rate' not in result.stderr, result.stderr
        frames = list(packets((work/'dump.mdi').read_bytes()))
        assert len(frames) == count
        check(frames, xhe, expected)
        exported = (work / 'test.xml').read_text()
        if xhe:
            assert f'<xhe_loudness>{expected}</xhe_loudness>' in exported
            assert f'target {expected} LUFS'.encode() in result.stderr
        else:
            assert '<xhe_loudness>' not in exported
        if source == 'annotated.xml':
            assert exported == config
        comments = ' '.join(re.findall(r'<!--(.*?)-->', exported, re.S))
        for value in ('4 = mode_e', '0 = 100 kHz', '0 = 600 ms', '3 = 4-QAM',
                      '0 = 4-QAM, code rate 1/2', '1 = 4-QAM, code rate 1/4',
                      'error_protection=eep', 'bytes_better_protected=0',
                      '100 ms', '200 ms', '48000', 'parametric stereo', 'packet_length'):
            assert value in comments, value
        assert 'eep_high' not in comments and '(undefined)' not in exported
        config = exported
    if not DREAM:
        return
    subprocess.run([DREAM, '-n', '-t', '--mode-e', '--mdiin', 'dump.mdi', '--iq-out',
                    'out.iq192'], cwd=work, check=True, timeout=60)
    assert (work/'out.iq192').stat().st_size == count*19200*8
    result = subprocess.run([DREAM, '-n', '--mode-e', '-f', 'out.iq192', '-w', 'decoded.wav'],
                            cwd=work, capture_output=True, check=True, timeout=60)
    log = result.stderr.decode(errors='replace')
    print(log)
    assert 'errors=0' in log and 'MOT slideshow:' in log and 'WSCS DRM+' in log
    with wave.open(str(work/'decoded.wav')) as audio:
        assert audio.getframerate() == 48000 and audio.getsampwidth() == 2
        audio.setpos(48000)
        x = array.array('h', audio.readframes(48000))[::audio.getnchannels()]
    if sys.byteorder != 'little':
        x.byteswap()
    assert len(x) == 48000
    tone = sum(v*complex(math.cos(i*math.tau*440/48000), math.sin(i*math.tau*440/48000))
               for i, v in enumerate(x))
    assert abs(tone)/len(x) > 500


with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    shutil.copytree(ROOT/'examples/slides', work/'slides')
    pcm = array.array('h', (int(6000*math.sin(math.tau*440*i/48000)) for i in range(48000)))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(work/'audio.wav'), 'wb') as audio:
        audio.setparams((1, 2, 48000, 0, 'NONE', ''))
        audio.writeframes(pcm.tobytes())
    for profile in ("HE-AAC", "AAC-LC", "xHE-AAC"):
        run(work, profile)
    run(work, "xHE-AAC", "-23", -23)
    if not DREAM:
        for invalid in ("-32", "-9", "-18.5", "bad"):
            run(work, "xHE-AAC", invalid)
