// SPDX-License-Identifier: GPL-2.0-or-later
#include "DrtvSource.h"
#include "FDKAudioSCE.h"
#include <aacenc_lib.h>
#include <drtv/live.hpp>
#include <drtv/diveemo.hpp>
#include <drtv/xhe.hpp>
extern "C" {
#include <libavformat/avformat.h>
#include <libavutil/intreadwrite.h>
}
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <condition_variable>
#include <memory>
#include <poll.h>
#include <thread>
#include <type_traits>
#include <unistd.h>

namespace {
bool drtvApplication(const vector<uint8_t>& data)
{
    if (data.size() != 2 && data.size() != 6) return false;
    if (data[0] != 0x52 || data[1] != 0x54) return false;
    if (data.size() == 2) return true;
    // Signed video role followed by a lowercase ISO 639-3 code.
    if (data[2] != 1) return false;
    for (size_t i = 3; i < data.size(); ++i)
        if (data[i] < 'a' || data[i] > 'z') return false;
    return true;
}

// NUT carries both streams over one unseekable descriptor. The external
// FFmpeg capture process owns input formats, clock recovery and conversion.
class Input {
    std::atomic<bool> stop{false};
    AVFormatContext* format = nullptr;
    AVIOContext* io = nullptr;
    AVPacket* packet = nullptr;
    std::thread reader;
    unsigned pictures = 0, channels = 0;
    int sampleRate = 48000;
    std::atomic<bool> failed{false};
    std::mutex startup;
    std::condition_variable primed;
    bool buffered = false;

    void signalReady()
    {
        std::lock_guard<std::mutex> guard(startup);
        buffered = true;
        primed.notify_one();
    }

    static int readBytes(void* opaque, uint8_t* buf, int size)
    {
        auto& self = *static_cast<Input*>(opaque);
        pollfd fd{STDIN_FILENO, POLLIN, 0};
        while (!self.stop) {
            const int rc = poll(&fd, 1, 50);
            if (!rc || (rc < 0 && errno == EINTR)) continue;
            if (rc < 0) return AVERROR(errno);
            const auto n = read(fd.fd, buf, size);
            if (n < 0 && (errno == EINTR || errno == EAGAIN)) continue;
            return n < 0 ? AVERROR(errno) : n ? int(n) : AVERROR_EOF;
        }
        return AVERROR_EXIT;
    }

    template<class Source> void ingest(Source& live)
    {
        std::vector<int16_t> pcm;
        bool firstWait = true;
        while (!stop) {
            av_packet_unref(packet);
            const int rc = av_read_frame(format, packet);
            if (stop) break;
            if (rc == AVERROR_EOF) {
                if constexpr (std::is_same_v<Source,drtv::diveemo::Live>) {
                    live.finish();
                    cerr << "Diveemo: end of input, draining to idle fields" << endl;
                } else cerr << "DRTV: end of input, draining to silence and zero fill" << endl;
                return;
            }
            if (rc < 0 || packet->pts < 0 || packet->size <= 0 ||
                (packet->flags & AV_PKT_FLAG_CORRUPT) || packet->stream_index < 0 ||
                packet->stream_index > 1)
                throw runtime_error("invalid NUT packet or missing timestamp");
            const bool video = packet->stream_index == 0;
            const auto tb = format->streams[packet->stream_index]->time_base;
            const auto unit = video ? AVRational{2,int(pictures)} : AVRational{1,sampleRate};
            const auto index = av_rescale_q(packet->pts, tb, unit);
            if (index < 0 || av_rescale_q(index, unit, tb) != packet->pts)
                throw runtime_error("timestamp outside the configured A/V grid");
            if (!video) {
                if (packet->size % (2 * channels) || packet->size > 2 * sampleRate * int(channels))
                    throw runtime_error("invalid PCM packet size");
                pcm.resize(packet->size / 2);
                for (size_t i = 0; i < pcm.size(); ++i)
                    pcm[i] = int16_t(AV_RL16(packet->data + 2*i));
            }
            while (!stop) {
                if (video ? live.picture(index, packet->data, packet->size) :
                            live.audio(index, pcm.data(), pcm.size()/channels)) break;
                if (firstWait) {
                    signalReady();
                    firstWait = false;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(5));
            }
        }
    }

public:
    ~Input()
    {
        stop = true;
        if (reader.joinable()) reader.join();
        av_packet_free(&packet);
        avformat_close_input(&format);
        if (io) av_freep(&io->buffer);
        avio_context_free(&io);
    }

    drtv::Video open(unsigned count, int qp, int rate = 48000)
    {
        channels = count;
        sampleRate = rate;
        format = avformat_alloc_context();
        packet = av_packet_alloc();
        if (!format || !packet) throw bad_alloc();
        auto* buffer = static_cast<uint8_t*>(av_malloc(32768));
        if (!buffer) throw bad_alloc();
        io = avio_alloc_context(buffer, 32768, 0, this, readBytes, nullptr, nullptr);
        if (!io) { av_free(buffer); throw bad_alloc(); }
        format->pb = io;
        format->flags |= AVFMT_FLAG_CUSTOM_IO;
        auto* nut = av_find_input_format("nut");
        if (!nut || avformat_open_input(&format, nullptr, nut, nullptr) < 0 ||
            format->nb_streams != 2)
            throw runtime_error("expected NUT with video and audio on stdin");
        auto* stream = format->streams[0];
        auto* v = stream->codecpar;
        auto* a = format->streams[1]->codecpar;
        if (v->codec_id != AV_CODEC_ID_RAWVIDEO || v->codec_tag != MKTAG('I','4','2','0') ||
            a->codec_id != AV_CODEC_ID_PCM_S16LE || a->sample_rate != sampleRate ||
            a->ch_layout.nb_channels != int(channels))
            throw runtime_error("expected planar I420 video followed by matching s16le audio at " + to_string(rate) + " Hz");
        const auto fps = stream->avg_frame_rate.num ? stream->avg_frame_rate : stream->r_frame_rate;
        for (unsigned n : drtv::picture_counts)
            if (fps.den > 0 && av_cmp_q(fps, {int(n),2}) == 0) pictures = n;
        if (!pictures) throw runtime_error("expected 8, 10, 12.5, 15, 25 or 30 fps in the NUT header");
        drtv::Video spec{unsigned(v->width),unsigned(v->height),pictures,qp};
        const auto sar = av_guess_sample_aspect_ratio(format, stream, nullptr);
        if (sar.num > 0 && sar.den > 0)
            spec.sar = {unsigned(sar.num), unsigned(sar.den)};
        return spec;
    }

    template<class Source> void start(Source& live)
    {
        reader = std::thread([this,&live] {
            try { ingest(live); }
            catch (const std::exception& e) {
                cerr << "DRTV input: " << e.what() << endl;
                failed = true;
            }
            signalReady();
        });
        // WSCS prepares the next logical frame before its transmission
        // deadline. In DRM30 this can consume 400 ms of the encode budget.
        // Fill Live's half-second input window before starting that clock.
        std::unique_lock<std::mutex> guard(startup);
        primed.wait_for(guard, std::chrono::seconds(1), [this]{ return buffered; });
        if (failed) throw runtime_error("invalid initial A/V packets");
    }
    bool error() const { return failed; }
};

unsigned reserveSeconds(unsigned fallback)
{
    const char* value = std::getenv("DRTV_BUFFER_SECONDS");
    if (!value) return fallback;
    const string text(value);
    if (text.empty() || text.size() > 2 || text.find_first_not_of("0123456789") != string::npos)
        throw runtime_error("DRTV_BUFFER_SECONDS must be an even number from 0 to 60");
    return unsigned(stoi(text));
}

class Diveemo : public StreamMux {
    std::unique_ptr<drtv::diveemo::Live> live;
    Input input;
    unsigned interval, phase = 0;
public:
    explicit Diveemo(const ServiceComponent& component)
    {
        namespace tv = drtv::diveemo;
        if (component.misconfiguration || component.source_selector != "diveemo:stdin" ||
            component.packet_mode != 0 || component.enhancement || component.application_domain != 0 ||
            component.application_data != tv::application_data())
            throw runtime_error("Expected synchronous TV signalling for AVC and AAC-LC");
        tv::Profile profile;
        profile.field_bytes = component.bytes_per_frame;
        profile.mode_e = component.mode_e;
        interval = profile.fields();
        const auto reserve = reserveSeconds(0);
        live.reset(new tv::Live(profile,reserve));
        const auto spec = input.open(1,profile.qp,tv::rate);
        if (spec.width != tv::width || spec.height != tv::height || spec.pictures != tv::pictures ||
            spec.sar.width*11 != spec.sar.height*12)
            throw runtime_error("Diveemo requires 176x144 at 8 fps with SAR 12:11");
        cerr << "Diveemo: AVC 176x144 8 fps, AAC-LC mono 24 kHz, "
             << interval << " fields per interval, startup " << 4+reserve << " s" << endl;
        input.start(*live);
    }
    void NextFrame(vector<uint8_t>& out) override
    {
        if (input.error()) throw runtime_error("Diveemo capture failed");
        out = live->next();
        if (++phase == interval) {
            phase = 0;
            const auto stats = live->stats();
            cerr << "Diveemo encoded=" << stats.encoded << " qp=" << stats.qp
                 << " late=" << stats.late << " omitted=" << stats.omitted
                 << " missing_video=" << stats.missing_pictures
                 << " missing_pcm=" << stats.missing_samples << endl;
        }
    }
};

class Audio : public FDKAudioSCE {
public:
    std::vector<int16_t> samples;
    unsigned delay = 0, samplesPerUnit = 0;
    bool OpenSource(std::string) override
    {
        if (encRate != 48000) return false;
        if (xhe) {
            // Encoder lookahead is already buffered. Only decoded priming shifts PCM.
            if (!xhe->PrimingSamples(delay)) return false;
            samplesPerUnit = xhe->samplesPerUnit;
        } else {
            AACENC_InfoStruct info{};
            if (!hAacEncoder ||
                aacEncInfo(static_cast<HANDLE_AACENCODER>(hAacEncoder), &info) != AACENC_OK)
                return false;
            delay = info.nDelayCore;
        }
        srcRate = encRate;
        srcChannels = encChannels;
        return true;
    }
    bool GetBlock(vector<int16_t>& block) override
    {
        block.swap(samples);
        // USAC frame lengths are independent of the 200/400 ms input blocks.
        return block.size() == size_t(current.mode_e ? 9600 : 19200) * encChannels;
    }
};

// MSC requests streams in order. Advance both components once on stream
// zero, then hand the synchronous video field to stream one.
class Programme : public StreamMux {
    Audio audio;
    drtv::XheTiming timing;
    std::unique_ptr<drtv::Live> live;
    Input input; // joins the capture thread before destroying live
    unsigned frames;
    unsigned bytes;
    unsigned missing = 0;
public:
    drtv::Bytes field;
    Programme(const ServiceComponent& a, const ServiceComponent& v)
    {
        if (a.misconfiguration || v.misconfiguration ||
            (a.audio_coding != ServiceComponent::AUDIO_CODING_AAC &&
             a.audio_coding != ServiceComponent::AUDIO_CODING_XHE_AAC) ||
            a.source_selector != "drtv:stdin" || v.packet_mode != 0 ||
            v.application_domain != 0 || !drtvApplication(v.application_data) ||
            v.enhancement || v.bytes_per_frame <= 16 || a.mode_e != v.mode_e)
            throw runtime_error("expected native DRM audio and a dedicated synchronous DRTV stream (5254, optionally followed by 01 and a three-letter sign language code)");
        string sel = v.source_selector;
        drtv::Format format;
        if (sel.compare(0,5,"hevc:") == 0) {
            format = drtv::Format::hevc;
            sel.erase(0,5);
        } else if (sel.compare(0,4,"vvc:") == 0) {
            format = drtv::Format::vvc;
            sel.erase(0,4);
        } else throw runtime_error("expected hevc: or vvc: for synchronous DRTV");
        if (sel.size() != 5 || sel.compare(0,3,"qp=") || sel.find_first_not_of("0123456789",3) != string::npos)
            throw runtime_error("expected hevc:qp=NN or vvc:qp=NN as DRTV video source selector");
        const int qp = stoi(sel.substr(3));
        if (qp > (format == drtv::Format::hevc ? 51 : 63)) throw runtime_error("invalid DRTV quantizer");
        drtv::Profile p{a.mode_e ? 9000u : 36000u, 0, a.mode_e ? 2u : 0u,
                        format, unsigned(v.bytes_per_frame)};
        p.validate();
        frames = p.frames();
        bytes = a.bytes_per_frame;
        audio.ReConfigure(a);
        if (audio.current.misconfiguration) throw runtime_error("cannot configure DRTV audio");
        const unsigned channels = a.audio_mode == 0 ? 1 : 2;
        const auto spec = input.open(channels,qp);
        const unsigned buffer = reserveSeconds(format == drtv::Format::hevc ? 0 : 10);
        live.reset(new drtv::Live(p, spec, channels, audio.delay, buffer));
        cerr << "DRTV: " << spec.width << "x" << spec.height << " " << spec.pictures/2.
             << " fps, SAR " << spec.sar.width << ":" << spec.sar.height
             << ", programme delay " << 6 + buffer << " s, encoder advance " << audio.delay << " samples, budget " << p.budget() << endl;
        input.start(*live);
    }

    void NextFrame(vector<uint8_t>& out) override
    {
        if (input.error()) throw runtime_error("DRTV capture failed");
        auto f = live->next();
        field.swap(f.video.packets);
        audio.samples.swap(f.pcm);
        out.clear();
        audio.NextFrame(out, bytes);
        if (audio.samplesPerUnit && !out.empty())
            timing.stamp(field,f.video.number,audio.current.mode_e,out.front(),audio.samplesPerUnit);
        missing += f.missing_samples;
        if (f.video.number % frames == 0) {
            const auto s = live->stats();
            cerr << "DRTV frame=" << f.video.number << " idle=" << f.video.missing
                 << " encoded=" << s.encoded << " overflow=" << s.overflow
                 << " late=" << s.late << " replaced=" << s.replaced
                 << " qp=" << s.qp << " pictures=" << s.pictures << " video_bytes=" << s.slots
                 << " seconds=" << s.seconds << " missing_pcm=" << missing << endl;
            missing = 0;
        }
    }
};

class Video : public StreamMux {
    Programme& source;
public:
    explicit Video(Programme& s) : source(s) {}
    void NextFrame(vector<uint8_t>& out) override { out.swap(source.field); }
};
} // namespace

bool configureDrtv(const vector<Stream>& cfg, vector<StreamMux*>& streams)
{
    if (!streams.empty() && (dynamic_cast<Programme*>(streams.front()) || dynamic_cast<Diveemo*>(streams.front())))
        throw string("Restart mdigen to change a live DRTV programme");
    if (cfg.size() == 1 && cfg[0].stream_type == Stream::data_stream &&
        cfg[0].component.size() == 1 && cfg[0].component.front().implementor == "Diveemo") {
        if (!streams.empty()) throw string("Restart mdigen to select Diveemo");
        try {
            streams.reserve(1);
            streams.push_back(new Diveemo(cfg[0].component.front()));
        } catch (const std::exception& e) {
            throw string("Diveemo: ") + e.what();
        }
        return true;
    }
    bool requested = false;
    for (const auto& stream : cfg)
        for (const auto& c : stream.component) {
            if (c.implementor == "Diveemo") throw string("Diveemo requires one synchronous stream");
            if (c.implementor == "DRTV") requested = true;
        }
    if (!requested) return false;
    if (!streams.empty() || cfg.size() != 2 || cfg[0].stream_type != Stream::audio ||
        cfg[1].stream_type != Stream::data_stream || cfg[0].component.size() != 1 ||
        cfg[1].component.size() != 1 || cfg[0].component[0].implementor != "fdk" ||
        cfg[1].component[0].implementor != "DRTV")
        throw string("DRTV requires a dedicated audio/video pair at startup");
    try {
        streams.reserve(2);
        auto programme = std::make_unique<Programme>(cfg[0].component[0],cfg[1].component[0]);
        auto video = std::make_unique<Video>(*programme);
        streams.push_back(programme.release());
        streams.push_back(video.release());
    } catch (const std::exception& e) {
        throw string("DRTV: ") + e.what();
    }
    return true;
}
