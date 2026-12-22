// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Puts the chip's Verilog (compiled by Verilator) on a Linux network interface.
//   tapbridge IFNAME WRITES.txt
// WRITES.txt: one "address data" pair (hex) per host register write; they go in through the real
// SPI pins, then CS_N stays high: the chip works alone. After that every frame Linux sends on the
// TAP interface is put on the RD pin as 10BASE-T Manchester (preamble, SFD, FCS, TP_IDL), and every
// frame decoded from TD+ / TD- with a right FCS is given to Linux. The Manchester code here is
// written from IEEE 802.3 and shares nothing with the SDK.
#include <fcntl.h>
#include <linux/if.h>
#include <linux/if_tun.h>
#include <signal.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

#include "chip.h"

static const int RD = 3, TDP = 3, TDN = 4;       // ui[3], uo[3], uo[4]
static const int HALF = 3;                       // clocks per half bit at 60 MHz
static volatile sig_atomic_t stop_now = 0;
static void on_signal(int) { stop_now = 1; }

static uint32_t crc32(const std::vector<uint8_t>& d) {
  uint32_t c = 0xFFFFFFFFu;
  for (uint8_t b : d) {
    c ^= b;
    for (int i = 0; i < 8; i++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1)));
  }
  return ~c;
}

int main(int argc, char** argv) {
  if (argc != 3) { fprintf(stderr, "usage: tapbridge IFNAME WRITES.txt\n"); return 2; }
  int tap = open("/dev/net/tun", O_RDWR | O_NONBLOCK);
  struct ifreq ifr;
  memset(&ifr, 0, sizeof ifr);
  ifr.ifr_flags = IFF_TAP | IFF_NO_PI;
  strncpy(ifr.ifr_name, argv[1], IFNAMSIZ - 1);
  if (tap < 0 || ioctl(tap, TUNSETIFF, &ifr) < 0) { perror("tap"); return 1; }
  signal(SIGINT, on_signal);
  signal(SIGTERM, on_signal);

  Chip c;
  int nw = c.boot(argv[2]);
  printf("chip loaded with %d register writes; the host port is silent from here\n", nw);
  fflush(stdout);

  std::vector<uint8_t> chips;                    // levels to put on RD, one per half bit
  size_t at = 0; int sub = 0;
  std::vector<int> seen;                         // what TD+/TD- did, one sample per clock
  int quiet = 0;
  unsigned in = 0, out = 0, pulses = 0, bad = 0;
  uint8_t buf[2048];
  while (!stop_now) {
    // Linux -> chip
    if (chips.empty() && (c.clocks & 63) == 0) {
      ssize_t n = read(tap, buf, sizeof buf);
      if (n > 0) {
        std::vector<uint8_t> body(buf, buf + n);
        while (body.size() < 60) body.push_back(0);
        uint32_t fcs = crc32(body);
        std::vector<uint8_t> w(7, 0x55);
        w.push_back(0xD5);
        w.insert(w.end(), body.begin(), body.end());
        for (int i = 0; i < 4; i++) w.push_back(fcs >> (8 * i));
        for (uint8_t b : w)
          for (int i = 0; i < 8; i++) {          // a 1 is low then high, a 0 high then low
            int v = (b >> i) & 1;
            chips.push_back(!v); chips.push_back(v);
          }
        for (int i = 0; i < 5; i++) chips.push_back(1);          // TP_IDL
        for (int i = 0; i < 2 * 96; i++) chips.push_back(0);     // the gap between frames
        at = 0; sub = 0; in++;
      }
    }
    if (!chips.empty()) {
      c.pin(RD, chips[at]);
      if (++sub == HALF) { sub = 0; if (++at == chips.size()) chips.clear(); }
    }
    c.tick();
    // chip -> Linux
    int tp = (c.top.uo_out >> TDP) & 1, tn = (c.top.uo_out >> TDN) & 1;
    if (tp || tn) { seen.push_back(tp - tn); quiet = 0; }
    else if (!seen.empty() && ++quiet == 8) {
      if (seen.size() <= 8) { pulses++; }        // a link pulse
      else {
        std::vector<int> bits;                   // both halves of each bit must differ
        for (size_t k = 0; k + 2 * HALF <= seen.size(); k += 2 * HALF) {
          int h1 = seen[k + 1], h2 = seen[k + HALF + 1];
          if (h1 == h2) break;                   // TP_IDL
          bits.push_back(h2 > 0);
        }
        size_t s = 0;
        while (s + 1 < bits.size() && !(bits[s] && bits[s + 1])) s++;    // the end of the SFD
        std::vector<uint8_t> r;
        for (size_t k = s + 2; k + 8 <= bits.size(); k += 8) {
          int b = 0;
          for (int i = 0; i < 8; i++) b |= bits[k + i] << i;
          r.push_back(b);
        }
        bool ok = r.size() >= 64;
        if (ok) {
          uint32_t fcs = 0;
          for (int i = 0; i < 4; i++) fcs |= (uint32_t)r[r.size() - 4 + i] << (8 * i);
          r.resize(r.size() - 4);
          ok = crc32(r) == fcs;
        }
        if (ok) { out++; if (write(tap, r.data(), r.size()) < 0) perror("tap write"); }
        else bad++;
      }
      seen.clear();
    }
  }
  printf("%u frames from Linux, %u answers from the chip, %u bad, %u link pulses, %.3f s of chip time\n",
         in, out, bad, pulses, c.clocks / 60e6);
  return bad != 0;
}
