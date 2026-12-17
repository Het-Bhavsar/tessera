# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Independent reference encoders/decoders, written from the protocol definitions and
never from Tessera's own tables or programs. Tests (RTL, gate level, chip model) check the
chip's pins with these, so a shared bug cannot hide itself.
All functions work on per-clock pin samples (lists of 0/1)."""


def uart_decode(samples, bit, nbits=8):
    """8N1 UART, LSB first. Returns (bytes, start-edge indices)."""
    out, starts, i, n = [], [], 1, len(samples)
    while i < n:
        if samples[i - 1] == 1 and samples[i] == 0:
            mid = i + bit // 2
            if mid + bit * (nbits + 1) >= n:
                break
            if samples[mid] != 0:
                i += 1
                continue
            v = 0
            for k in range(nbits):
                v |= samples[mid + bit * (k + 1)] << k
            if samples[mid + bit * (nbits + 1)] != 1:
                raise ValueError(f"UART: missing stop bit at sample {i}")
            out.append(v)
            starts.append(i)
            i = mid + bit * (nbits + 1)
        else:
            i += 1
    return out, starts


def spi_decode(mosi, sck, cpol=0, cpha=0, bits=8):
    """Sample MOSI on the capture edge (mode 0: SCK rising), MSB first.
    Decoding starts once SCK sits at its idle level (CPOL), as CS would mark on a real bus."""
    rising = (cpol == 0) == (cpha == 0)
    t0 = sck.index(cpol) if cpol in sck else len(sck)
    edges = [i for i in range(max(1, t0 + 1), len(sck))
             if (sck[i - 1], sck[i]) == ((0, 1) if rising else (1, 0))]
    bitlist = [mosi[i] for i in edges]
    return [int("".join(map(str, bitlist[i:i + bits])), 2) for i in range(0, len(bitlist) - bits + 1, bits)]


def i2c_decode(sda, scl):
    """Returns a list of transactions; each is a list of (byte, ack) with START/STOP framing."""
    txns, cur, bitbuf = [], None, []
    for i in range(1, len(sda)):
        if scl[i] and scl[i - 1] and sda[i - 1] and not sda[i]:          # START
            cur, bitbuf = [], []
        elif scl[i] and scl[i - 1] and not sda[i - 1] and sda[i]:        # STOP
            if cur is not None:
                txns.append(cur)
            cur = None
        elif scl[i] and not scl[i - 1] and cur is not None:              # SCL rising: sample
            bitbuf.append(sda[i])
            if len(bitbuf) == 9:
                cur.append((int("".join(map(str, bitbuf[:8])), 2), bitbuf[8] == 0))
                bitbuf = []
    return txns


def edge_times(samples):
    return [i for i in range(1, len(samples)) if samples[i] != samples[i - 1]]


def ref_line(bits, code, start_level=0):
    """Reference line coder from the standards' definitions (not from Tessera's tables)."""
    lvl, prev, chips = start_level, 0, []
    for b in bits:
        if code == "nrz":
            chips.append(b)
        elif code == "nrzi":            # USB: 0 = transition, 1 = no transition
            if b == 0:
                lvl ^= 1
            chips.append(lvl)
        elif code == "manchester":      # IEEE 802.3: 1 = low-to-high, 0 = high-to-low
            chips += [0, 1] if b else [1, 0]
        elif code == "diffman":         # always a mid transition; 0 adds a start transition
            if b == 0:
                lvl ^= 1
            chips.append(lvl)
            lvl ^= 1
            chips.append(lvl)
        elif code == "bmc":             # biphase mark: start transition; 1 adds a mid one
            lvl ^= 1
            chips.append(lvl)
            if b:
                lvl ^= 1
            chips.append(lvl)
        elif code == "miller":          # 1 = mid transition; 0 after 0 = start transition
            if b == 0 and prev == 0:
                lvl ^= 1
            chips.append(lvl)
            if b:
                lvl ^= 1
            chips.append(lvl)
        else:
            raise ValueError(code)
        prev = b
    return chips


def stuff(bits, n, mode):
    """mode 0: insert 0 after n ones (USB/HDLC). mode 1: insert complement after n equal (CAN)."""
    out, run, last = [], 0, None
    for b in bits:
        out.append(b)
        if mode == 0:
            run = run + 1 if b else 0
            if run == n:
                out.append(0)
                run = 0
        else:
            run = run + 1 if b == last else 1
            last = b
            if run == n:
                s = 1 - b
                out.append(s)
                run, last = 1, s
    return out


def crc_bits(bits, width, poly, init, refout=False, xorout=0):
    """Bit-serial CRC over bits in wire order (MSB-first LFSR)."""
    mask = (1 << width) - 1
    crc = init & mask
    for b in bits:
        fb = ((crc >> (width - 1)) & 1) ^ b
        crc = (crc << 1) & mask
        if fb:
            crc ^= poly & mask
    if refout:
        crc = int(f"{crc:0{width}b}"[::-1], 2)
    return (crc ^ xorout) & mask


def crc_bytes(data, width, poly, init, refin, refout, xorout):
    """Catalogue CRC over bytes (reflected input = LSB of each byte first)."""
    bits = []
    for byte in data:
        order = range(8) if refin else range(7, -1, -1)
        bits += [(byte >> k) & 1 for k in order]
    return crc_bits(bits, width, poly, init, refout, xorout)


def contains(haystack, needle):
    return "".join(map(str, needle)) in "".join(map(str, haystack))


def to_bits(data):
    return [(b >> k) & 1 for b in data for k in range(8)]


def to_words(data):
    return [int.from_bytes(bytes(data[i:i + 4]), "little") for i in range(0, len(data), 4)]
