#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Every check in the repo, one after another, with a summary at the end.
#   ./check_all.sh                 # everything that runs on a laptop
#   LOCKSTEP_PROGRAMS=200 ./check_all.sh
#   PDK_ROOT=... ./check_all.sh    # also gate level (slow: hours on a laptop; CI runs it on every layout), if test/gate_level_netlist.v is present
#                                  # (copy it from the gds action's tt_submission artifact)
# Needs: Icarus Verilog 12+ (13 for gate level), Verilator, Yosys, SymbiYosys, a C compiler,
# sigrok-cli, Python 3.9+ with test/requirements.txt and `pip install -e sdk[test]`.
set -u
cd "$(dirname "$0")"
ROOT=$(pwd)
LOG=$ROOT/check_logs
mkdir -p "$LOG"
SUMMARY=()
FAILED=0

step() {   # step <name> <command...>
    local name=$1; shift
    local t0=$SECONDS
    printf '%-44s' "$name"
    if (cd "$ROOT" && eval "$@") > "$LOG/$name.log" 2>&1; then
        echo "pass  ($((SECONDS - t0)) s)"; SUMMARY+=("pass  $name")
    else
        echo "FAIL  ($((SECONDS - t0)) s)  see check_logs/$name.log"; SUMMARY+=("FAIL  $name"); FAILED=1
    fi
}

cocotb_ok() {  # a cocotb run passed only if test/results.xml has no failure (make exits 0 either way)
    python3 -m cocotb_tools.check_results test/results.xml
}

step lint            "verilator --lint-only -Wall src/*.v --top-module tt_um_tessera_het"
step rtl             "cd test && make clean >/dev/null && LOCKSTEP_PROGRAMS=30 make && cd .. && cocotb_ok"
step rtl_flop_memory "cd test && make FLOP=yes && cd .. && cocotb_ok"
step rtl_fpga_form   "cd test && make FPGA=yes && cd .. && cocotb_ok"
step lockstep_long   "cd test && make COCOTB_TEST_MODULES=test_lockstep LOCKSTEP_PROGRAMS=${LOCKSTEP_PROGRAMS:-200} && cd .. && cocotb_ok"
step sdk             "cd sdk && python3 -m pytest tests -q"
step bug_hunt         "hunt/build.sh && python3 hunt/campaign.py \$LOG/hunt.md"
step twin_hunt        "blind/build.sh && cd hunt && PYTHONPATH=../sdk python3 -m pytest test_twin.py test_unknown_wire.py -q && python3 ../fpga/vaaman/parts/twin.py --verilog --report \$LOG/twin.md"
step random_draw      "blind/build.sh && cd blind && PYTHONPATH=../sdk python3 -m pytest test_drawn.py test_usbpd_port.py -q"
step full_scale      "PYTHONPATH=sdk python3 sdk/tests/full_scale_trial.py"
step formal          "cd formal && for p in fifo fifo_eq crc_unit linecoder linedec; do sby -f \$p.sby || exit 1; done"
step fpga_sim        "cd fpga/vaaman/sim && make && python3 -m cocotb_tools.check_results results.xml"
step fpga_fit        "cd fpga/vaaman/synth && yosys -q synth_efinix.ys && python3 check_fit.py"
step fpga_bringup    "python3 fpga/vaaman/bringup/smoke.py --model --jumper --report $LOG/bringup_model.md"
step fpga_capture    "python3 fpga/vaaman/capture/run.py --model --out /tmp/tessera_captures --report $LOG/capture_model.md"
step bridge_native   "cd host/pico2-bridge && cc -Wall -Wextra -Werror -O2 -o /tmp/test_bridge test_bridge.c bridge.c && /tmp/test_bridge"
if [ -n "${PDK_ROOT:-}" ] && [ -f test/gate_level_netlist.v ]; then
    step gate_level  "cd test && make clean >/dev/null && make GATES=yes && cd .. && cocotb_ok"
else
    SUMMARY+=("skip  gate_level (needs PDK_ROOT and test/gate_level_netlist.v)")
fi

echo; printf '%s\n' "${SUMMARY[@]}"
exit $FAILED
