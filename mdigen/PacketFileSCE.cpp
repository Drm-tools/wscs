/******************************************************************************\
 * British Broadcasting Corporation
 * Copyright (c) 2006
 *
 * Author(s):  Julian Cable, Ollie Haffenden, Andrew Murphy
 *
 ******************************************************************************
 *
 * This program is free software; you can redistribute it and/or modify it under
 * the terms of the GNU General Public License as published by the Free Software
 * Foundation; either version 2 of the License, or (at your option) any later
 * version.
 *
 * This program is distributed in the hope that it will be useful, but WITHOUT
 * ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
 * FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
 * details.
 *
 * You should have received a copy of the GNU General Public License along with
 * this program; if not, write to the Free Software Foundation, Inc.,
 * 59 Temple Place, Suite 330, Boston, MA 02111-1307 USA
 *
\******************************************************************************/

#include "PacketFileSCE.h"
#include <Crc16.h>
#include <iostream>
#ifdef __linux__
#include <sys/inotify.h>
#include <unistd.h>
#endif

using namespace std;

PacketFileSCE::~PacketFileSCE()
{
    stopWatching();
}

void PacketFileSCE::stopWatching()
{
#ifdef __linux__
    if (notify >= 0)
        close(notify);
#endif
    notify = -1;
}

void PacketFileSCE::ReConfigure(const ServiceComponent& config)
{
    const bool same = current.source_selector == config.source_selector &&
        current.packet_size == config.packet_size && current.packet_id == config.packet_id &&
        current.data_unit_indicator == config.data_unit_indicator && !current.misconfiguration;
    PacketSCE::ReConfigure(config);
    if (same && !config.misconfiguration)
        return;

    stopWatching();
    input = ifstream();
    active.clear();
    pending.clear();
    position = 0;
    if (config.misconfiguration || config.packet_size <= 0 || config.packet_size > 255)
        return;

#ifdef __linux__
    // RSS2JML renames a complete file into place. A watch on the old inode
    // would miss subsequent publications.
    const string& path = config.source_selector;
    const auto slash = path.rfind('/');
    filename = slash == string::npos ? path : path.substr(slash + 1);
    const string dir = slash == string::npos ? "." : path.substr(0, slash + 1);
    notify = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    if (notify >= 0 && inotify_add_watch(notify, dir.c_str(),
            IN_MOVED_TO | IN_CLOSE_WRITE | IN_MOVE_SELF | IN_DELETE_SELF) < 0)
        stopWatching();
#endif
    startRead();
    // Complete initial validation before the multiplex clock starts.
    // Deferring a batch to each NextFrame would insert empty frames ahead
    // of timed data while the associated audio already advances. Reloads
    // during playback still use one batch per call and retain the old data.
    while (input.is_open())
        readBatch();
}

bool PacketFileSCE::changed()
{
#ifdef __linux__
    if (notify >= 0) {
        alignas(inotify_event) char events[4096];
        // Bound work even if a busy directory keeps producing events.
        const ssize_t n = read(notify, events, sizeof(events));
        bool reload = false;
        for (ssize_t i = 0; i < n; ) {
            const auto* event = reinterpret_cast<const inotify_event*>(events + i);
            if (event->mask & (IN_IGNORED | IN_MOVE_SELF | IN_DELETE_SELF)) {
                stopWatching();
                return true;
            }
            if ((event->mask & IN_Q_OVERFLOW) || (event->len && filename == event->name))
                reload = true;
            i += sizeof(*event) + event->len;
        }
        return reload;
    }
#endif
    // Fall back to polling if directory notification is unavailable.
    const auto now = chrono::steady_clock::now();
    if (now < nextPoll)
        return false;
    nextPoll = now + chrono::seconds(1);
    struct stat info;
    return stat(current.source_selector.c_str(), &info) == 0 &&
        (info.st_ino != seen.st_ino || info.st_size != seen.st_size ||
         info.st_mtime != seen.st_mtime || info.st_dev != seen.st_dev);
}

void PacketFileSCE::startRead()
{
    pending.clear();
    input = ifstream();
    seen = {};
    const string& path = current.source_selector;
    if (stat(path.c_str(), &seen) == 0 && S_ISREG(seen.st_mode) &&
        seen.st_size > 0 && seen.st_size % payload_size == 0) {
        input.open(path, ios::binary);
        if (input.is_open())
            return;
    }
    cerr << "PacketFile: missing, unreadable or incomplete file " << path << endl;
}

bool PacketFileSCE::validPacket(const uint8_t* p) const
{
    if (((p[0] >> 4) & 3) != current.packet_id ||
        ((p[0] & 8) && p[1] >= current.packet_size))
        return false;
    if (current.data_unit_indicator == 1) {
        const bool first = pending.empty() || (pending[pending.size() - payload_size] & 0x40);
        if (bool(p[0] & 0x80) != first)
            return false;
    }
    CCrc16 crc;
    for (size_t i = 0; i < payload_size - 2; ++i)
        crc(p[i]);
    return crc.result() == ((p[payload_size - 2] << 8) | p[payload_size - 1]);
}

void PacketFileSCE::readBatch()
{
    // Keep serving the last good snapshot while checking a large carousel.
    uint8_t packet[258];
    const size_t total = static_cast<size_t>(seen.st_size);
    const size_t start = pending.size();
    while (pending.size() < total) {
        if (pending.size() - start >= 65536)
            return;
        input.read(reinterpret_cast<char*>(packet), payload_size);
        if (!input || !validPacket(packet))
            break;
        pending.insert(pending.end(), packet, packet + payload_size);
    }
    const bool complete = pending.size() == total &&
        (current.data_unit_indicator != 1 || (pending[total - payload_size] & 0x40)) &&
        input.peek() == EOF && !input.bad();
    input.close();
    if (complete)
        return;
    cerr << "PacketFile: rejected invalid carousel " << current.source_selector << endl;
    pending.clear();
}

void PacketFileSCE::NextFrame(vector<uint8_t>& out, size_t max, double)
{
    if (current.misconfiguration || payload_size < 4 || payload_size > 258 || max < payload_size)
        return;
    if (changed())
        startRead();
    if (input.is_open())
        readBatch();
    if (position == 0 && !input.is_open() && !pending.empty()) {
        active.swap(pending);
        pending.clear();
        cout << "PacketFile: loaded " << current.source_selector << " ("
             << active.size() / payload_size << " packets)" << endl;
    }
    if (active.empty())
        return;

    // PacketStreamMux accounts for one packet per call.
    out.insert(out.end(), active.begin() + position, active.begin() + position + payload_size);
    position = (position + payload_size) % active.size();
}
