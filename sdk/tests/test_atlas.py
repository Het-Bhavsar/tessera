# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The SDK's named line codes against the Line Code Atlas (docs/line-code-atlas.md).

The atlas finds each textbook code by searching for the table that makes the code's waveform
(atlas/classify.py). The SDK's own table list was written by hand. They must agree."""

import csv
import gzip
import os

import pytest

from tessera.regs import LINE_CODES

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
ATLAS = os.path.join(ROOT, "docs", "atlas", "atlas.csv.gz")

SDK_TO_ATLAS = {
    "nrz": "NRZ",
    "nrzi": "NRZ-S (NRZI, 0 = change)",
    "manchester": "Manchester (IEEE 802.3)",
    "thomas": "Manchester (G. E. Thomas)",
    "diffman": "Differential Manchester",
    "bmc": "Biphase-mark (FM, FM1)",
    "fm0": "Biphase-space (FM0)",
    "miller": "Miller (delay code, MFM)",
    "ws2812": "Pulse width 1/3 and 2/3",
    "pwm4": "Pulse width 1/4 and 3/4",
}


@pytest.fixture(scope="module")
def atlas():
    if not os.path.exists(ATLAS):
        pytest.skip("atlas file not in this checkout")
    with gzip.open(ATLAS, "rt") as f:
        return {(int(r["k"]), r["mode"], int(r["table"], 16)): r for r in csv.DictReader(f)}


def test_every_sdk_code_is_the_table_the_atlas_found(atlas):
    assert set(SDK_TO_ATLAS) == set(LINE_CODES)
    for sdk_name, (table, k, toggle) in LINE_CODES.items():
        row = atlas[(k, "toggle" if toggle else "level", table)]
        assert row["name"] == SDK_TO_ATLAS[sdk_name], sdk_name
        assert row["decodable"] == "1"


def test_atlas_size_and_agreement():
    with open(os.path.join(ROOT, "docs", "atlas", "summary.json")) as f:
        import json
        s = json.load(f)
    assert s["codings"] == 2 * (16 + 256 + 4096 + 65536)
    assert s["rtl_runs"] == s["codings"] * 12 * 9
    assert s["rtl_vs_prediction_disagreements"] == 0
    assert sum(s["by_class"].values()) == s["codings"]
