// Run in a temporary directory via make -C mdigen check-packet-file.
#include "PacketFileSCE.h"
#include <cassert>
#include <cstdio>
#include <fstream>

using Bytes = std::vector<uint8_t>;

static void publish(const Bytes& data)
{
    std::ofstream f("staged", std::ios::binary);
    f.write(reinterpret_cast<const char*>(data.data()), data.size());
    f.close();
    assert(f && std::rename("staged", "news.pkt") == 0);
}

int main()
{
    ServiceComponent config;
    config.misconfiguration = false;
    config.packet_size = 8;
    config.packet_id = 1;
    config.data_unit_indicator = 1;
    config.source_selector = "news.pkt";
    PacketEncoder encoder(1, 8);
    packetqueue packets;
    encoder.makeDataUnit(packets, Bytes(14, 'A'));
    const Bytes first = packets.front(), last = packets.back();
    Bytes a = first, b, c;
    a.insert(a.end(), last.begin(), last.end());
    encoder.makePacket(b, Bytes(5, 'B'));
    encoder.makePacket(c, Bytes(5, 'C'));

    PacketFileSCE reader;
    reader.ReConfigure(config);
    auto next = [&reader]() {
        Bytes out;
        reader.NextFrame(out, 33);
        return out;
    };
    assert(next().empty()); // file has not been published yet
    publish(a);
    assert(next() == first);
    publish(b);
    assert(next() == last); // finish the previous carousel
    assert(next() == b);
    Bytes corrupt = a;
    corrupt.back() ^= 1;
    for (const Bytes& invalid : {Bytes(), Bytes(3), first, last, corrupt}) {
        publish(invalid);
        assert(next() == b);
        assert(next() == b);
    }
    publish(c);
    assert(next() == c);
    assert(std::remove("news.pkt") == 0);
    assert(next() == c);
    publish(a);
    assert(next() == first);
    reader.ReConfigure(config);
    assert(next() == last);

    // Check a replacement spanning several validation batches.
    Bytes large;
    for (int i = 0; i < 13000; ++i)
        large.insert(large.end(), b.begin(), b.end());
    publish(large);
    assert(next() == first);
    assert(next() == last);
    assert(next() == b);

    // An initial snapshot must be ready in the first logical frame,
    // even if validation takes several batches. A corrupt tail invalidates
    // the entire snapshot before any packet is transmitted.
    PacketFileSCE startup;
    startup.ReConfigure(config);
    Bytes out;
    startup.NextFrame(out, 33);
    assert(out == b);
    large.back() ^= 1;
    publish(large);
    PacketFileSCE invalid;
    invalid.ReConfigure(config);
    out.clear();
    for (int i = 0; i < 4; ++i)
        invalid.NextFrame(out, 33);
    assert(out.empty());
}
