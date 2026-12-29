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
sd = sys.argv[2:] == ['--sd']
reserve = 10 if sd else 0
frames = 120 + 10*reserve
env = dict(os.environ, QT_QPA_PLATFORM='offscreen', JACK_NO_START_SERVER='1',
           DRTV_SIZE='720x480' if sd else '256x144', DRTV_FPS='30' if sd else '15',
           DRTV_DAR='16:9' if sd else '', DRTV_BUFFER_SECONDS=str(reserve), DRTV_CHANNELS='1')


def start(args, **kw):
    p = sp.Popen(args, cwd=work, env=env, **kw)
    processes.append(p)
    return p


def check_mdi(data):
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
        assert len(tags[b'str0']) == 290
        video = tags[b'str1']
        assert len(video) == 1240
        for slot in range(10):
            pkt = video[124*slot:124*(slot+1)]
            assert pkt[0] & 7 == (10*i+slot) % 8
            assert binascii.crc_hqx(pkt[:-2], 0xffff) ^ 0xffff == int.from_bytes(pkt[-2:], 'big')
            if i < 40 + 10*reserve:
                assert pkt[1:3] == b'\x01\x00'
            elif not i % 20 and slot == 0:
                header = pkt[2:] if pkt[0] & 8 else pkt[1:]
                assert header[0] == 0x13 and int.from_bytes(header[4:8], 'big') == 180000
    assert not data


with tempfile.TemporaryDirectory() as name:
    work = Path(name)
    env["PWD"] = str(work)
    fifo = work/'live.iq192'
    os.mkfifo(fifo)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1', 0))
        port = str(sock.getsockname()[1])
    xml = (root/'examples/services-drtv.xml').read_text().replace('29827', port)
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
        if sd:
            assert '720x480 30 fps, SAR 32:27, programme delay 16 s' in log, log
            assert 'pictures=60' in log, log
        assert mux.returncode == 0 and not re.search(r'(?:overflow|late|replaced|missing_pcm)=[1-9]', log), log
        # The finite test producer stops sending UDP after the final frame.
        txlog = tx.communicate(timeout=4)[1]
        assert tx.returncode == 0 or b'Mode E MDI input timed out' in txlog, txlog
        assert rx.returncode == 0 and b'errors=0 rate=48000' in status, status
        samples = array.array('h', pcm)[::2]
        if sys.byteorder != 'little':
            samples.byteswap()
        first = next(i for i, x in enumerate(samples) if abs(x) > 400)
        assert 5.95 + reserve < first/48000 < 6.2 + reserve and len(samples) >= (11+reserve)*48000, (first, len(samples))
        check_mdi((work/'dump.mdi').read_bytes())
        print(f'{frames} live frames, 4 video intervals, decoded audio onset {first/48000:.3f} s')
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.kill()
            p.wait()
