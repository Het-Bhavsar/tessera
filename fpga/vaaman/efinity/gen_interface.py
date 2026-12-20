# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Builds the Interface Designer file (tessera_vaaman.peri.xml) from ../pins.csv with Efinity's
Python API, so the pin plan lives in one reviewable table instead of in the GUI.

Run (Linux), from this folder:
    source <efinity>/bin/setup.sh
    python3 gen_interface.py            # 60 MHz chip clock (the ASIC's)
    python3 gen_interface.py --mhz 48   # 48 MHz: closes timing today (Efinity Fmax ~52-53 MHz on
                                        # 2f36246); USB still exact (4 clocks per 12 Mbit/s bit),
                                        # 10BASE-T needs 60. Also rewrites tessera_vaaman.sdc.

Calls used (Efinity Python API user guide): DesignAPI, create, create_input_gpio,
create_output_gpio, create_inout_gpio, create_pll_input_clock_gpio, create_block("PLL"),
set_property, assign_resource, generate, save.
Evidence level: written from the API guide; NOT yet run (Efinity is not available in CI).
If a property name is rejected by your Efinity version, set the same thing in the
Interface Designer GUI: the table in ../README.md lists every pin and setting.
"""

import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLL = dict(REFCLK_SOURCE="EXTERNAL", REFCLK_FREQ="10.0",     # board oscillator on GPIOR_188
           M="96", N="1", O="1", CLKOUT0_DIV="16",            # 10 MHz x 96 = 960 MHz VCO, / 16 = 60 MHz
           CLKOUT0_PIN="clk", LOCKED_PIN="pll_locked")
DIV_FOR_MHZ = {60: "16", 48: "20"}                            # same 960 MHz VCO, only the divider changes
PLL_RESOURCE = "PLL_BR2"                                      # as in Vicharak's demos
IOSTD = "3.3_V_LVTTL_/_LVCMOS"


def rows():
    with open(os.path.join(HERE, "..", "pins.csv")) as f:
        return list(csv.DictReader(line for line in f if not line.startswith("#")))


def write_sdc(mhz):
    path = os.path.join(HERE, "tessera_vaaman.sdc")
    with open(path) as f:
        text = f.read()
    text = re.sub(r"create_clock -period [0-9.]+", f"create_clock -period {1000.0 / mhz:.3f}", text)
    text = re.sub(r"one [0-9]+ MHz clock", f"one {mhz} MHz clock", text)
    with open(path, "w") as f:
        f.write(text)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--mhz", type=int, default=60, choices=sorted(DIV_FOR_MHZ))
    mhz = ap.parse_args().mhz
    PLL["CLKOUT0_DIV"] = DIV_FOR_MHZ[mhz]
    write_sdc(mhz)
    sys.path.append(os.path.join(os.environ["EFXPT_HOME"], "bin"))
    from api_service.design import DesignAPI   # noqa: E402  (Efinity's own module)

    d = DesignAPI(is_verbose=True)
    d.create("tessera_vaaman", "T120F324", HERE)

    pins = rows()
    buses = {}
    for r in pins:
        m = re.match(r"(\w+)\[(\d+)\]$", r["signal"])
        if m:
            buses.setdefault(m.group(1), (r["mode"], []))[1].append(int(m.group(2)))

    for name, (mode, bits) in buses.items():
        msb, lsb = max(bits), min(bits)
        if mode == "input":
            d.create_input_gpio(name, msb, lsb)
            d.set_property(name, "IN_PIN", name)
        elif mode == "output":
            d.create_output_gpio(name, msb, lsb)
            d.set_property(name, "OUT_PIN", name)
        else:                                       # inout: core sees uio_in / uio_out / uio_oe
            d.create_inout_gpio(name, msb, lsb)
            d.set_property(name, "IN_PIN", name + "_in")
            d.set_property(name, "OUT_PIN", name + "_out")
            d.set_property(name, "OE_PIN", name + "_oe")
        d.set_property(name, "IO_STANDARD", IOSTD)

    d.create_input_gpio("rst_n_pin")
    d.set_property("rst_n_pin", "IO_STANDARD", IOSTD)
    d.create_pll_input_clock_gpio("clk_ref")

    for r in pins:
        d.assign_resource(r["signal"], r["resource"], "GPIO")
        if r["pull"] == "weak_pullup" and r["mode"] == "input" and "[" not in r["signal"]:
            d.set_property(r["signal"], "PULL_OPTION", "WEAK_PULLUP")
    d.set_property("uio", "PULL_OPTION", "WEAK_PULLUP")   # bus-wide: open-drain buses (I2C, 1-Wire, CAN)

    d.create_block("pll_sys", "PLL")
    for k, v in PLL.items():
        d.set_property("pll_sys", k, v, "PLL")
    d.assign_resource("pll_sys", PLL_RESOURCE, "PLL")

    d.generate(enable_bitstream=False)
    d.save()
    print("wrote", os.path.join(HERE, "tessera_vaaman.peri.xml"))


if __name__ == "__main__":
    main()
