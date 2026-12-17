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
    """Returns a list of segments; each is a list of (byte, ack). A segment runs from a START
    to the next STOP or repeated START."""
    txns, cur, bitbuf = [], None, []
    for i in range(1, len(sda)):
        if scl[i] and scl[i - 1] and sda[i - 1] and not sda[i]:          # START / repeated START
            if cur:
                txns.append(cur)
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


def ps2_decode(clk, data, min_inhibit=6000):
    """Device-to-host PS/2 frames sampled on falling CLK: list of (byte, start_ok, parity_ok,
    stop_ok). A frame starts at a falling edge with DATA low; other edges between frames are
    skipped, and so is a host-to-device command (an inhibit of >= min_inhibit clocks followed
    by 11 device clock pulses; see ps2_host_commands)."""
    falls, i, n = [], 1, len(clk)
    while i < n:
        if clk[i - 1] and not clk[i]:
            j = i
            while j < n and not clk[j]:
                j += 1
            falls.append((i, j - i, j < n and not data[j]))
            i = j
        else:
            i += 1
    bits, k = [], 0
    while k < len(falls):
        at, low, rts = falls[k]
        if low >= min_inhibit and rts:                  # host request to send: skip it
            k += 12
            continue
        bits.append(data[at])
        k += 1
    out, k = [], 0
    while k + 11 <= len(bits):
        if bits[k]:
            k += 1
            continue
        f = bits[k:k + 11]
        byte = sum(b << q for q, b in enumerate(f[1:9]))
        out.append((byte, f[0] == 0, (sum(f[1:10]) & 1) == 1, f[10] == 1))
        k += 11
    return out


def ps2_host_commands(clk, data, min_inhibit=6000):
    """Host-to-device PS/2 frames: after CLK has been held low >= min_inhibit clocks and DATA
    pulled low (request to send), the device samples DATA on each rising CLK edge: 8 data bits
    LSB first, odd parity, stop (1), then the device's acknowledge (DATA low on the 11th
    pulse). Returns (byte, parity_ok, stop_ok, acked) per command."""
    out, i, n = [], 1, len(clk)
    while i < n:
        if clk[i] or not clk[i - 1]:
            i += 1
            continue
        j = i                                          # CLK fell at i: how long is it low?
        while j < n and not clk[j]:
            j += 1
        if j - i < min_inhibit or j >= n or data[j]:
            i = j + 1
            continue
        rises = []
        k = j + 1
        while k < n and len(rises) < 11:
            if clk[k] and not clk[k - 1]:
                rises.append(k)
            k += 1
        if len(rises) < 11:
            break
        bits = [data[r + 2] for r in rises]            # just after the rising edge
        byte = sum(b << q for q, b in enumerate(bits[:8]))
        out.append((byte, (sum(bits[:9]) & 1) == 1, bits[9] == 1, bits[10] == 0))
        i = rises[-1] + 1
    return out


def ps2_word(word):
    """Unpack a word from ps2/host.tas (frame in bits 31:21) to (byte, start, parity, stop) ok."""
    f = [(word >> (21 + i)) & 1 for i in range(11)]
    return (sum(b << i for i, b in enumerate(f[1:9])), f[0] == 0, (sum(f[1:10]) & 1) == 1, f[10] == 1)


# ---------------- CAN (ISO 11898-1), written from the standard ----------------
def can_crc15(bits):
    """CRC-15/CAN: polynomial x^15+x^14+x^10+x^8+x^7+x^4+x^3+1, init 0, over SOF..data."""
    crc = 0
    for b in bits:
        nxt = b ^ (crc >> 14)
        crc = (crc << 1) & 0x7FFF
        if nxt:
            crc ^= 0x4599
    return crc


def can_frame_bits(ident, data, rtr=0):
    """Unstuffed base-format data frame from SOF to the end of the CRC sequence."""
    data = bytes(data)
    bits = [0] + [(ident >> (10 - i)) & 1 for i in range(11)] + [rtr, 0, 0]
    bits += [(len(data) >> (3 - i)) & 1 for i in range(4)]
    for byte in data:
        bits += [(byte >> (7 - i)) & 1 for i in range(8)]
    crc = can_crc15(bits)
    return bits + [(crc >> (14 - i)) & 1 for i in range(15)]


def can_decode(bus, bit):
    """Decode base-format CAN frames from a bus trace (one sample per clock), `bit` clocks per
    bit: hard sync on a SOF after bus idle (the 10 recessive bits of ACK delimiter + EOF + 2 of
    the intermission at least; a node may start right after the 3-bit intermission), resync on recessive-to-dominant
    edges, sample at 75 % of each bit. Returns one dict per frame: id, rtr, dlc, data, crc,
    crc_ok, stuff_ok, crc_delim, ack (ACK slot dominant), form_ok (delimiters and EOF)."""
    frames, i, n, idle = [], 1, len(bus), 0
    while i < n:
        if bus[i]:
            idle, i = idle + 1, i + 1
            continue
        if idle < 10 * bit:
            idle, i = 0, i + 1
            continue
        raw, nominal, fr = [], i, None
        while nominal + bit < n and len(raw) < 160:
            raw.append(bus[nominal + (3 * bit) // 4])
            nxt = nominal + bit
            for j in range(nxt - bit // 4, min(nxt + bit // 4, n)):
                if bus[j - 1] == 1 and bus[j] == 0:
                    nxt = j
                    break
            nominal = nxt
            fr = _can_parse(raw)
            if fr:
                break
        if fr:
            frames.append(fr)
        i, idle = nominal, (8 * bit if fr else 0)       # ACK delimiter + EOF were recessive
    return frames


def can_crc_end(raw, check=False):
    """Index in raw (sampled bits from SOF) just after the CRC sequence and its trailing stuff
    bit, or None if not reached yet. check=True: return whether the CRC is right instead."""
    bits, i, run, last, total = [], 0, 0, None, None
    while i < len(raw):
        b = raw[i]
        i += 1
        bits.append(b)
        run = run + 1 if b == last else 1
        last = b
        if len(bits) == 19:
            dlc = sum(bits[15 + k] << (3 - k) for k in range(4))
            total = 19 + 8 * min(dlc, 8) + 15
        if run == 5:
            if i >= len(raw):
                return None
            last, run = raw[i], 1
            i += 1
        if total is not None and len(bits) == total:
            if check:
                crc = sum(bits[total - 15 + k] << (14 - k) for k in range(15))
                return crc == can_crc15(bits[:total - 15])
            return i
    return None


def _can_parse(raw):
    """raw = bits sampled from SOF. Destuff through the CRC sequence, then read the
    unstuffed tail (CRC delimiter, ACK slot, ACK delimiter, 7 EOF bits). None until complete."""
    bits, i, run, last, stuff_ok, total = [], 0, 0, None, True, None
    while i < len(raw):
        b = raw[i]
        i += 1
        bits.append(b)
        run = run + 1 if b == last else 1
        last = b
        if len(bits) == 19:
            dlc = sum(bits[15 + k] << (3 - k) for k in range(4))
            total = 19 + 8 * min(dlc, 8) + 15
        if run == 5:                                  # the next bit is a stuff bit
            if i >= len(raw):
                return None
            stuff_ok &= raw[i] != last
            last, run = raw[i], 1
            i += 1
        if total is not None and len(bits) == total:
            break
    if total is None or len(bits) < total or len(raw) < i + 10:
        return None
    tail = raw[i:i + 10]
    ident = sum(bits[1 + k] << (10 - k) for k in range(11))
    dlc = sum(bits[15 + k] << (3 - k) for k in range(4))
    data = bytes(sum(bits[19 + 8 * j + k] << (7 - k) for k in range(8)) for j in range(min(dlc, 8)))
    crc = sum(bits[total - 15 + k] << (14 - k) for k in range(15))
    return dict(id=ident, rtr=bits[12], dlc=dlc, data=data, crc=crc,
                crc_ok=crc == can_crc15(bits[:total - 15]), stuff_ok=stuff_ok,
                crc_delim=tail[0] == 1, ack=tail[1] == 0,
                form_ok=tail[0] == 1 and tail[2:] == [1] * 8)


# ---------------- USB 1.x/2.0 (low and full speed), written from the specification ----------------
def usb_crc_bits(bits, width):
    """CRC5 (x^5+x^2+1) or CRC16 (x^16+x^15+x^2+1) as the spec defines it: shift register preset
    to all ones, data LSB first, the CRC is the ones' complement of the remainder, sent MSb
    of the remainder first. Returns the CRC's bits in wire order."""
    poly = 0b00101 if width == 5 else 0x8005
    mask = (1 << width) - 1
    reg = mask
    for b in bits:
        fb = ((reg >> (width - 1)) & 1) ^ b
        reg = (reg << 1) & mask
        if fb:
            reg ^= poly
    rem = reg ^ mask
    return [(rem >> (width - 1 - i)) & 1 for i in range(width)]


def usb_residual_ok(bits, width):
    """Run data + received CRC through the checker: the remainder must be the spec's residual
    (CRC5: 01100b, CRC16: 1000000000001101b)."""
    poly = 0b00101 if width == 5 else 0x8005
    mask = (1 << width) - 1
    reg = mask
    for b in bits:
        fb = ((reg >> (width - 1)) & 1) ^ b
        reg = (reg << 1) & mask
        if fb:
            reg ^= poly
    return reg == (0b01100 if width == 5 else 0b1000000000001101)


def lsb_bits(v, n):
    return [(v >> i) & 1 for i in range(n)]


USB_PIDS = {0x1: "OUT", 0x9: "IN", 0x5: "SOF", 0xD: "SETUP", 0x3: "DATA0", 0xB: "DATA1",
            0x2: "ACK", 0xA: "NAK", 0xE: "STALL"}


def usb_packet_bits(pid, addr=None, endp=None, data=None):
    """Unstuffed packet bits after SYNC: PID (4 bits + complement), then token fields + CRC5 or
    data bytes + CRC16, LSB first."""
    bits = lsb_bits(pid | (~pid & 0xF) << 4, 8)
    if addr is not None:
        body = lsb_bits(addr, 7) + lsb_bits(endp, 4)
        bits += body + usb_crc_bits(body, 5)
    elif data is not None:
        body = [b for byte in bytes(data) for b in lsb_bits(byte, 8)]
        bits += body + usb_crc_bits(body, 16)
    return bits


def usb_decode(dp, dm, bit, low_speed=False):
    """Decode USB packets from D+ / D- traces (one sample per clock), `bit` clocks per bit.
    J/K by the speed's convention, SYNC (KJKJKJKK), NRZI (no transition = 1), destuffing (drop
    the 0 after six 1s), EOP = SE0 then J. Returns dicts: pid, name, pid_ok, fields, crc_ok,
    stuff_ok, eop_bits (SE0 length in bit times)."""
    n = len(dp)
    sym = []
    for i in range(n):
        if not dp[i] and not dm[i]:
            sym.append("0")
        elif dp[i] != dm[i]:
            j = dm[i] if low_speed else dp[i]
            sym.append("J" if j else "K")
        else:
            sym.append("1")
    out, i = [], 1
    while i < n:
        if not (sym[i - 1] == "J" and sym[i] == "K"):
            i += 1
            continue
        nominal, levels = i, []
        while nominal + bit // 2 < n:
            s = sym[nominal + bit // 2]
            if s == "0":
                break
            levels.append(s)
            nxt = nominal + bit
            for j in range(nxt - bit // 3, min(nxt + bit // 3, n)):
                if sym[j] != sym[j - 1] and sym[j] in "JK" and sym[j - 1] in "JK":
                    nxt = j
                    break
            nominal = nxt
        se0 = 0
        while nominal + se0 < n and sym[nominal + se0] == "0":
            se0 += 1
        raw, prev = [], "J"
        for s in levels:
            raw.append(1 if s == prev else 0)
            prev = s
        if raw[:8] != [0, 0, 0, 0, 0, 0, 0, 1]:
            i = nominal + 1
            continue
        bits, ones, stuff_ok, k = [], 0, True, 8
        ones = 1                                     # SYNC ends with a 1
        while k < len(raw):
            b = raw[k]
            k += 1
            bits.append(b)
            ones = ones + 1 if b else 0
            if ones == 6:
                if k < len(raw):
                    stuff_ok &= raw[k] == 0
                    k += 1
                ones = 0
        pid = sum(b << j for j, b in enumerate(bits[:4]))
        pid_ok = len(bits) >= 8 and all(bits[j] != bits[j + 4] for j in range(4))
        pkt = dict(pid=pid, name=USB_PIDS.get(pid, "?"), pid_ok=pid_ok, stuff_ok=stuff_ok,
                   eop_bits=round(se0 / bit, 2), crc_ok=None)
        body = bits[8:]
        if pkt["name"] in ("OUT", "IN", "SETUP", "SOF") and len(body) == 16:
            pkt["addr"] = sum(b << j for j, b in enumerate(body[:7]))
            pkt["endp"] = sum(b << j for j, b in enumerate(body[7:11]))
            pkt["crc_ok"] = usb_residual_ok(body, 5)
        elif pkt["name"] in ("DATA0", "DATA1") and len(body) >= 16 and len(body) % 8 == 0:
            pkt["data"] = bytes(sum(b << j for j, b in enumerate(body[k:k + 8]))
                                for k in range(0, len(body) - 16, 8))
            pkt["crc_ok"] = usb_residual_ok(body, 16)
        out.append(pkt)
        i = nominal + se0 + 1
    return out


# ---------------- 10BASE-T (IEEE 802.3 clause 14), logic level ----------------
def eth_decode(tp, tn, bit=6):
    """Decode 10BASE-T frames from TD+ / TD- traces (one sample per clock). Manchester per
    802.3 (a 1 is low-to-high at mid-bit): locks on the first mid-bit edge, samples the second
    half of every bit, resyncs on mid-bit edges, stops when the transitions stop. Returns dicts:
    frame (bytes after the SFD, FCS included), fcs_ok (zlib CRC-32), preamble_ok, tp_idl_bits
    (how long the line stays positive after the last bit cell, in bit times), plus `pulses`: (start, width) of
    isolated positive pulses (link pulses)."""
    import zlib
    n = len(tp)
    diff = [1 if (tp[i] and not tn[i]) else -1 if (tn[i] and not tp[i]) else 0 for i in range(n)]
    frames, pulses, i = [], [], 0
    while i < n:
        if diff[i] != 1:
            i += 1
            continue
        j = i
        while j < n and diff[j] == 1:
            j += 1
        if j < n and diff[j] == 0 and (j - i) <= bit + 1 and (i == 0 or diff[i - 1] == 0):
            if not any(diff[j:j + 2 * bit]):                 # isolated: a link pulse
                pulses.append((i, j - i))
                i = j
                continue
        # a frame: find the first mid-bit rising edge (low -> high) from the start of activity
        start = i
        while start > 0 and diff[start - 1] != 0:
            start -= 1
        e = next((k for k in range(start + 1, n) if diff[k - 1] == -1 and diff[k] == 1), None)
        if e is None:
            break
        bits, centre = [], e
        while centre + bit // 2 < n:
            bits.append(1 if diff[centre + 1] == 1 else 0)
            nxt = centre + bit
            found = False
            for k in range(nxt - 1, min(nxt + 2, n)):
                if diff[k] != diff[k - 1] and diff[k] != 0 and diff[k - 1] != 0:
                    nxt, found = k, True
                    break
            if not found:
                break
            centre = nxt
        cell_end = centre + bit // 2                          # end of the last bit cell
        pos = cell_end
        while pos < n and diff[pos] == 1:                      # TP_IDL: positive after it
            pos += 1
        s = "".join(map(str, bits))
        k = s.find("10101011")                                # SFD 0xD5, LSB first
        fr = dict(preamble_ok=k >= 56 and s[:k] == ("10" * 40)[:k], frame=b"", fcs_ok=False,
                  tp_idl_bits=round((pos - cell_end) / bit, 2), last_bit=bits[-1] if bits else None)
        if k >= 0:
            body = s[k + 8:]
            fr["frame"] = bytes(int(body[m:m + 8][::-1], 2) for m in range(0, len(body) - 7, 8))
            f = fr["frame"]
            fr["fcs_ok"] = len(f) > 4 and zlib.crc32(f[:-4]) == int.from_bytes(f[-4:], "little")
        frames.append(fr)
        i = max(pos + 1, i + 1)
    return frames, pulses
