// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "StreamMux.h"

// Configure either the linked RT components or one combined TV stream.
bool configureDrtv(const std::vector<Stream>& config, std::vector<StreamMux*>& streams);
