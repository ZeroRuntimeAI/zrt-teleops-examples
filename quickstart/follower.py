#!/usr/bin/env python3
"""
The robot side of a session, with no robot -- but with your real cameras.

    python follower.py

`FakeFollower` is the SDK's in-process arm: six joints that lag toward
whatever they are commanded. Everything else is real, including the video:
this example opens the machine's cameras itself and pushes their frames, the
same way you would publish frames from a simulator or any source of your own.

Start this first, then `leader.py` in another terminal, same
ZERORUNTIME_MEETING_ID.

Needs ZERORUNTIME_AUTH_TOKEN and ZERORUNTIME_MEETING_ID (see .env.example), and
opencv for the cameras: pip install opencv-python.

SETTINGS -- edit the block below the imports:

    MAX_CAMERAS   how many cameras to open (None = all, 0 = joints only)
    WIDTH, HEIGHT what each camera is asked for
    MAX_SPEED     speed limit, units per second
"""

import sys

from zeroruntime.teleops import (CameraConfig, SafeState, SafetyConfig,
                                 available_cameras)
from zeroruntime.teleops.adapters.fake import FakeFollower
from zeroruntime.teleops.capture import ThreadedCameras

from config import CONTROL_HZ, FPS, MEETING_ID, TOKEN

# ── Settings ───────────────────────────────────────────────────────────────

#: How many of this machine's cameras to open. None opens all of them,
#: 0 opens none and the session carries joints only.
MAX_CAMERAS = None

#: What each camera is asked for. It gives the nearest thing it can.
WIDTH, HEIGHT = 640, 480

#: Top joint speed, in units per second -- a speed limit.
MAX_SPEED = 60.0

# ───────────────────────────────────────────────────────────────────────────

#: Why the robot let go of control, in words.
RELEASED = {"released": "", "holder_left": " (the leader left)",
            "reassigned": " (handed to another leader)",
            "transport:reconnecting": " (this robot's room was down past the 10 s grace)"}


class FakeArm(FakeFollower):
    """`FakeFollower`, plus cameras this process owns.

    `push_camera_configs()` declares cameras the SDK does not capture itself:
    a simulator, a ROS topic, anything of your own. Copy this to publish
    frames from your own source.
    """

    def __init__(self, labels, **kw) -> None:
        self._labels = list(labels)      # before super(): it calls the below
        super().__init__(**kw)

    def push_camera_configs(self) -> list:
        return [CameraConfig(l, label=l, width=WIDTH, height=HEIGHT, fps=FPS)
                for l in self._labels]


class Camera:
    """A `cv2.VideoCapture` behind the four members `ThreadedCameras` reads.

    `color_mode` matters: cv2 returns BGR, and publishing it as RGB swaps
    the red and blue channels without raising an error.
    """

    color_mode = "bgr"

    def __init__(self, target) -> None:
        self._target = target
        self._cap = None
        self.connect()

    def connect(self) -> None:
        import cv2
        self._cap = cv2.VideoCapture(self._target)
        if not self._cap.isOpened():
            self._cap.release()
            self._cap = None
            raise OSError("would not open")
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
        # Newest frame, not the oldest queued one: otherwise the picture
        # falls further behind the arm the longer the session runs.
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def disconnect(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def async_read(self, timeout_ms: float | None = None):
        """None on a bad read: the capture thread backs off and retries."""
        if self._cap is None:
            return None
        ok, img = self._cap.read()
        return img if ok else None


def open_cameras(limit: int | None = None) -> dict:
    """Open this machine's cameras, as `{label: Camera}`.

    `available_cameras()`, not an index scan: on macOS the display is listed
    as a video device after the real cameras, so probing indices can publish
    the desktop instead of a camera.
    """
    try:
        import cv2                              # noqa: F401
    except ImportError:
        raise SystemExit("cameras need opencv: pip install opencv-python, "
                         "or set MAX_CAMERAS = 0 at the top of this file")
    found = available_cameras()
    if not found:
        print("no cameras on this machine -- publishing joints only")
        return {}
    cams = {}
    for i, d in enumerate(found[:limit]):
        # d.name is the handle: an index on macOS, a by-path name on Linux.
        target = int(d.name) if sys.platform == "darwin" else d.node
        label = f"cam{i}"
        try:
            cams[label] = Camera(target)
        except OSError as e:
            print(f"  {d.node}: {e}, skipping")
            continue
        print(f"  {label}: {d.node}")
    return cams


def main() -> None:
    cams = {} if MAX_CAMERAS == 0 else open_cameras(MAX_CAMERAS)
    follower = FakeArm(
        cams,
        meeting_id=MEETING_ID,
        token=TOKEN,
        safety=SafetyConfig(slew=MAX_SPEED / CONTROL_HZ, watchdog_timeout_s=0.5),
        control_hz=CONTROL_HZ,
        observation_hz=10)

    @follower.on_ready
    def _(desc):
        print(f"robot ready in {MEETING_ID}: {desc.robot_id}")
        print(f"  joints  {desc.flat_names()}")
        print(f"  cameras {follower.cameras.labels or '[] (joints only)'}")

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

    # One thread per camera: a cv2 read blocks 25-50 ms, too long for the
    # control loop. Started after the session, which brings the frame bank.
    capture = ThreadedCameras(follower, cams) if cams else None
    follower.start()
    if capture:
        capture.start()
    try:
        for _ in follower.ticks(hz=CONTROL_HZ):
            pass
    except KeyboardInterrupt:
        pass
    finally:
        if capture:
            capture.stop()
            print(f"capture: pushed {dict(capture.pushed)} "
                  f"missed {dict(capture.missed)}")
        follower.stop()
        for cam in cams.values():
            cam.disconnect()


if __name__ == "__main__":
    main()
