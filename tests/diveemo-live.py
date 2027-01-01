"""Generate live TV multiplexes and verify them with the independent Python reader."""
import argparse
import array
import math
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile


root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('drtv', type=Path, help='libdrtv source directory with tools/diveemo.py')
parser.add_argument('--dream', type=Path, help='Run the Mode A result through Dream TX and RX')
args = parser.parse_args()
sys.path.insert(0, str(args.drtv.resolve() / 'tools'))
import diveemo as tv


def check_signalling(work):
    xml = (root / 'examples/services-diveemo-live.xml').read_text()
    config = work / 'run.conf'
    config.write_text('<drm><main_config>mux.xml</main_config><utco>0</utco><max_frames>2</max_frames></drm>')
    for old, new, diagnostic in [('>27<', '>26<', 'FAC value 27'),
                                 ('54560000', '52540000', 'synchronous TV signalling')]:
        (work / 'mux.xml').write_text(xml.replace(old, new))
        result = sp.run([root / 'mdigen/mdigen-drtv', config], cwd=work, stdin=sp.DEVNULL,
                        env=dict(os.environ, PWD=str(work)), capture_output=True, timeout=5)
        assert result.returncode == 1 and diagnostic in result.stderr.decode(), result


def run(work, mode_e):
    xml = (root / 'examples/services-diveemo-live.xml').read_text()
    if mode_e:
        # Use the same single data service with Mode E, 4-QAM, EEP 1.
        example = (root / 'examples/services-mode-e.xml').read_text()
        channel = example.split('<channel>')[1].split('</channel>')[0]
        xml = re.sub(r'<channel>.*?</channel>', '<channel>'+channel+'</channel>', xml, flags=re.S)
        xml = xml.replace('>2749<', '>621<')
    (work / 'mux.xml').write_text(xml)
    count, size = (120, 621) if mode_e else (30, 2749)
    if args.dream and not mode_e:
        count = 40  # Leave idle fields at both ends for waveform acquisition.
    config = work / 'run.conf'
    config.write_text(f'<drm><main_config>mux.xml</main_config><utco>0</utco>'
                      f'<max_frames>{count-1}</max_frames></drm>')
    env = dict(os.environ, DRTV_PROFILE='diveemo', DRTV_BUFFER_SECONDS='2' if count == 40 else '0', PWD=str(work))
    with sp.Popen([root / 'examples/drtv-capture', 'once', 'av.mkv'], cwd=work, env=env,
                  stdout=sp.PIPE) as source:
        mux = sp.run([root / 'mdigen/mdigen-drtv', config], cwd=work, env=env, stdin=source.stdout,
                     stdout=sp.DEVNULL, stderr=sp.PIPE, timeout=24)
        source.stdout.close()
        assert source.wait(timeout=4) == 0
    log = mux.stderr.decode()
    assert not mux.returncode and 'encoded=2 ' in log, log
    assert not re.search(r'(?:late|omitted|missing_video|missing_pcm)=[1-9]', log), log
    raw = (work / 'dump.mdi').read_bytes()
    packets = list(tv.af_packets(raw))
    assert len(packets) == count
    for i, tags in enumerate(packets):
        fac = tags[b'fac_']
        assert len(fac) == (15 if mode_e else 9)
        assert (int.from_bytes(fac[:8], 'big') >> 7) & 63 == (32 | 27)
        if i % (4 if mode_e else 3) == 0:
            assert tv.lab_field_size(tags[b'sdc_']) == size
        assert len(tags[b'str0']) == size
    units, errors = tv.recover(raw)
    assert not errors and tv.recover(raw, guarded=True) == (units, []), errors
    video = [u for u in units if u.stream == tv.VIDEO]
    audio = [u for u in units if u.stream == tv.AUDIO]
    assert [u.ms for u in video] == list(range(0, 4000, 125))
    assert [u.ms for u in video if u.intra] == [0, 2000]
    assert [u.ms for u in audio] == [(i*1024+12)//24 for i in range(94)]
    assert [u.ms for u in units] == sorted(u.ms for u in units)
    avc = b''.join(u.data for u in video)
    aac = b''.join(tv.adts_header(len(u.data))+u.data for u in audio)
    assert list(tv.avc(avc)) == video and list(tv.aac(aac)) == audio

    def decode(payload, fmt, output):
        return sp.check_output(['ffmpeg', '-v', 'error', '-xerror', '-f', fmt, '-i', 'pipe:0',
                                '-f', output, 'pipe:1'], input=payload, timeout=10)
    frames = decode(avc, 'h264', 'rawvideo')
    assert len(frames) == 32*176*144*3//2
    pcm = array.array('h', decode(aac, 'aac', 's16le'))
    if sys.byteorder != 'little':
        pcm.byteswap()
    assert len(pcm) == 94*1024
    # Check the tone in each second, including both sides of the GOP boundary.
    for i in range(4):
        block = pcm[24000*i:24000*(i+1)]
        amp = [sum(x*fn(2*math.pi*997*n/24000) for n, x in enumerate(block))
               for fn in (math.sin, math.cos)]
        assert 2*math.hypot(*amp)/len(block) > 400
    print(f'{count} frames, {size} bytes/frame, 32 AVC pictures and 94 AAC units decoded', flush=True)
    if args.dream and not mode_e:
        sp.run(['sh', args.drtv.resolve() / 'examples/diveemo.sh', work / 'dump.mdi'],
               env=dict(os.environ, DREAM=str(args.dream.resolve())), check=True, timeout=65)


with tempfile.TemporaryDirectory() as name:
    work = Path(name)
    check_signalling(work)
    sp.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=352x288:rate=25',
            '-f', 'lavfi', '-i', 'sine=frequency=997:sample_rate=48000', '-t', '4',
            '-c:v', 'ffv1', '-c:a', 'pcm_s16le', 'av.mkv'], cwd=work, check=True, timeout=15)
    for mode_e in (False, True):
        run(work, mode_e)
