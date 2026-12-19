#!/bin/sh
# Run mdigen, built with "make SANITIZE=address", on the examples and fail on a memory
# error or a leak. mdigen runs in real time (2.5 frames a second) and stops after
# max_frames, then LeakSanitizer reports what nothing points to any more.
#
#   tests/leaks.sh [frames]        (default 150, one minute; the examples run in parallel)
#
# While they run, the slideshow example gets a changed, a new and a deleted slide, and all of
# them read their configuration again (SIGHUP) twice.
# The logs stay in tests/leaks-out/.

FRAMES=${1:-150}
TOP=$(cd "$(dirname "$0")/.." && pwd)
OUT=$TOP/tests/leaks-out
MDIGEN=$TOP/mdigen/mdigen
EXAMPLES="services-fdk-example services-xhe-example services-two-audio-example services-slideshow-example"

if ! nm "$MDIGEN" 2>/dev/null | grep -q __asan_init; then
    echo "$MDIGEN is missing or was not built with: make clean && make SANITIZE=address"
    exit 1
fi
rm -rf "$OUT"
mkdir -p "$OUT"

# 4 s of a 440 Hz tone with a slow tremolo
python3 - "$OUT/audio.wav" <<'PY'
import math, struct, sys, wave
w = wave.open(sys.argv[1], "w")
w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 48000)
    * (0.6 + 0.4 * math.sin(i / 9000)))) for i in range(48000 * 4)))
w.close()
PY

for e in $EXAMPLES; do
    d=$OUT/$e
    mkdir -p "$d"
    cp -r "$TOP/examples/slides" "$d/"
    sed -E -e "s|file:/path/to/[^<]*|file:$OUT/audio.wav|" \
        -e 's|^( *)<mdi_destination>.*|\1<mdi_destination>dcp.file://dump.mdi</mdi_destination>|' \
        "$TOP/examples/$e.xml" > "$d/services.xml"
    cat > "$d/mdigen.conf" <<CONF
<?xml version="1.0" encoding="UTF-8"?>
<drm>
  <main_config>services.xml</main_config>
  <utco>-2</utco>
  <initial_reconfiguration_index>0</initial_reconfiguration_index>
  <max_frames>$FRAMES</max_frames>
</drm>
CONF
    (
        cd "$d" || exit 1
        ASAN_OPTIONS=detect_leaks=1:exitcode=23 "$MDIGEN" mdigen.conf > log 2>&1 &
        pid=$!
        echo $pid > pid
        wait $pid
        echo $? > status
    ) &
done

# change the slides of the slideshow example: a file replaced, added and deleted
s=$OUT/services-slideshow-example/slides
for i in 1 2 3 4; do
    sleep 6
    cp "$TOP/examples/slides/slide$((i % 3 + 1)).jpg" "$s/.new" && mv "$s/.new" "$s/slide1.jpg"
    cp "$TOP/examples/slides/slide$((i % 3 + 1)).jpg" "$s/.new" && mv "$s/.new" "$s/added$i.jpg"
    rm -f "$s/added$((i - 1)).jpg"
    if [ $((i % 2)) = 0 ]; then
        for e in $EXAMPLES; do kill -HUP "$(cat "$OUT/$e/pid")" 2>/dev/null; done
    fi
done

# one that does not stop by itself is killed, which fails the test
limit=$(($(date +%s) + FRAMES / 2 + 60))
for e in $EXAMPLES; do
    while [ ! -s "$OUT/$e/status" ]; do
        [ "$(date +%s)" -lt $limit ] || kill -9 "$(cat "$OUT/$e/pid")" 2>/dev/null
        sleep 1
    done
done
wait

failed=0
for e in $EXAMPLES; do
    d=$OUT/$e
    st=$(cat "$d/status")
    if [ "$st" = 0 ] && [ -s "$d/dump.mdi" ] && grep -aq SIGHUP "$d/log"; then
        echo "ok      $e"
    else
        failed=1
        echo "FAILED  $e (exit status $st, $(wc -c < "$d/dump.mdi" 2>/dev/null || echo 0) bytes of MDI)"
        grep -a -A 60 -E "ERROR: (Address|Leak)Sanitizer" "$d/log" | head -80
        grep -a "SUMMARY" "$d/log"
    fi
done
exit $failed
