"""
SPDX-License-Identifier: Apache-2.0
Copyright (c) 2026 Tessera authors

LibreLane plugin: fill 5 nm same-net notches between stacked via pads after detailed
routing (see odb_via_notch.py for the cause and the rule it fixes).

LibreLane imports any librelane_plugin_* module from the directory it runs in. The "meta"
block in src/config.json runs the step right after OpenROAD.DetailedRouting.
"""
import os
from decimal import Decimal

from librelane.config import Variable
from librelane.steps import Step
from librelane.steps.odb import OdbpyStep

HERE = os.path.dirname(os.path.abspath(__file__))


@Step.factory.register()
class FixViaNotches(OdbpyStep):
    id = "Project.FixViaNotches"
    name = "Fill Same-Net Via Pad Notches"

    config_vars = [
        Variable("VIA_NOTCH_LAYERS", str, "Comma-separated routing layers to check for same-net notches.", default="Metal2,Metal3"),
        Variable("VIA_NOTCH_MAX_STEP", Decimal, "Largest edge offset between touching same-net shapes treated as a notch.", units="µm", default=Decimal("0.02")),
        Variable("VIA_NOTCH_MAX_SHORT", Decimal, "Longest shape (along the stacking direction) that may be squared off, so long wires are never widened.", units="µm", default=Decimal("0.6")),
    ]

    def get_script_path(self):
        return os.path.join(HERE, "odb_via_notch.py")

    def get_command(self):
        return super().get_command() + [
            "--layers", self.config["VIA_NOTCH_LAYERS"],
            "--max-step", str(self.config["VIA_NOTCH_MAX_STEP"]),
            "--max-short", str(self.config["VIA_NOTCH_MAX_SHORT"]),
        ]
