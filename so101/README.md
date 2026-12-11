# so101

Arm-to-arm teleoperation with two SO-101 arms through LeRobot. You move the
leader arm by hand, and the follower arm copies it, on the same desk or across
the internet.

```
leader machine                               follower machine
──────────────                               ────────────────
leader.py          ── joint targets ──────▶  follower.py ─▶ SO-101
SO-101 (by hand)   ◀── video + joints ─────  cameras
```

Each script wraps an ordinary LeRobot `SO101Leader` / `SO101Follower`, so if
you already use LeRobot, nothing about your arms changes.

## Needs

- Two SO-101 arms with their motor power supplies on. Cameras are optional.
- Python 3.12+ and `pip install -U "zeroruntime-teleops[lerobot]>=0.2.0"`.
- A token and a room id: [root README, Credentials](../README.md#credentials).
- On Linux, serial access: `sudo usermod -aG dialout $USER`, then log out and in.

Run [`quickstart/`](../quickstart/) once first. It checks your setup without
risking an arm.

## Setup

**1. Find and calibrate each arm**, once per rig:

```bash
lerobot-find-port       # which port is which arm
lerobot-calibrate       # once per arm; the id you give it goes in .env
```

**2. Fill in `.env`** on each machine (`cp .env.example .env`). Each machine
only fills in the arm it has.

| Variable | Machine | Value |
|---|---|---|
| `ZERORUNTIME_AUTH_TOKEN`, `ZERORUNTIME_MEETING_ID` | both | Your token and room id, the same on both |
| `ZERORUNTIME_FOLLOWER_PORT`, `ZERORUNTIME_FOLLOWER_ID` | follower | The arm's serial port and calibration id |
| `ZERORUNTIME_LEADER_PORT`, `ZERORUNTIME_LEADER_ID` | leader | The same, for the leader arm |
| `ZERORUNTIME_CONTROL_HZ` | both | Control rate, default `200`: how often the leader sends and the follower moves. Lower is jerkier |
| `ZERORUNTIME_FPS` | follower | Camera frame rate, default `30` |
| `ZERORUNTIME_MAX_SPEED` | follower | Top joint speed in units/s, default `360`. Use `60` to go slowly |
| `ZERORUNTIME_VIDEO_CODEC` | follower | Camera video codec: `vp8` (default), `vp9`, `h264` or `av1` |
| `ZERORUNTIME_E2EE_KEY` | both | Optional end-to-end encryption passphrase, the same on both. Turns cloud recording off |

Both arms can be on one machine: fill in all four hardware lines and run each
script in its own terminal.

Other settings are a block at the top of each script: `ALIGN`,
`ALIGN_TIMEOUT_S` and `SYNC_BUFFER_MS` in `leader.py`; `CAMERA_LABELS`,
`WIDTH`/`HEIGHT`, `FOURCC` and `WATCHDOG_TIMEOUT_S` in `follower.py`.

## Run

**Line the arms up first.** The moment you arm, the follower moves to the
leader's pose at full speed.

```bash
python follower.py      # on the follower machine, first
python leader.py        # on the leader machine
```

The leader prints `armed. the far arm is now tracking your leader.` Move the
leader arm, and the follower copies it. Press Ctrl-C on the leader to stop.
The follower holds its pose and stays powered.

**Arming.** The leader arms only once every joint is within `ALIGN = 15` of
the follower's (set at the top of `leader.py`) for a second, and prints which
joint is furthest off until then. Keep holding the leader while it arms: if
you let go of it, it drops and the follower follows it down. `ALIGN = None`
arms at once, and the follower then moves to the leader's pose at full slew.

After a stop (a network drop, the watchdog) the follower waits the same way,
and the leader prints `the far arm stopped: move yours back to it` until you
do. If control is lost to a longer drop, the leader prints
`taking control back`, claims it again and re-arms through the same gate.

**Recording.** Set `cloud_recording=True` in `follower.py`. Each
take-control session becomes one episode, recorded to the cloud (billed).
End-to-end encryption (`ZERORUNTIME_E2EE_KEY`) turns cloud recording off. See
[Exporting datasets](https://docs.zeroruntime.ai/robotics/guides/exporting-datasets)
to turn recordings into a LeRobot dataset.

## Troubleshooting

| Problem | Fix |
|---|---|
| `..._PORT points at ... which is not there` | The arm is unplugged or was renumbered. Run `lerobot-find-port`; on Linux, use the `/dev/serial/by-id/...` path |
| `set ZERORUNTIME_FOLLOWER_ID` | Use one of the calibration ids it lists, or run `lerobot-calibrate` |
| LeRobot starts calibrating unexpectedly | The calibration id has a typo. Fix it in `.env` |
| `Missing motor IDs`, with every servo missing | Turn on the arm's motor power supply |
| `no control: no follower answered` | Start `follower.py` first, with the same room id |
| `no control: refused (schema mismatch ...)` | The follower is not an SO-101, e.g. `quickstart/follower.py` |
| `leaving: clear the e-stop on the robot` | Something e-stopped the robot. Restarting `follower.py` clears it; then start `leader.py` again |
| `never armed` | The leader is too far from the follower's pose. Move it closer, or raise `ALIGN` |
| The second camera won't open | Two raw (YUYV) cameras don't fit one USB 2.0 bus: keep `FOURCC = None` or `"MJPG"` in `follower.py`, or use another USB port |

More in the [SO-101 guide](https://docs.zeroruntime.ai/robotics/integrations/lerobot/so101).

## Next

[`inference/`](../inference/) to let a model drive, or [`ros2/`](../ros2/) to
run the same arms on ROS 2.
