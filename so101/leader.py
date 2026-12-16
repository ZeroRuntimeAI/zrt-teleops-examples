"""
Leader host -- run this on the machine holding the leader arm.

    python leader.py

`leader` is an ordinary lerobot Teleoperator, unmodified.
`SO101LeaderAdapter` wraps it and owns the network session.

Arms once your arm is within ALIGN of the follower's pose. Control lost to a
network drop is taken back the same way; an e-stopped robot ends the script.
Ctrl-c releases the deadman -- the far arm holds position, it does not fall.

Needs ZERORUNTIME_AUTH_TOKEN, ZERORUNTIME_MEETING_ID, ZERORUNTIME_LEADER_ID,
ZERORUNTIME_LEADER_PORT -- see .env.example.

SETTINGS -- edit the block below the imports:

    ALIGN           refuse to arm until the arms match within this
    ALIGN_TIMEOUT_S how long to wait for that before giving up
    SYNC_BUFFER_MS  how long to hold a frame for joint interpolation
"""

import math
import sys
import time

from lerobot.teleoperators.so_leader import SO101Leader, SO101LeaderConfig

from zeroruntime.teleops import NotAligned
from zeroruntime.teleops.adapters.lerobot import SO101LeaderAdapter

from config import (CONTROL_HZ, MEETING_ID, TOKEN, calibration_id, device,
                    explain)

# ── Settings ───────────────────────────────────────────────────────────────

#: Don't arm until the two arms are this close. None arms immediately,
#: and the follower then travels to the leader's pose at full slew.
ALIGN = 15

#: Bounded, or a gate that never opens reads as a hang.
ALIGN_TIMEOUT_S = 120.0

#: Hold each frame this long so the joints can be interpolated to its
#: capture instant. 0 for a joints-only console.
SYNC_BUFFER_MS = 120.0

# ───────────────────────────────────────────────────────────────────────────

#: The runtime says the robot is e-stopped; this says what to do.
ESTOPPED = ("leaving: clear the e-stop on the robot (restart follower.py), "
            "then run this again")


def _progress():
    """Show alignment. Polled ten times a second; print about one of those."""
    last = 0.0

    def on_status(aligned, delta, seconds_left):
        nonlocal last
        now = time.monotonic()
        if now - last < 1.0:
            return
        last = now
        if not delta:
            print("  waiting for the follower's pose")
        elif aligned:
            print(f"  holding steady... {seconds_left:.1f}s")
        else:
            worst = max(delta, key=lambda j: abs(delta[j]))
            print(f"  off by {delta[worst]:+.1f} on {worst}")

    return on_status


def arm(remote) -> bool:
    """Hold the deadman, through the ALIGN gate if one is set."""
    if ALIGN is None:
        remote.hold_deadman(True)
        return True
    print(f"move your arm to within {ALIGN} of the follower's and hold it there")
    # Arming is a HOLD, not a keypress: the leader is backdrivable, so
    # releasing it to press a key drops the arm.
    try:
        remote.arm_when_aligned(timeout=ALIGN_TIMEOUT_S, on_status=_progress())
        return True
    except NotAligned as e:
        print(f"never armed: {e}")
        return False


def refused(remote):
    """What to exit with when control is refused."""
    why = remote.denied_reason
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


def report_alignment(remote) -> None:
    """After any stop -- a drop, the watchdog, an e-stop -- the far arm waits
    for yours to come back within ALIGN before it follows again."""
    waiting = False

    @remote.on_align_required
    def _(delta):
        nonlocal waiting
        worst = max(delta, default=None, key=lambda j: (
            math.inf if math.isnan(delta[j]) else abs(delta[j])))
        # Every resume asks, already aligned or not; only an arm that is off
        # (and a robot that is not e-stopped) is worth a line.
        waiting = (worst is not None and remote.robot_safe_state != "estopped"
                   and not abs(delta[worst]) <= ALIGN)
        if waiting:
            print(f"the far arm stopped: move yours back to it "
                  f"({worst} is off by {delta[worst]:+.1f}, ALIGN {ALIGN})")

    @remote.on_aligned
    def _():
        nonlocal waiting
        if waiting:
            waiting = False
            print("back within ALIGN: the far arm follows again")


def take_back(remote, reason: str) -> None:
    """Control was lost (the SDK has printed why): the room was down past its
    10 s grace, or the robot dropped our lease. Claim it again and re-arm
    through the same ALIGN gate."""
    if remote.robot_safe_state == "estopped":
        sys.exit(ESTOPPED)
    if reason == "reassigned":
        sys.exit("control was handed to another operator")
    print("taking control back")
    while not remote.claim_control():
        if remote.denied_reason == "estopped":
            sys.exit(ESTOPPED)
        print("  no lease yet -- is follower.py still running? retrying")
    while not arm(remote):
        pass
    print("armed again. the far arm is tracking your leader.")


def main() -> None:
    port = device("ZERORUNTIME_LEADER_PORT",
                  "the serial port of the leader arm; "
                  "`lerobot-find-port` finds it")
    leader = SO101Leader(
        SO101LeaderConfig(id=calibration_id("ZERORUNTIME_LEADER_ID", leader=True),
                          port=port)
    )

    remote = SO101LeaderAdapter(
        MEETING_ID,
        teleop=leader,
        token=TOKEN,
        max_misalignment=ALIGN,
        sync_buffer_ms=SYNC_BUFFER_MS,
        control_hz=CONTROL_HZ,
    )

    try:
        leader.connect()          # local arm; the SDK doesn't own this bus
    except Exception as exc:
        raise explain(exc) or exc
    remote.start()                # join the room
    print(f"joined {MEETING_ID}, asking the follower for control")

    try:
        if not remote.claim_control():
            sys.exit(refused(remote))
        print(f"control granted, schema {remote.schema}")
        if not arm(remote):
            sys.exit(1)
        print("armed. the far arm is now tracking your leader. ctrl-c to stop.")

        if ALIGN is not None:
            report_alignment(remote)
        lost = []                 # registered after arming: startup refusals exit above
        remote.on_control_denied(lost.append)

        for _ in remote.ticks(hz=CONTROL_HZ):
            if lost:
                take_back(remote, lost[-1])
                lost.clear()      # refusals met while taking it back
            remote.observation()  # synced joints + pixels; arms the echo too

    except KeyboardInterrupt:
        pass
    finally:
        remote.stop()             # releases control; the far arm holds position
        leader.disconnect()


if __name__ == "__main__":
    main()
