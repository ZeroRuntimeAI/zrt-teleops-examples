#!/usr/bin/env python3
"""
Follower host -- run this on the machine holding the arm.

    python follower.py

`arm` is an ordinary lerobot Robot, unmodified. `SO101FollowerAdapter` wraps
it and owns the network session: joining the room, publishing joints and
video, and clamping incoming actions before applying them.

Nothing here touches the servo bus -- lerobot stays the only owner. And
nothing here knows a policy is driving: this is the same follower a human
operator talks to, which is the point.

Every attached camera is published. Name them with CAMERA_LABELS below --
the policy looks its cameras up by name, so these must match its checkpoint.

Needs ZERORUNTIME_AUTH_TOKEN, ZERORUNTIME_MEETING_ID, ZERORUNTIME_FOLLOWER_ID,
ZERORUNTIME_FOLLOWER_PORT -- see .env.example.

SETTINGS -- edit the block below the imports:

    CAMERA_LABELS      what to call the cameras that are found
    MAX_SPEED          speed limit, units per second
    WIDTH, HEIGHT      what each camera is asked for
    FOURCC             camera pixel format
    WATCHDOG_TIMEOUT_S how long silence may last before the arm holds
"""

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from lerobot.cameras.opencv import OpenCVCameraConfig
from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig

from zeroruntime.teleops import (FailsafeAction, SafeState, SafetyConfig,
                                 TeleopError, available_cameras)
from zeroruntime.teleops.adapters.lerobot import SO101FollowerAdapter

HERE = Path(__file__).resolve().parent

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

#: Top joint speed, in units per second -- a speed limit. Use 60 for a first
#: run with an unfamiliar policy.
MAX_SPEED = 360.0

#: What each camera is asked for.
WIDTH, HEIGHT = 640, 480

#: Camera pixel format. None is auto: MJPG, which two cameras on one USB 2.0
#: bus need (raw YUYV is ~18 MB/s each), and raw YUYV only for a camera
#: without MJPG. "MJPG" or "YUYV" forces one.
FOURCC = None

#: Silence for this long and the arm holds where it is.
WATCHDOG_TIMEOUT_S = 0.5


# ───────────────────────────────────────────────────────────────────────────

# From THIS directory, not the working directory -- a bare load_dotenv()
# searches upward from wherever you happened to run the script.
load_dotenv(HERE / ".env")

#: Where `lerobot-calibrate` writes. Several layouts exist across versions.
CALIBRATION = Path(os.getenv("HF_LEROBOT_CALIBRATION",
                             Path.home() / ".cache" / "huggingface"
                             / "lerobot" / "calibration"))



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


def _handle(d):
    """What to OPEN the camera with: an index on macOS, /dev/videoN on Linux.

    Not `d.path`, the /dev/v4l/by-path symlink: some OpenCV builds refuse to
    open a device by that name ("VIDEOIO(V4L2): ... can't be used to capture
    by name"). So match on the symlink, open what it points at.
    """
    if sys.platform == "darwin":
        return int(d.name)
    return os.path.realpath(d.path)


def find_cameras() -> dict:
    """Every attached camera, as `{label: handle}`.

    Named by CAMERA_LABELS in discovery order, falling back to cam0, cam1...
    """
    found = [d for d in available_cameras() if works(_handle(d))]
    return {(CAMERA_LABELS[i] if i < len(CAMERA_LABELS) else f"cam{i}"):
            _handle(d) for i, d in enumerate(found)}


def fix() -> str:
    """Tell the reader what to do, based on whether .env exists yet."""
    if (HERE / ".env").exists():
        return "  fill it in: inference/.env"
    return "  cp inference/.env.example inference/.env    then edit it"


def need(name: str, what: str) -> str:
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"set {name} -- {what}\n" + fix())
    return value


def device(name: str, what: str) -> str:
    """A variable naming a device node that has to exist. Checked here so an
    unplugged cable reads as one line, not a driver stack trace."""
    path = need(name, what)
    if not Path(path).exists():
        raise SystemExit(
            f"{name} points at\n    {path}\n"
            f"  which is not there. It is unplugged, or it was renumbered --\n"
            f"  {'/dev/cu.usbmodem*' if sys.platform == 'darwin' else '/dev/ttyACM*'}"
            f" follows enumeration order and can change after\n"
            f"  a replug. `lerobot-find-port` identifies the right one.")
    return path


def calibration_id(name: str) -> str:
    """A lerobot calibration id -- the name of a file `lerobot-calibrate`
    wrote. A wrong one just starts calibrating again, so list what is here."""
    value = os.getenv(name)
    if value:
        return value
    found = sorted({p.stem for pattern in ("*/*.json", "*.json")
                    for p in (CALIBRATION / "robots").glob(pattern)})
    have = (f"calibrated on this machine: {', '.join(found)}" if found else
            f"nothing calibrated yet under {CALIBRATION / 'robots'} -- "
            f"run `lerobot-calibrate`")
    raise SystemExit(f"set {name} -- the lerobot calibration id of the arm\n"
                     f"  {have}\n" + fix())


def explain(exc: Exception) -> SystemExit | None:
    """Exit cleanly on an SDK error, whose message is already a sentence.
    Anything else keeps its traceback -- that one is a real bug."""
    if not isinstance(exc, TeleopError):
        return None
    note = ""
    if "Missing motor IDs" in str(exc):
        # lerobot reports which ids are missing, not why all are.
        note = ("\n\nEvery servo is missing, not just some. USB powers the "
                "adapter board but\nNOT the motors. Check the motor supply "
                "first, then the cable to servo 1.")
    return SystemExit(f"{exc}{note}")


TOKEN = need("ZERORUNTIME_AUTH_TOKEN", "your access token")
MEETING_ID = need("ZERORUNTIME_MEETING_ID", "the room the policy will join")
#: Control loop rate, and the camera frame rate. The policy sends at its own
#: rate; the follower moves toward its newest target CONTROL_HZ times a second.
CONTROL_HZ = int(os.getenv("ZERORUNTIME_CONTROL_HZ", "200"))
FPS = int(os.getenv("ZERORUNTIME_FPS", "30"))
SLEW = MAX_SPEED / CONTROL_HZ



#: Why the robot let go of control, in words.
RELEASED = {"released": "", "holder_left": " (the leader left)",
            "reassigned": " (handed to another leader)",
            "transport:reconnecting": " (this robot's room was down past the 10 s grace)"}


def main() -> None:
    # Opens each device briefly, to keep only real cameras.
    cameras = find_cameras()

    arm = SO101Follower(
        SO101FollowerConfig(
            id=calibration_id("ZERORUNTIME_FOLLOWER_ID"),
            port=device("ZERORUNTIME_FOLLOWER_PORT",
                        "the serial port of the arm; `lerobot-find-port` "
                        "finds it"),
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
            slew=SLEW,
            watchdog_timeout_s=WATCHDOG_TIMEOUT_S,
            # HOLD, not TORQUE_OFF: cutting torque drops a loaded arm.
            on_starvation=FailsafeAction.HOLD,
        ),
        # True records each take-control session to the cloud (billed).
        # End-to-end encryption (ZERORUNTIME_E2EE_KEY) turns it off, with a
        # warning.
        cloud_recording=False,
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
