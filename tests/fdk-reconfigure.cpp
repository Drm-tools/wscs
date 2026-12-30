// Run in a temporary directory via make check-fdk-reconfigure.
#include "FDKAudioSCE.h"
#include <cassert>

static void checkFrame(FDKAudioSCE& encoder, size_t bytes, bool silent = false)
{
    std::vector<uint8_t> frame;
    encoder.NextFrame(frame, 4096);
    assert(frame.size() == bytes);
    if (silent)
        assert(frame == std::vector<uint8_t>(bytes, 0));
}

int main()
{
    SF_INFO info = {};
    info.format = SF_FORMAT_WAV | SF_FORMAT_PCM_16;
    info.samplerate = 48000;
    info.channels = 1;
    SNDFILE* file = sf_open("audio.wav", SFM_WRITE, &info);
    assert(file);
    short samples[48000] = {};
    assert(sf_write_short(file, samples, 48000) == 48000);
    assert(sf_close(file) == 0);

    ServiceComponent config;
    config.misconfiguration = false;
    config.source_selector = "file:audio.wav";
    config.mode_e = true;
    config.bytes_per_frame = 290;
    config.bytes_better_protected = 0;
    config.audio_coding = ServiceComponent::AUDIO_CODING_AAC;
    config.audio_mode = 0;
    config.audio_sampling_rate = 24000;
    config.SBR = 1;

    FDKAudioSCE encoder;
    const ServiceComponent& current = encoder.current;
    encoder.ReConfigure(config);
    assert(!current.misconfiguration && current.mode_e && current.bytes_per_frame == 580);
    assert(config.bytes_per_frame == 290);
    checkFrame(encoder, 290); // Leave a second half queued across the codec change.

    ServiceComponent xhe(config);
    xhe.audio_coding = ServiceComponent::AUDIO_CODING_XHE_AAC;
    xhe.audio_sampling_rate = 48000;
    xhe.SBR = 0;
    xhe.bytes_per_frame = 140;
    assert(xhe.xhe_loudness == -20);
    encoder.ReConfigure(xhe);
    assert(!current.misconfiguration && current.bytes_per_frame == 280);
    assert(!current.audio_config.empty() && xhe.audio_config.empty());
    checkFrame(encoder, 140);
    checkFrame(encoder, 140);

    const auto defaultConfig = current.audio_config;
    for (int level : {-31, -23, -10, -20}) {
        xhe.xhe_loudness = level;
        encoder.ReConfigure(xhe);
        assert(!current.misconfiguration && current.xhe_loudness == level);
        std::vector<uint8_t> signalled;
        assert(XheEncoder::StaticConfig(1, 280, signalled, true, level));
        assert(signalled == current.audio_config);
        assert((signalled == defaultConfig) == (level == -20));
        checkFrame(encoder, 140);
    }
    xhe.mode_e = false;
    xhe.bytes_per_frame = 1044;
    xhe.xhe_loudness = -18;
    encoder.ReConfigure(xhe);
    assert(!current.misconfiguration && current.xhe_loudness == -18);
    std::vector<uint8_t> narrowConfig;
    assert(XheEncoder::StaticConfig(1, 1044, narrowConfig, false, -18));
    assert(current.audio_config == narrowConfig);
    checkFrame(encoder, 1044);
    xhe.AudioclearConfig();
    assert(xhe.xhe_loudness == -20);

    ServiceComponent invalid(config);
    invalid.source_selector = "file:missing.wav";
    encoder.ReConfigure(invalid);
    assert(current.misconfiguration && current.source_selector == invalid.source_selector);
    assert(current.audio_config.empty() && !invalid.misconfiguration);
    checkFrame(encoder, 290, true);

    ServiceComponent narrow(config);
    narrow.mode_e = false;
    narrow.bytes_per_frame = 657;
    encoder.ReConfigure(narrow);
    assert(!current.misconfiguration && !current.mode_e && current.bytes_per_frame == 657);
    checkFrame(encoder, 657);

    encoder.ReConfigure(config);
    assert(!current.misconfiguration && current.bytes_per_frame == 580);
    checkFrame(encoder, 290);
    checkFrame(encoder, 290);
}
