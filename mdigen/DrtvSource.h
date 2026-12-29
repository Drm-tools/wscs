// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "StreamMux.h"

// Build the two linked streams together, before the multiplex clock starts.
bool configureDrtv(const std::vector<Stream>& config, std::vector<StreamMux*>& streams);
