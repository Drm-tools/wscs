"""Live Mode E test. An FFmpeg clocked A/V source feeds WSCS, Dream TX and RX."""
import array
import binascii
import os
from pathlib import Path
import re
import signal
import socket
import time
import subprocess as sp
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
dream = Path(sys.argv[1]).resolve()
libras = sys.argv[2:] == ['--libras']
sd = sys.argv[2:] == ['--sd']
xhe = sys.argv[2:] == ['--xhe']
audio_bytes = 140 if xhe else 290
video_bytes = 1530 - audio_bytes
reserve = 10 if sd else 0
# Allow two more superframes for the USAC lookahead and final border.
frames = (124 if xhe else 120) + 10*reserve
env = dict(os.environ, QT_QPA_PLATFORM='offscreen', JACK_NO_START_SERVER='1',
           DRTV_SIZE='720x480' if sd else '256x144', DRTV_FPS='30' if sd else '15',
           DRTV_DAR='16:9' if sd else '', DRTV_BUFFER_SECONDS=str(reserve), DRTV_CHANNELS='1')
if xhe:
    del env['DRTV_BUFFER_SECONDS']  # Check the HEVC default.


def start(args, **kw):
    p = sp.Popen(args, cwd=work, env=env, **kw)
    processes.append(p)
    return p


def check_usac(stream):
    # Reassemble 200 ms superframes and read the reverse border directory.
    payload = bytearray()
    starts = []
    counts = set()
    crossed = False
    for pos in range(0, len(stream), 2*audio_bytes):
        sf = stream[pos:pos+2*audio_bytes]
        crc = 0xff ^ sf[0]
        for _ in range(8):
            crc = ((crc << 1) ^ (0x1d if crc & 0x80 else 0)) & 0xff
        assert sf[1] == (crc ^ 0xff)
        count = sf[0] >> 4
        counts.add(count)
        size = len(sf)-2-2*count
        for n in range(count):
            entry = int.from_bytes(sf[-2*n-2:len(sf)-2*n], 'big')
            assert entry & 15 == count
            offset = entry >> 4
            if offset >= 0xffe:
                offset -= 4096
            assert offset < size
            crossed |= n == 0 and offset != 0 and bool(starts)
            start = len(payload)+offset
            assert start >= 0 and (not starts or start > starts[-1])
            starts.append(start)
        payload.extend(sf[2:2+size])
    assert crossed and len(counts) > 1
    # The last AU needs a border from the next superframe.
    for a, b in zip(starts, starts[1:]):
        assert b-a > 2
        assert binascii.crc_hqx(payload[a:b-2], 0xffff) ^ 0xffff == int.from_bytes(payload[b-2:b], 'big')
    print(f'{len(starts)-1} complete USAC access units, header and audio CRCs verified')


def check_mdi(data):
    audio = bytearray()
    interval = bytearray()
    borders = 0
    timing = 180000
    complete = 0
    seen_video = False
    for i in range(frames):
        size = int.from_bytes(data[2:6], 'big') + 12
        af, data = data[:size], data[size:]
        assert af[:2] == b'AF' and len(af) == size
        assert binascii.crc_hqx(af[:-2], 0xffff) ^ 0xffff == int.from_bytes(af[-2:], 'big')
        pos = 10
        tags = {}
        while pos < size-2:
            bits = int.from_bytes(af[pos+4:pos+8], 'big')
            tags[af[pos:pos+4]] = af[pos+8:pos+8+bits//8]
            pos += 8 + bits//8
        if b'sdc_' in tags:
            sdc = tags[b'sdc_']
            assert binascii.crc_hqx(sdc[:-2], 0xffff) ^ 0xffff == int.from_bytes(sdc[-2:], 'big')
            descriptor = '0e 51 00 52 54 01 62 7a 73' if libras else '06 51 00 52 54'
            seen_video |= bytes.fromhex(descriptor) in sdc
        assert len(tags[b'str0']) == audio_bytes
        audio.extend(tags[b'str0'])
        if xhe and i % 2 == 0:
            borders += tags[b'str0'][0] >> 4
            if i % 20 == 0:
                # The last AU is still open. This test profile uses 4096 samples per AU.
                timing = (i+2)*4800 - max(0,borders-1)*4096
        video = tags[b'str1']
        assert len(video) == video_bytes
        if not any(video):
            assert not interval
            assert i < 40 + 10*reserve or i % 20
            continue
        assert i >= 40 + 10*reserve and i % 20 < 18
        assert video[0] == (0x6b if xhe else 0x23)
        assert video[1] == (1+i//20) % 256
        assert int.from_bytes(video[4:8], 'big') == timing
        size = int.from_bytes(video[8:10], 'big')
        offset = int.from_bytes(video[10:12], 'big')
        assert offset == len(interval) == (i%20)*(video_bytes-16) < size
        n = min(size-offset, video_bytes-16)
        interval.extend(video[16:16+n])
        assert not any(video[16+n:])
        if len(interval) == size:
            assert binascii.crc32(interval) == int.from_bytes(video[12:16], 'big')
            count = int.from_bytes(video[2:4], 'big')
            assert count in (16,20,25,30,50,60)
            assert sum(int.from_bytes(interval[j:j+2], 'big') for j in range(0,2*count,2)) == size-2*count
            complete += 1
            interval.clear()
    assert complete >= (frames-40-10*reserve)//20
    assert seen_video, "missing synchronous RT descriptor"
    assert not data
    if xhe:
        check_usac(audio)


with tempfile.TemporaryDirectory() as name:
    work = Path(name)
    env["PWD"] = str(work)
    fifo = work/'live.iq192'
    os.mkfifo(fifo)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1', 0))
        port = str(sock.getsockname()[1])
    xml = (root/'examples/services-drtv.xml').read_text().replace('29827', port)
    if libras:
        xml = xml.replace('>5254<', '>525401627A73<')
    if xhe:
        xml = xml.replace('<audio_coding>0</audio_coding><sbr>1</sbr><sampling_rate>24000',
                          '<audio_coding>3</audio_coding><sbr>0</sbr><sampling_rate>48000')
        xml = xml.replace('>290<', '>140<').replace('>1240<', '>1390<').replace('>vvc:qp=38<', '>hevc:qp=36<')
    xml = xml.replace('</mdi_destinations>',
                      '<mdi_destination>dcp.file://dump.mdi</mdi_destination></mdi_destinations>')
    (work/'examples').mkdir()
    (work/'examples/services-drtv.xml').write_text(xml)
    conf = (root/'examples/drtv.conf').read_text().replace('</drm>', f'<max_frames>{frames-1}</max_frames></drm>')
    (work/'drtv.conf').write_text(conf)
    sp.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=256x144:r=15',
            '-f', 'lavfi', '-i', 'sine=frequency=997:sample_rate=48000', '-t', '4',
            '-c:v', 'ffv1', '-c:a', 'pcm_s16le', 'av.mkv'], cwd=work, check=True, timeout=10)
    processes = []
    try:
        rx = start([dream, '-n', '--mode-e', '-f', fifo, '-O', '-'], stdout=sp.PIPE, stderr=sp.PIPE)
        tx = start([dream, '-n', '-t', '--mode-e', '--mdiin', port, '--iq-out', fifo],
                   stdout=sp.DEVNULL, stderr=sp.PIPE)
        source = start([root/'examples/drtv-capture', 'file', 'av.mkv'], stdout=sp.PIPE, stderr=sp.DEVNULL)
        mux = start([root/'mdigen/mdigen-drtv', work/'drtv.conf'], stdin=source.stdout,
                    stdout=sp.DEVNULL, stderr=sp.PIPE)
        source.stdout.close()
        try:
            if sd:
                # Stall the capture process after the source clock has started.
                time.sleep(2)
                source.send_signal(signal.SIGSTOP)
                try:
                    time.sleep(3)
                finally:
                    source.send_signal(signal.SIGCONT)
            pcm, status = rx.communicate(timeout=23+reserve)
        except sp.TimeoutExpired:
            for p in (mux, tx):
                if p.poll() is not None:
                    print(p.stderr.read().decode(), file=sys.stderr)
            raise
        log = mux.communicate(timeout=3)[1].decode()
        if xhe:
            assert b'DecOpen xHE-AAC' in status, status
            assert 'programme delay 6 s' in log, log
            assert 'xHE-AAC encoder: 1 channel(s), 10000 bit/s' in log, log
        if sd:
            assert '720x480 30 fps, SAR 32:27, programme delay 16 s' in log, log
            assert 'pictures=60' in log, log
        assert mux.returncode == 0 and not re.search(r'(?:overflow|late|replaced|missing_pcm)=[1-9]', log), log
        # The finite test producer stops sending UDP after the final frame.
        txlog = tx.communicate(timeout=4)[1]
        assert tx.returncode == 0 or b'Mode E MDI input timed out' in txlog, txlog
        assert rx.returncode == 0 and b'errors=0 rate=48000' in status, status
        assert re.search(rb'DRTV synchronous video AUs=[1-9]', status), status
        if libras:
            assert b'sign-language=bzs' in status, status
        samples = array.array('h', pcm)[::2]
        if sys.byteorder != 'little':
            samples.byteswap()
        first = next(i for i, x in enumerate(samples) if abs(x) > 400)
        assert 5.95 + reserve < first/48000 < 6.2 + reserve and len(samples) >= (11+reserve)*48000, (first, len(samples))
        check_mdi((work/'dump.mdi').read_bytes())
        print(f'{frames} live frames, {(frames-40-10*reserve)//20} complete video intervals, '
              f'decoded audio onset {first/48000:.3f} s')
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.kill()
            p.wait()
