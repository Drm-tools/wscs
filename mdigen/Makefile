# Project: mdigen
VERSION = 0.0.0

CPP = g++
CC  = gcc
TAR = tar
OBJ = svn_version.o mdigenerator.o TextEncode.o TextFileSCE.o PacketSCE.o TranslatingTextSCE.o TickerTextSCE.o Ticker.o wirelist.o fac.o StreamMux.o msc.o drmmux.o mdiout.o packetencoder.o CTAudioMemSCE.o PacketStreamMux.o TDMStreamMux.o FileSCE.o MonitoredFile.o JML.o DUFileSCE.o JMLSCE.o DataGroupEncoder.o PacketFileSCE.o XheAacEncoder.o

LIVEOBJ  = FDKAudioSCE.o CTAudioFileSCE.o TimedTextSCE.o TcpDataSCE.o sndfileinput.o oss.o alsa.o udpTextSCE.o MOTSCE.o MotObject.o MOTEncoder.o MotDirectory.o
# the fdk-aac fork (DRM AAC / HE-AAC and xHE-AAC encoders): the top-level Makefile builds the
# fdk-aac submodule and sets FDK_PREFIX to it; otherwise an install under /usr/local is used
FDK_PREFIX ?= /usr/local
LIBS +=  -L../common -L../dcp -L../sdixml -L../sdc -L../RSLib/ -L$(FDK_PREFIX)/lib -lcommon -ldcp -lsdixml -lsdc -lrs -lstdc++ -lxml2 -lm -lrt -lz -lpcap
LIVELIBS =  -lasound -lsndfile -lsamplerate -lfdk-xhe-aac -lfdk-aac
CXXINCS =  -I$(FDK_PREFIX)/include/fdk-aac -I$(FDK_PREFIX)/include -I/usr/include/libxml2 -I.
CXXINCS +=  -I../sdixml
CXXINCS +=  -I../dcp
CXXINCS +=  -I../common
CXXINCS +=  -I../sdc
CXXINCS +=  -I../RSLib
CXXFLAGS = $(CXXINCS) -Werror -Wall -g -std=c++11
CFLAGS = $(INCS) -Wall -g -D__STDC_LIB_EXT1__ -D__STDC_WANT_LIB_EXT1__=1
CXXFLAGS += $(SANFLAGS)
CFLAGS += $(SANFLAGS)
.PHONY: all all-before all-after clean clean-custom svn_version.cpp

all: all-before mdigen all-after

clean: clean-custom
	rm -f mditestgenerator mdigen mdigen-drtv *.o

mditestgenerator: $(OBJ) main.o
	$(CPP) $(CXXFLAGS) BBCSceFactory.cpp $^ -o $@ $(LIBS)
#	strip $@

mdigen: $(OBJ) $(LIVEOBJ) main.o
	$(CPP) $(CXXFLAGS) -DNOT_JUST_A_TEST_GENERATOR BBCSceFactory.cpp $^ -o $@ $(LIBS) $(LIVELIBS)
#	strip $@

HDR = XheAacEncoder.h sound.h alsa.h sndfileinput.h oss.h ServiceComponentEncoder.h mdigenerator.h platform.h udpTextSCE.h TextEncode.h TextFileSCE.h CTAudioFileSCE.h TranslatingTextSCE.h TimedTextSCE.h BBCSceFactory.h TickerTextSCE.h Ticker.h wirelist.h fac.h StreamMux.h PacketStreamMux.h TDMStreamMux.h msc.h drmmux.h mdiout.h TcpDataSCE.h packetencoder.h PacketSCE.h PacketFileSCE.h DataGroupEncoder.h motdefs.h MOTSCE.h MotObject.h MOTEncoder.h MotDirectory.h wirelist.c FileSCE.h CTAudioMemSCE.h MonitoredFile.h JML.h DUFileSCE.h JMLSCE.h FDKAudioSCE.h

SRC  = XheAacEncoder.cpp alsa.cpp sndfileinput.cpp oss.cpp mdigenerator.cpp udpTextSCE.cpp TextEncode.cpp TextFileSCE.cpp CTAudioFileSCE.cpp TranslatingTextSCE.cpp TimedTextSCE.cpp BBCSceFactory.cpp TickerTextSCE.cpp Ticker.cpp wirelist.c fac.cpp TDMStreamMux.cpp StreamMux.cpp msc.cpp drmmux.cpp mdiout.cpp TcpDataSCE.cpp packetencoder.cpp PacketSCE.cpp PacketFileSCE.cpp DataGroupEncoder.cpp MOTSCE.cpp MotObject.cpp MOTEncoder.cpp MotDirectory.cpp PacketStreamMux.cpp FileSCE.cpp CTAudioMemSCE.cpp MonitoredFile.cpp JML.cpp DUFileSCE.cpp JMLSCE.cpp FDKAudioSCE.cpp

tar: DrtvSource.cpp DrtvSource.h $(HDR) $(SRC) svn_version.cpp Makefile main.cpp
	$(TAR) zcf ../mdigen-$(VERSION).tar.gz $^ debian

svn_version.cpp: $(SRC) $(HDR)
	echo -n 'const char* svn_version() { const char* SVN_Version = "' > svn_version.cpp
	echo -n 999                   >> svn_version.cpp
	echo '"; return SVN_Version; }'   >> svn_version.cpp

install: mdigen
	cp $^ $(DESTDIR)/usr/bin

.PHONY: check-packet-file
check-packet-file: ../tests/packet-file.cpp PacketFileSCE.o PacketSCE.o packetencoder.o
	@set -e; dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; \
	$(CPP) $(CXXFLAGS) $^ -o "$$dir/check" $(LIBS) -lcommon; \
	cd "$$dir"; ./check

.PHONY: check-fdk-reconfigure
check-fdk-reconfigure: ../tests/fdk-reconfigure.cpp FDKAudioSCE.o XheAacEncoder.o
	@set -e; dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; \
	$(CPP) $(CXXFLAGS) $^ -o "$$dir/check" $(LIBS) $(LIVELIBS) -lcommon; \
	cd "$$dir"; ./check

# Opt-in live A/V build. Keep the ordinary mdigen free of VVC/FFmpeg dependencies.
DRTV_PREFIX ?= /usr/local
# Use the system package unless a local codec build was selected.
VVENC_LIBS = $(if $(VVENC_PREFIX),-L$(VVENC_PREFIX)/lib -lvvenc,$(shell pkg-config --libs libvvenc))
DRTV_FLAGS = $(CXXFLAGS) -std=c++17 -I$(DRTV_PREFIX)/include $(shell pkg-config --cflags libavformat libavcodec libavutil)
DRTV_LIBS = -L$(DRTV_PREFIX)/lib -ldrtv $(VVENC_LIBS) -lz -pthread $(shell pkg-config --libs libavformat libavcodec libavutil)
FDKAudioSCE.o: FDKAudioSCE.h XheAacEncoder.h
XheAacEncoder.o: XheAacEncoder.h
msc-drtv.o: msc.cpp DrtvSource.h
	$(CPP) $(DRTV_FLAGS) -DHAVE_DRTV -c $< -o $@
DrtvSource.o: DrtvSource.cpp DrtvSource.h FDKAudioSCE.h XheAacEncoder.h $(DRTV_PREFIX)/include/drtv/live.hpp $(DRTV_PREFIX)/include/drtv/drtv.hpp $(DRTV_PREFIX)/include/drtv/xhe.hpp $(DRTV_PREFIX)/include/drtv/diveemo.hpp $(wildcard $(DRTV_PREFIX)/lib/libdrtv.a)
	$(CPP) $(DRTV_FLAGS) -c $< -o $@
mdigen-drtv: $(filter-out msc.o,$(OBJ)) $(LIVEOBJ) main.o msc-drtv.o DrtvSource.o
	$(CPP) $(CXXFLAGS) -DNOT_JUST_A_TEST_GENERATOR BBCSceFactory.cpp $^ -o $@ $(LIBS) $(LIVELIBS) $(DRTV_LIBS)
