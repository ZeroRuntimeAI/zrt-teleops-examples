#!/usr/bin/env python3
"""
The operator side of a session, with no operator.

    python leader.py

`FakeLeader` is the SDK's in-process controller: `set_joints()` sits where a
leader arm, a VR headset or a policy would. Everything else is real -- it
joins the room, claims control, and receives the robot's video and joints.

Start `follower.py` first, same ZERORUNTIME_MEETING_ID. This sweeps one joint;
watch the follower follow it. Control lost to a network drop is taken back;
an e-stopped robot ends the script.

Ctrl-c releases the deadman: the far side's watchdog runs out and the arm
holds where it is. It does not fall.

SETTINGS -- edit the block below the imports:

    SWEEP          how far the demo sweep moves, either side of zero
    SWEEP_HZ       how fast it sweeps
    SYNC_BUFFER_MS how long to hold a frame for joint interpolation

Needs ZERORUNTIME_AUTH_TOKEN and ZERORUNTIME_MEETING_ID -- see .env.example.
"""

import math
import sys
import time

from zeroruntime.teleops.adapters.fake import FakeLeader

from config import CONTROL_HZ, MEETING_ID, TOKEN

# ── Settings ───────────────────────────────────────────────────────────────

#: Amplitude of the demo sweep, in the units the follower declares.
SWEEP = 60.0

#: Sweep rate, in radians of phase per second.
SWEEP_HZ = 0.5

#: Hold each frame this long so the joints can be interpolated to its
#: capture instant. 0 for a joints-only console.
SYNC_BUFFER_MS = 120.0

# ───────────────────────────────────────────────────────────────────────────


#: The runtime says the robot is e-stopped; this says what to do.
ESTOPPED = ("leaving: clear the e-stop on the robot (restart follower.py), "
            "then run this again")


def refused(leader):
    """What to exit with when control is refused."""
    why = leader.denied_reason
    if why == "estopped":
        return ESTOPPED
    if why == "held":
        return ("no control: another leader holds it. If a previous leader "
                "crashed, restart follower.py.")
    if why and why.startswith("e2ee"):
        return f"no control ({why}): set the same ZERORUNTIME_E2EE_KEY on both machines"
    if why:
        return f"no control: refused ({why})"
    return (f"no control: no follower answered in {MEETING_ID}. Start follower.py\n"
            "  first, with the same room id (and ZERORUNTIME_E2EE_KEY, if set).")


def take_back(leader, reason: str) -> None:
    """Control was lost (the SDK has printed why): the room was down past its
    10 s grace, or the robot dropped our lease. Claim it again."""
    if leader.robot_safe_state == "estopped":
        sys.exit(ESTOPPED)
    if reason == "reassigned":
        sys.exit("control was handed to another operator")
    print("taking control back")
    while not leader.claim_control(timeout_s=10):
        if leader.denied_reason == "estopped":
            sys.exit(ESTOPPED)
        print("  no lease yet -- is follower.py still running? retrying")
    leader.hold_deadman(True)
    print("armed again.")


def main() -> None:
    leader = FakeLeader(
        meeting_id=MEETING_ID,
        token=TOKEN,
        publish_hz=CONTROL_HZ,
        sync_buffer_ms=SYNC_BUFFER_MS)

    leader.start()
    print(f"joined {MEETING_ID}, asking the robot for control")
    try:
        if not leader.claim_control(timeout_s=10):
            sys.exit(refused(leader))
        print(f"control granted, schema {leader.schema}")

        leader.hold_deadman(True)
        print("armed. ctrl-c to stop.")
        lost = []                 # registered after arming: startup refusals exit above
        leader.on_control_denied(lost.append)
        started = time.monotonic()

        for i in leader.ticks(hz=CONTROL_HZ):
            if lost:
                take_back(leader, lost[-1])
                lost.clear()      # refusals met while taking it back
            # Also stamps the next command with this observation's id, so
            # the robot records which picture caused which move.
            obs = leader.observation()

            if i % CONTROL_HZ == 0:
                joints = ", ".join(f"{n}:{v:6.2f}"
                                   for n, v in sorted(obs.joints.items()))
                print(f"tick {i:5d}  joints={{{joints}}}  "
                      f"cameras={list(obs.images)}  sent={leader.commands_sent}")

            # Stands in for an input device.
            leader.set_joints(shoulder_pan=SWEEP * math.sin(
                (time.monotonic() - started) * SWEEP_HZ))
    except KeyboardInterrupt:
        pass
    finally:
        leader.hold_deadman(False)
        leader.stop()


if __name__ == "__main__":
    main()
