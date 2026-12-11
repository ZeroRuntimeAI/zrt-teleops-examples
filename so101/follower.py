"""
Follower host -- run this on the machine holding the follower arm.

    python follower.py

`arm` is an ordinary lerobot Robot, unmodified. `SO101FollowerAdapter` wraps
it and owns the network session: joining the room, publishing joints and
video, and clamping incoming actions before applying them.

Nothing here touches the servo bus -- lerobot stays the only owner.

Every attached camera is published. Name them with CAMERA_LABELS below --
a policy looks its cameras up by name.

Needs ZERORUNTIME_AUTH_TOKEN, ZERORUNTIME_MEETING_ID, ZERORUNTIME_FOLLOWER_ID,
ZERORUNTIME_FOLLOWER_PORT -- see .env.example.

SETTINGS -- edit the block below the imports:

    CAMERA_LABELS      what to call the cameras that are found
    WIDTH, HEIGHT      what each camera is asked for
    FOURCC             camera pixel format
    WATCHDOG_TIMEOUT_S how long silence may last before the arm holds

The speed limit is ZERORUNTIME_MAX_SPEED in .env, because it is the one number
that changes per run rather than per rig.
"""

import os
import sys
import time

from lerobot.cameras.opencv import OpenCVCameraConfig
from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig

from zeroruntime.teleops import (FailsafeAction, SafeState, SafetyConfig,
                                 available_cameras)
from zeroruntime.teleops.adapters.lerobot import SO101FollowerAdapter

from config import (CONTROL_HZ, FPS, MAX_SPEED, MEETING_ID, SLEW, TOKEN, calibration_id,
                    device, explain)


def works(handle) -> bool:
    """Does this handle actually deliver a picture?

    `available_cameras()` lists every V4L2 capture node, which on a Pi
    includes the hardware codec and the image pipeline. Neither is a camera.

    Two tries, back to back: some USB cameras fail their first start after
    idle and take one made straight after.
    """
    import cv2
    for _ in range(2):
        cap = (cv2.VideoCapture(handle, cv2.CAP_V4L2)
               if sys.platform.startswith("linux") else cv2.VideoCapture(handle))
        ok = cap.isOpened() and cap.read()[0]
        cap.release()
        if ok:
            return True
    return False


def find_cameras() -> dict:
    """Every attached camera, as `{label: handle}`.

    Named by CAMERA_LABELS in discovery order, falling back to cam0, cam1...
    """
    found = [d for d in available_cameras() if works(_handle(d))]
    return {(CAMERA_LABELS[i] if i < len(CAMERA_LABELS) else f"cam{i}"):
            _handle(d) for i, d in enumerate(found)}


def _handle(d):
    """What to OPEN the camera with: an index on macOS, /dev/videoN on Linux.

    Not `d.path`, the /dev/v4l/by-path symlink: some OpenCV builds refuse to
    open a device by that name ("VIDEOIO(V4L2): ... can't be used to capture
    by name"). So match on the symlink, open what it points at.
    """
    if sys.platform == "darwin":
        return int(d.name)
    return os.path.realpath(d.path)



# ── Settings ───────────────────────────────────────────────────────────────

#: Names for the cameras that are found, in discovery order. A policy looks
#: its cameras up by NAME, so these must match what its checkpoint expects
#: (SmolVLA checkpoints usually want camera1, camera2, ...). Anything beyond
#: this list is named cam2, cam3, ... Empty means cam0, cam1, ... throughout,
#: which is fine for teleoperation, where nothing reads the names.
#:
#: Discovery order follows the device list, NOT which camera is which. Check
#: the mapping printed at startup and reorder if a replug shuffled them.
CAMERA_LABELS: list[str] = []

#: What each camera is asked for.
WIDTH, HEIGHT = 640, 480

#: Camera pixel format. None is auto: MJPG, which two cameras on one USB 2.0
#: bus need (raw YUYV is ~18 MB/s each), and raw YUYV only for a camera
#: without MJPG. "MJPG" or "YUYV" forces one.
FOURCC = None

#: Silence for this long and the arm holds where it is.
WATCHDOG_TIMEOUT_S = 0.5


# ───────────────────────────────────────────────────────────────────────────



#: Why the robot let go of control, in words.
RELEASED = {"released": "", "holder_left": " (the leader left)",
            "reassigned": " (handed to another leader)",
            "transport:reconnecting": " (this robot's room was down past the 10 s grace)"}


def main() -> None:
    # Opens each device briefly, to keep only real cameras.
    cameras = find_cameras()

    port = device("ZERORUNTIME_FOLLOWER_PORT",
                  "the serial port of the follower arm; "
                  "`lerobot-find-port` finds it")
    arm = SO101Follower(
        SO101FollowerConfig(
            id=calibration_id("ZERORUNTIME_FOLLOWER_ID", leader=False),
            port=port,
            cameras={
                name: OpenCVCameraConfig(index_or_path=handle, fps=FPS,
                                         width=WIDTH, height=HEIGHT,
                                         fourcc=FOURCC)
                for name, handle in cameras.items()
            },
        )
    )

    # Slew, watchdog and e-stop sit inside the control loop -- tick() is the
    # only path to the motors, so there is no wrapper to forget.
    follower = SO101FollowerAdapter(
        MEETING_ID,
        robot=arm,
        token=TOKEN,
        control_hz=CONTROL_HZ,
        safety=SafetyConfig(
            # From ZERORUNTIME_MAX_SPEED. Re-derive on your own arm: too low
            # limits the operator's motion, too high lets a bad reading through.
            slew=SLEW,
            watchdog_timeout_s=WATCHDOG_TIMEOUT_S,
            # HOLD, not TORQUE_OFF: cutting torque drops a loaded arm.
            on_starvation=FailsafeAction.HOLD,
        ),
        # True records each take-control session to the cloud (billed).
        # End-to-end encryption (ZERORUNTIME_E2EE_KEY) turns it off, with a
        # warning.
        cloud_recording=False,
        video_codec=os.getenv("ZERORUNTIME_VIDEO_CODEC") or "vp8",
    )

    @follower.on_ready
    def _(desc):
        print(f"robot ready in {MEETING_ID}, waiting for a leader")

    @follower.on_safe_state
    def _(state, reason):
        if state is SafeState.ESTOPPED:   # the runtime prints the e-stop itself
            print("  to clear the e-stop, restart follower.py")
        else:
            print(f"  safety: {state.value}" + (f" ({reason.value})" if reason else ""))

    @follower.on_control_granted
    def _(lease, holder):
        print(f"  control granted to {holder}")

    @follower.on_control_released
    def _(lease, why):
        if why != "estop":        # the runtime says that one
            print("  control released" + RELEASED.get(why, f" ({why})"))

    rejected = {}

    @follower.on_rejected
    def _(seq, why):
        # Reordered and repeated commands are harmless: the newer one already
        # won. Anything else (late commands, say) can come every tick, so at
        # most one line per reason every 5 s; the stats count them all.
        now = time.monotonic()
        if why not in ("reorder", "duplicate") and now - rejected.get(why, 0) > 5:
            rejected[why] = now
            print(f"  rejected seq={seq}: {why}")

    @follower.on_recording_state
    def _(state, detail):
        print(f"  cloud recording: {state}" + (f" ({detail})" if detail else ""))

    @follower.on_episode
    def _(action, eid, extra):
        print(f"  episode {eid} {'started' if action == 'start' else 'ended'}")

    print(f"robot {follower.robot_id}")
    print(f"  joints  {follower.joints}")
    for label, handle in cameras.items():
        print(f"  camera  {label:<16} {str(handle).split('/')[-1][:44]}")
    if not cameras:
        print("  cameras [] (none attached)")
    print(f"  rates   control {CONTROL_HZ} Hz, cameras {FPS} fps, "
          f"max speed {MAX_SPEED:.0f} units/s")

    try:
        follower.run(hz=CONTROL_HZ)      # start(), loop, stop() -- ctrl-c is handled
    except Exception as exc:
        raise explain(exc) or exc


if __name__ == "__main__":
    main()
