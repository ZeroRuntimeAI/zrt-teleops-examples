#!/usr/bin/env python3
"""
The robot side of a session, with no robot -- but with your real cameras.

    python follower.py

`FakeFollower` is the SDK's in-process arm: six joints that lag toward
whatever they are commanded. Everything else is real, including the video:
the SDK opens this machine's cameras and publishes them.

Start this first, then `leader.py` in another terminal, same
ZERORUNTIME_MEETING_ID.

Needs ZERORUNTIME_AUTH_TOKEN and ZERORUNTIME_MEETING_ID (see .env.example).
ZERORUNTIME_CAMERAS picks the cameras, or `none` for joints only; unset, it
is every camera attached.

SETTINGS -- edit the block below the imports:

    WIDTH, HEIGHT  what each camera is asked for
    MAX_SPEED      speed limit, units per second
"""

from zeroruntime.teleops import CameraConfig, SafeState, SafetyConfig
from zeroruntime.teleops.adapters.fake import FakeFollower

from config import CONTROL_HZ, FPS, MEETING_ID, TOKEN

# ── Settings ───────────────────────────────────────────────────────────────

#: What each camera is asked for. It gives the nearest thing it can.
WIDTH, HEIGHT = 640, 480

#: Top joint speed, in units per second -- a speed limit.
MAX_SPEED = 60.0

# ───────────────────────────────────────────────────────────────────────────



#: Why the robot let go of control, in words.
RELEASED = {"released": "", "holder_left": " (the leader left)",
            "reassigned": " (handed to another leader)",
            "transport:reconnecting": " (this robot's room was down past the 10 s grace)"}


def main() -> None:
    follower = FakeFollower(
        meeting_id=MEETING_ID,
        token=TOKEN,
        safety=SafetyConfig(slew=MAX_SPEED / CONTROL_HZ, watchdog_timeout_s=0.5),
        control_hz=CONTROL_HZ,
        observation_hz=10)
    follower.camera_defaults = CameraConfig("", WIDTH, HEIGHT, FPS)

    @follower.on_ready
    def _(desc):
        print(f"robot ready in {MEETING_ID}: {desc.robot_id}")
        print(f"  joints  {desc.flat_names()}")
        print(f"  {follower.camera_choice}")

    @follower.on_safe_state
    def _(state, reason):
        if state is SafeState.ESTOPPED:   # the runtime prints the e-stop itself
            print("  to clear the e-stop, restart follower.py")
        else:
            print(f"  state: {state.value}" + (f" ({reason.value})" if reason else ""))

    @follower.on_control_granted
    def _(lease, holder):
        print(f"  control granted to {holder}")

    @follower.on_control_released
    def _(lease, why):
        if why != "estop":        # the runtime says that one
            print("  control released" + RELEASED.get(why, f" ({why})"))

    last, fresh = None, 0

    @follower.on_applied
    def _(action):
        nonlocal last, fresh
        # A held command re-applies every tick; only a new id is new intent.
        if action.command_id != last:
            last, fresh = action.command_id, fresh + 1
            if fresh % CONTROL_HZ == 0:
                print(f"  applied {action.command_id} <- observation "
                      f"{action.observation_id}")

    follower.run(hz=CONTROL_HZ)      # start(), loop, stop() -- ctrl-c is handled


if __name__ == "__main__":
    main()
