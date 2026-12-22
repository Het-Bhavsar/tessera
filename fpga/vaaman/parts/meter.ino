// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
// The device for twin.py, on an ESP32 (Arduino core). 16 registers behind a UART, 460800 baud, 8N1:
//   'W' a d -> 'K'    'R' a -> d    'S' -> number of writes, register 0    anything else -> 'E'
// GPIO16 = RX, GPIO17 = TX, GPIO4 = reset (a high pulse clears everything).
// FIRMWARE 2 has one bug, the kind that slips in with a text library: the byte 13 is never sent.

#define FIRMWARE 1

const int RX_PIN = 16, TX_PIN = 17, RESET_PIN = 4;
uint8_t reg[16], writes, cmd[3], have;
volatile bool resetSeen;

void IRAM_ATTR onReset() { resetSeen = true; }

void clearAll() {
  memset(reg, 0, sizeof reg);
  writes = have = 0;
  resetSeen = false;
  while (Serial2.available()) Serial2.read();
}

void answer(uint8_t b) {
#if FIRMWARE == 2
  if (b == 13) return;
#endif
  Serial2.write(b);
}

void setup() {
  Serial2.begin(460800, SERIAL_8N1, RX_PIN, TX_PIN);
  Serial2.setRxFIFOFull(1);                 // hand over every byte at once
  pinMode(RESET_PIN, INPUT_PULLDOWN);
  attachInterrupt(digitalPinToInterrupt(RESET_PIN), onReset, RISING);
  clearAll();
}

void loop() {
  if (resetSeen) clearAll();
  if (!Serial2.available()) return;
  cmd[have++] = Serial2.read();
  uint8_t need = cmd[0] == 'W' ? 3 : cmd[0] == 'R' ? 2 : 1;
  if (have < need) return;
  have = 0;
  switch (cmd[0]) {
    case 'W': reg[cmd[1] & 15] = cmd[2]; writes++; answer('K'); break;
    case 'R': answer(reg[cmd[1] & 15]); break;
    case 'S': answer(writes); answer(reg[0]); break;
    default: answer('E');
  }
}
