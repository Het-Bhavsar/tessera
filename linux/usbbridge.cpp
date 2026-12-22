// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Plugs the chip's Verilog (compiled by Verilator) into Linux's own USB stack.
//   usbbridge WRITES.txt           needs root and the kernel module vhci-hcd
// WRITES.txt goes into the chip through its SPI pins; then the host port stays silent. This program
// is the wire side of a low-speed USB host on uio[0] (D-) and uio[1] (D+): bus reset, keep-alives
// every 1 ms, token, data and handshake packets, CRCs, NRZI, bit stuffing, retries (USB 2.0
// chapters 7 and 8; nothing is shared with the SDK). What to ask the device comes from the Linux
// kernel: vhci-hcd is a virtual USB port that sends its transfers over a socket (USB/IP). The one
// request the kernel keeps to itself on such a port is SET_ADDRESS, so this program sends that.
//   usbbridge WRITES.txt --serve FD    the same on an open socket, for the self-test
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cstring>
#include <deque>
#include <vector>

#include "chip.h"

static const int BIT = 40;                       // clocks per bit: 1.5 Mbit/s at 60 MHz
static volatile sig_atomic_t stop_now = 0;
static void on_signal(int) { stop_now = 1; }
typedef std::vector<uint8_t> Bytes;

enum { OUT = 0xE1, IN = 0x69, SETUP = 0x2D, DATA0 = 0xC3, DATA1 = 0x4B, ACK = 0xD2, NAK = 0x5A, STALL = 0x1E };
enum { EPIPE_ = -32, EPROTO_ = -71, ECONNRESET_ = -104, AGAIN = 1 };

struct Bus {
  Chip c;
  uint64_t next_keepalive = 0;
  unsigned packets = 0, silent = 0, damaged = 0, failed = 0;   // failed: three tries, no answer
  double fastest = 1e9, slowest = 0;             // answer times, bit times

  void drive(int dm, int dp) { c.top.uio_in = dm | dp << 1; }
  void line(char sym, int bits) {                // J: D- high. K: D+ high. 0: both low
    drive(sym == 'J', sym == 'K');
    c.run(bits * BIT);
  }
  // The bus with the host's drivers off: the chip's levels, or the resistors (D- up, D+ down).
  char look() {
    int oe = c.top.uio_oe, o = c.top.uio_out;
    int dm = (oe & 1) ? (o & 1) : 1, dp = (oe & 2) ? (o >> 1 & 1) : 0;
    drive(dm, dp);                               // the chip hears itself, as on a real wire
    c.tick();
    return dm == dp ? '0' : dm ? 'J' : 'K';
  }
  void gap(int bits) { for (int i = bits * BIT; i; i--) look(); }      // inside a transaction
  void idle(uint64_t clocks) {                   // between transactions: keep-alives when due
    uint64_t end = c.clocks + clocks;
    while (c.clocks < end) {
      if (c.clocks >= next_keepalive) {
        line('0', 2); line('J', 1);
        next_keepalive = c.clocks + 1500 * BIT;
      }
      look();
    }
  }
  void reset() {                                 // 10 ms of both lines low, 10 ms to recover
    line('0', 15000); line('J', 1);
    next_keepalive = c.clocks + 1500 * BIT;
    idle(15000 * BIT);
  }

  static void add(std::vector<int>& b, unsigned v, int n) { for (int i = 0; i < n; i++) b.push_back(v >> i & 1); }
  static unsigned crc(const std::vector<int>& bits, size_t from, unsigned poly, int width) {
    unsigned r = (1u << width) - 1;              // shifted right, so the polynomial is reversed
    for (size_t i = from; i < bits.size(); i++) r = (r >> 1) ^ (((r ^ bits[i]) & 1) ? poly : 0);
    return r;
  }
  void send(int pid, int addr = -1, int ep = 0, const Bytes* data = nullptr) {
    std::vector<int> b;
    add(b, 0x80, 8); add(b, pid, 8);
    if (addr >= 0) {
      add(b, addr | ep << 7, 11);
      add(b, ~crc(b, 16, 0x14, 5), 5);
    } else if (data) {
      for (uint8_t v : *data) add(b, v, 8);
      add(b, ~crc(b, 16, 0xA001, 16), 16);
    }
    char s = 'J';
    int ones = 0;
    for (int v : b) {
      if (v) { ones++; } else { s = s == 'J' ? 'K' : 'J'; ones = 0; }
      line(s, 1);
      if (ones == 6) { s = s == 'J' ? 'K' : 'J'; line(s, 1); ones = 0; }
    }
    line('0', 2); line('J', 1);
    packets++;
  }
  // The device's packet: its PID, or 0 for silence, or -1 for a damaged one.
  int receive(Bytes& data) {
    data.clear();
    int wait = BIT;                              // the J that ended the host's packet counts
    char now = look();
    while (now != 'K') { now = look(); if (++wait > 18 * BIT) { silent++; return 0; } }
    double t = (double)wait / BIT;
    fastest = std::min(fastest, t); slowest = std::max(slowest, t);
    std::vector<int> raw;
    char last = 'J', prev = 'K';
    int phase = 1;
    while (raw.size() < 200) {
      if (phase == BIT / 2) {
        if (now == '0') break;
        raw.push_back(now == last); last = now;
      }
      prev = now; now = look();
      phase = (now != prev && now != '0' && prev != '0') ? 0 : (phase + 1) % BIT;
    }
    int low = 0;
    while (now == '0' && low < 4 * BIT) { now = look(); low++; }     // to the end of the packet
    std::vector<int> b;
    int ones = 0;
    bool ok = now == 'J' && raw.size() >= 16;
    for (int v : raw) {
      if (ones == 6) { ok &= v == 0; ones = 0; continue; }
      b.push_back(v); ones = v ? ones + 1 : 0;
    }
    auto byte = [&](size_t at) { int v = 0; for (int i = 0; i < 8; i++) v |= b[at + i] << i; return v; };
    int pid = 0;
    if (ok && b.size() >= 16 && b.size() % 8 == 0 && byte(0) == 0x80) {
      pid = byte(8);
      ok = (pid & 15) == (~pid >> 4 & 15);
      if (pid == DATA0 || pid == DATA1) {
        ok &= b.size() >= 32 && crc(b, 16, 0xA001, 16) == 0xB001;    // what is left when right
        for (size_t k = 16; ok && k + 16 < b.size(); k += 8) data.push_back(byte(k));
      }
    } else ok = false;
    gap(2);
    if (!ok) { damaged++; return -1; }
    return pid;
  }

  // One transaction, tried three times. 0 = done, AGAIN = NAK, or a negative Linux error.
  int in(int addr, int ep, int& toggle, Bytes& data) {
    for (int k = 0; k < 3; k++) {
      idle(2 * BIT);
      send(IN, addr, ep);
      int p = receive(data);
      if (p == NAK) return AGAIN;
      if (p == STALL) return EPIPE_;
      if (p != DATA0 && p != DATA1) { idle(4 * BIT); continue; }
      gap(1);
      send(ACK);
      idle(3 * BIT);
      if ((p == DATA1) != toggle) continue;      // a repeat
      toggle ^= 1;
      return 0;
    }
    failed++;
    return EPROTO_;
  }
  int out(int token, int addr, int ep, int toggle, const Bytes& data) {
    Bytes none;
    for (int k = 0; k < 3; k++) {
      idle(2 * BIT);
      send(token, addr, ep);
      gap(3);
      send(toggle ? DATA1 : DATA0, -1, 0, &data);
      int p = receive(none);
      idle(BIT);
      if (p == ACK) return 0;
      if (p == NAK) return AGAIN;
      if (p == STALL) return EPIPE_;
    }
    failed++;
    return EPROTO_;
  }
  int control(int addr, const uint8_t* setup, Bytes& data, int want) {
    int st = out(SETUP, addr, 0, 0, Bytes(setup, setup + 8));
    if (st) return st;
    bool dev2host = (setup[0] & 0x80) && want;
    int toggle = 1;
    Bytes part;
    if (dev2host) {
      data.clear();
      while ((int)data.size() < want) {
        for (int n = 0; (st = in(addr, 0, toggle, part)) == AGAIN && n < 1000; n++) idle(20 * BIT);
        if (st) return st;
        data.insert(data.end(), part.begin(), part.end());
        if (part.size() < 8) break;
      }
      for (int n = 0; (st = out(OUT, addr, 0, 1, Bytes())) == AGAIN && n < 1000; n++) idle(20 * BIT);
      return st;
    }
    for (size_t k = 0; k < data.size(); k += 8) {
      Bytes d(data.begin() + k, data.begin() + std::min(k + 8, data.size()));
      for (int n = 0; (st = out(OUT, addr, 0, toggle, d)) == AGAIN && n < 1000; n++) idle(20 * BIT);
      if (st) return st;
      toggle ^= 1;
    }
    toggle = 1;
    for (int n = 0; (st = in(addr, 0, toggle, part)) == AGAIN && n < 1000; n++) idle(20 * BIT);
    return st;
  }
};

// ---------------- USB/IP (Documentation/usb/usbip_protocol.rst in the Linux source) ----------------
struct Head { uint32_t w[12]; };                 // 48 bytes, big endian

static bool all(int fd, void* p, size_t n, bool wr) {
  uint8_t* b = (uint8_t*)p;
  while (n) {
    ssize_t k = wr ? send(fd, b, n, MSG_NOSIGNAL) : recv(fd, b, n, 0);
    if (k <= 0) return false;
    b += k; n -= k;
  }
  return true;
}

struct Urb { uint32_t seq; int len; };

int main(int argc, char** argv) {
  bool serve = argc == 4 && !strcmp(argv[2], "--serve");
  if (argc != 2 && !serve) { fprintf(stderr, "usage: usbbridge WRITES.txt [--serve FD]\n"); return 2; }
  signal(SIGINT, on_signal);
  signal(SIGTERM, on_signal);
  setvbuf(stdout, nullptr, _IOLBF, 0);
  Bus bus;
  bus.drive(1, 0);
  int nw = bus.c.boot(argv[1]);
  printf("chip loaded with %d register writes; the host port is silent from here\n", nw);
  bus.reset();
  const int addr = 1;
  const uint8_t set_address[8] = {0, 5, addr, 0, 0, 0, 0, 0};
  Bytes none;
  int st = bus.control(0, set_address, none, 0);
  bus.idle(3000 * BIT);
  printf("bus reset, SET_ADDRESS %d: %s\n", addr, st == 0 ? "accepted" : "FAILED");
  if (st) return 1;

  int fd;
  if (serve) fd = atoi(argv[3]);
  else {                                         // a TCP pair to ourselves; the kernel gets one end
    int l = socket(AF_INET, SOCK_STREAM, 0), k = socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in a{};
    a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    socklen_t n = sizeof a;
    if (bind(l, (sockaddr*)&a, n) || listen(l, 1) || getsockname(l, (sockaddr*)&a, &n) ||
        connect(k, (sockaddr*)&a, n) || (fd = accept(l, nullptr, nullptr)) < 0) { perror("socket"); return 1; }
    char msg[64];
    int m = snprintf(msg, sizeof msg, "0 %d %d 1", k, 0x10002);      // port, socket, id, low speed
    int at = open("/sys/devices/platform/vhci_hcd.0/attach", O_WRONLY);
    if (at < 0 || write(at, msg, m) != m) { perror("vhci_hcd attach"); return 1; }
    close(at); close(l);
    printf("plugged into the kernel's virtual port\n");
  }

  std::deque<Urb> polls;                         // interrupt transfers that wait for a report
  int toggle1 = 0;
  unsigned transfers = 0, stalls = 0, reports = 0;
  auto reply = [&](uint32_t seq, int status, const Bytes& d, int actual) {
    Head h{};
    h.w[0] = htonl(3); h.w[1] = htonl(seq);
    h.w[5] = htonl((uint32_t)status); h.w[6] = htonl(actual);
    Bytes m((uint8_t*)&h, (uint8_t*)&h + 48);
    m.insert(m.end(), d.begin(), d.end());
    all(fd, m.data(), m.size(), true);
  };
  while (!stop_now) {
    pollfd p{fd, POLLIN, 0};
    if (poll(&p, 1, 0) > 0) {
      Head h;
      if (!all(fd, &h, 48, false)) break;
      uint32_t cmd = ntohl(h.w[0]), seq = ntohl(h.w[1]), dir = ntohl(h.w[3]), ep = ntohl(h.w[4]);
      if (cmd == 2) {                            // cancel a waiting transfer
        uint32_t victim = ntohl(h.w[5]);
        auto it = std::find_if(polls.begin(), polls.end(), [&](const Urb& u) { return u.seq == victim; });
        Head r{};
        r.w[0] = htonl(4); r.w[1] = htonl(seq);
        r.w[5] = htonl(it != polls.end() ? (uint32_t)ECONNRESET_ : 0);
        if (it != polls.end()) polls.erase(it);
        all(fd, &r, 48, true);
        continue;
      }
      int len = ntohl(h.w[6]);
      Bytes d;
      if (dir == 0 && len) { d.resize(len); if (!all(fd, d.data(), len, false)) break; }
      if (ep == 0) {
        const uint8_t* s = (const uint8_t*)&h.w[10];
        int r = bus.control(addr, s, d, dir ? len : 0);
        transfers++; stalls += r == EPIPE_;
        printf("control %02x %02x value %02x%02x length %3d: %s, %zu bytes\n", s[0], s[1], s[3], s[2],
               len, r == 0 ? "ok" : r == EPIPE_ ? "STALL" : "ERROR", dir ? d.size() : 0);
        if (dir && r == 0) reply(seq, 0, d, d.size());
        else reply(seq, r == AGAIN ? EPROTO_ : r, Bytes(), r == 0 && !dir ? len : 0);
      } else if (ep == 1 && dir) polls.push_back({seq, len});
      else reply(seq, EPIPE_, Bytes(), 0);
      continue;
    }
    if (!polls.empty()) {
      Bytes d;
      int r = bus.in(addr, 1, toggle1, d);
      if (r != AGAIN) {
        Urb u = polls.front();
        polls.pop_front();
        reports++;
        reply(u.seq, r, r ? Bytes() : d, r ? 0 : d.size());
      }
    }
    bus.idle(1500 * BIT);                        // about one poll per 1 ms frame
  }
  printf("%u control transfers (%u refused with STALL), %u reports, %u packets sent, %u asked again, "
         "%u failed, answers after %.2f to %.2f bit times, %.3f s of chip time\n",
         transfers, stalls, reports, bus.packets, bus.silent + bus.damaged, bus.failed, bus.fastest, bus.slowest,
         bus.c.clocks / 60e6);
  return bus.failed || bus.damaged;
}
