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

#ifndef _PACKETFILESCE_H
#include <cstdint>
#define _PACKETFILESCE_H

#include <chrono>
#include <fstream>
#include <sys/stat.h>
#include "PacketSCE.h"

class PacketFileSCE : public PacketSCE
{
public:
    ~PacketFileSCE() override;
    void NextFrame(std::vector<uint8_t>& buf, size_t max, double stoptime=0) override;
    void ReConfigure(const ServiceComponent&) override;

private:
    void stopWatching();
    bool changed();
    void startRead();
    void readBatch();
    bool validPacket(const uint8_t* packet) const;

    int notify = -1;
    std::string filename;
    std::chrono::steady_clock::time_point nextPoll;
    struct stat seen = {};
    std::ifstream input;
    std::vector<uint8_t> active, pending;
    size_t position = 0;
};
#endif
