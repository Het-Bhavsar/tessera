// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
// The device for unknown_wire.py, on an ESP32 (Arduino core 3.x). The RMT unit makes and times the edges, the
// line code and the device itself are in wire_device.h.
// GPIO16 = commands in, GPIO17 = answers out, GPIO4 = reset (a high pulse clears everything).
// CONTROLLER 1: also plays a working system that the chip can listen to, on GPIO18.

#define FIRMWARE 1      // 1 = good, 2 = with the bug
#define CONTROLLER 0    // 1 on one of the two boards

#include "wire_device.h"

const int RX_PIN = 16, TX_PIN = 17, RESET_PIN = 4, TALK_PIN = 18;
const uint32_t HZ = 10000000;                       // RMT ticks of 0.1 us
const uint16_t CHIP = HZ / 1000000 * wire::CHIP_US;
const uint32_t PAUSE_MS = 5;                        // between two commands of the controller

wire::Device device;
rmt_data_t heard[wire::MAX_RUNS / 2 + 1], reply[wire::MAX_RUNS / 2 + 1], talk[wire::MAX_RUNS / 2 + 1];
size_t nheard;
volatile bool resetSeen;

void IRAM_ATTR onReset() { resetSeen = true; }

void stop(const char *what) {
  for (;;) {
    Serial.println(what);
    delay(1000);
  }
}

size_t symbols(const uint8_t *runs, size_t n, rmt_data_t *out) {
  for (size_t i = 0; i < n; i += 2) {
    out[i / 2].level0 = 1;
    out[i / 2].duration0 = runs[i] * CHIP;
    out[i / 2].level1 = 0;
    out[i / 2].duration1 = runs[i + 1] * CHIP;
  }
  return n / 2;
}

void listen() {
  nheard = sizeof heard / sizeof heard[0];
  rmtReadAsync(RX_PIN, heard, &nheard);
}

void setup() {
  Serial.begin(115200);
  pinMode(RESET_PIN, INPUT_PULLDOWN);
  attachInterrupt(digitalPinToInterrupt(RESET_PIN), onReset, RISING);
  device.reset(FIRMWARE);
  if (!rmtInit(TX_PIN, RMT_TX_MODE, RMT_MEM_NUM_BLOCKS_2, HZ) || !rmtInit(RX_PIN, RMT_RX_MODE, RMT_MEM_NUM_BLOCKS_2, HZ))
    stop("RMT for the device failed");
  if (!rmtSetEOT(TX_PIN, 0) || !rmtSetRxMaxThreshold(RX_PIN, wire::QUIET * CHIP)) stop("RMT settings failed");
#if CONTROLLER
  if (!rmtInit(TALK_PIN, RMT_TX_MODE, RMT_MEM_NUM_BLOCKS_2, HZ) || !rmtSetEOT(TALK_PIN, 0)) stop("RMT for the controller failed");
#endif
  listen();
  Serial.printf("wire_device, firmware %d, controller %d\n", FIRMWARE, CONTROLLER);
}

void loop() {
  static uint8_t runs[wire::MAX_RUNS + 1], out[wire::MAX_RUNS + 1];
  if (resetSeen) {
    resetSeen = false;
    device.reset(FIRMWARE);
  }
  if (rmtReceiveCompleted(RX_PIN)) {
    size_t n = 0;
    for (size_t i = 0; i < nheard && n + 2 <= wire::MAX_RUNS; i++) {
      runs[n++] = (heard[i].duration0 + CHIP / 2) / CHIP;
      runs[n++] = (heard[i].duration1 + CHIP / 2) / CHIP;
    }
    size_t k = device.frame(runs, n, out);
    listen();
    if (k) rmtWrite(TX_PIN, reply, symbols(out, k, reply), RMT_WAIT_FOR_EVER);
  }
#if CONTROLLER
  static uint32_t last;
  static size_t turn;
  if (millis() - last >= PAUSE_MS && rmtTransmitCompleted(TALK_PIN)) {
    last = millis();
    size_t k = wire::traffic(turn++, runs);
    rmtWriteAsync(TALK_PIN, talk, symbols(runs, k, talk));
  }
#endif
}
