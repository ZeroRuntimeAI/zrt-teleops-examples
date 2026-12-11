# ros2

Two SO-101 arms on ROS 2 (ros2_control). You move the leader arm by hand, and
the follower copies it over the internet. One machine per arm.

```
leader machine                                         follower machine
──────────────                                         ────────────────
SO-101 ─▶ /leader/joint_states                         /follower/forward_controller/commands ─▶ SO-101
                │                                                   ▲
                ▼                                                   │
        zrt-teleops-ros2-leader  ── joint targets ───▶  zrt-teleops-ros2-follower
                                 ◀── video + joints ──
```

This is the [`so101/`](../so101/) session, with ROS drivers owning the arms.
The bridge reads and writes ordinary joint topics, so the same pattern works
for any ROS 2 robot.

## Needs

- Two SO-101 arms, calibrated with `lerobot-calibrate`.
- Ubuntu 24.04 with ROS 2 Jazzy. On another Linux, use [Docker](#docker-any-64-bit-linux).
- A token and a room id: [root README, Credentials](../README.md#credentials).

On each machine:

```bash
sudo apt install ros-jazzy-ros2-control ros-jazzy-ros2-controllers \
    ros-jazzy-controller-manager \
    ros-jazzy-xacro ros-jazzy-robot-state-publisher ros-dev-tools python3-venv
python3 -m venv --system-site-packages ~/ros2-venv   # sees ROS's rclpy; conda/pyenv won't
source ~/ros2-venv/bin/activate
pip install -U "zeroruntime-teleops[ros2]>=0.2.0"
sudo usermod -aG dialout $USER                       # serial access; log out and back in
```

## Setup

On each machine:

```bash
git clone https://github.com/ZeroRuntimeAI/zrt-teleops-examples.git ~/zrt-teleops-examples
cd ~/zrt-teleops-examples/ros2
# The servo driver, built here with feetech-speed-acceleration.patch: the
# released package sends every command with a fixed speed and a gentle
# acceleration, and the follower trails a fast leader by ~0.4 s.
git clone --depth 1 --branch 0.2.2 https://github.com/JafarAbdi/feetech_ros2_driver
git -C feetech_ros2_driver apply ../feetech-speed-acceleration.patch
cp .env.example .env
source /opt/ros/jazzy/setup.bash
sudo rosdep init                                     # once per machine; skip if it says it exists
rosdep update
rosdep install --from-paths . --ignore-src -y
colcon build --symlink-install
```

In `.env`, set your token and room id (the same on both machines), plus this
machine's arm:

- **Port** (`ZERORUNTIME_FOLLOWER_PORT` or `ZERORUNTIME_LEADER_PORT`): a
  `/dev/serial/by-id/...` path (run `ls /dev/serial/by-id/`). It survives a
  replug.
- **Calibration id** (`ZERORUNTIME_FOLLOWER_ID` or `ZERORUNTIME_LEADER_ID`):
  its JSON must be under `~/.cache/huggingface/lerobot/calibration/`.
- **Encryption** (optional): `ZERORUNTIME_E2EE_KEY`, the same on both
  machines. Cloud recording is off while it is set.

## Run

Three terminals: a launch terminal on each machine, and a command terminal on
the leader machine. The follower's own commands (`start_recording`,
`clear_estop`, `follower_leave`) need a command terminal on the follower
machine too.

**1. Launch terminal.** This starts the arm and joins the room. Use
`leader.launch.py` on the leader machine:

```bash
cd ~/zrt-teleops-examples/ros2
source /opt/ros/jazzy/setup.bash && source install/setup.bash
source ~/ros2-venv/bin/activate
set -a; source .env; set +a
ros2 launch so101_teleop_bringup follower.launch.py
```

Wait for the `topics: ...` line.

**2. Command terminal**, on the leader machine. `take_control` waits for the
arms to match. Until they do, it prints each joint still off (leader minus
follower, as a fraction of travel), and it arms once all are within
`max_misalignment`. Move the leader to the follower's pose. Ctrl-C stops the
wait.

```bash
cd ~/zrt-teleops-examples/ros2 && source env.sh
take_control              # start driving, once the arms match
release_control           # stop; the follower holds
```

> **Careful:** Ctrl-C in the *follower's* launch terminal turns the servos'
> torque off, and a loaded arm can drop. Support it first, or run
> `follower_leave` to leave with the arm still holding.

## Commands

Run these after `source env.sh`. A command for one machine refuses to run on
the other.

| Command | Machine | What it does |
|---|---|---|
| `take_control` / `release_control` | leader | Start / stop driving. `take_control` waits for the arms to match, printing each joint still off as you move. After a network drop of more than 10 s the leader takes control back by itself, once the arms match again |
| `estop` | either | Emergency-stop the follower. It stays stopped until `clear_estop` |
| `clear_estop` | follower | Release the e-stop, then `take_control` again. From the leader machine it works only on the same network |
| `start_recording` / `stop_recording` | follower | Start / stop the cloud recording (billed). Needs `cloud_recording: true` in `bridge.yaml`, which also starts it when the follower joins |
| `start_episode ["task"]` / `end_episode [success\|fail]` | leader | Start / end an episode while the follower is recording; the follower's terminal confirms it. A task stays for the next episodes. The only way one starts: `take_control` does not |
| `follower_leave` / `follower_join` | follower | Leave the room with the arm holding / rejoin |
| `leader_leave` / `leader_join` | leader | Leave the room / rejoin |

Cameras: the follower streams every USB camera. To choose, run
`python -m zeroruntime.teleops.devices` and copy the `ZERORUNTIME_CAMERAS=...`
line it prints into `.env`.

Tuning lives in [`bringup/config/bridge.yaml`](bringup/config/bridge.yaml).
`max_norm_step` is the follower's speed limit, and `max_misalignment` (shipped
at `0.075`, the Python examples' `ALIGN = 15`) makes `take_control` wait until
the arms line up; `0.0` turns it off. It also holds the follower after any
stop, such as a network drop, until the leader is back within it; the leader's
launch terminal names the joint that is off.

[`env.sh`](env.sh) has more commands:

- **In the background**, instead of `ros2 launch`: `follower_up` / `leader_up`
  start the arm and the bridge and return once joined, `follower_logs` /
  `leader_logs` follow the bridge, `follower_down` / `leader_down` leave the
  room with the arm still running, and `follower_off` / `leader_off` stop
  everything (on the follower, torque goes off).
- **Without arms:** `follower_mock` (mock hardware), `leader_mock` fed by
  `fake_leader [radians]`, and `watch_follower` to see the commands sent.
- **Watching:** `follower_events` / `leader_events` (events as they happen),
  `follower_stats` / `leader_stats` (once a second), and `bridge_logs`, this
  machine's bridge lines from the newest `ros2 launch`.

## Policy mode

A policy can drive instead of the leader arm. It publishes
`trajectory_msgs/JointTrajectory` chunks (six joints, radians) to
`/leader/zrt_teleop_bridge/action_chunk`. To try it on the leader machine:

```bash
source env.sh
policy_up                 # the leader bridge, without an arm
take_control
fake_chunk 0.3            # a test chunk: shoulder_pan moves to 0.3 rad
```

## Docker (any 64-bit Linux)

The same setup in a container, for Raspberry Pi OS, Debian, Jetson and others
(`arm64` or `amd64`).

```bash
curl -fsSL https://get.docker.com | sh && sudo usermod -aG docker $USER   # then log out and in
git clone https://github.com/ZeroRuntimeAI/zrt-teleops-examples.git ~/zrt-teleops-examples
cd ~/zrt-teleops-examples/ros2
cp .env.example .env      # fill in as in Setup
```

Copy the arm's calibration JSON from where you ran `lerobot-calibrate` to the
same path on this machine: `~/.cache/huggingface/lerobot/calibration/robots/so_follower/<id>.json`
for the follower, or `.../teleoperators/so_leader/<id>.json` for the leader.
Then:

```bash
docker compose pull
docker compose up -d follower       # `leader` on the leader machine
docker compose logs -f follower     # wait for `topics: ...`
docker compose exec follower bash   # command terminal: same commands; the bridge's log streams here too
docker compose stop follower        # same as Ctrl-C: torque off, support the arm first
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `zrt-teleops-ros2-... not found` | `source ~/ros2-venv/bin/activate` |
| `usb_port ... does not exist` | The arm is unplugged. Use its `/dev/serial/by-id/...` path |
| `'robot_id' is required and empty` | Set the calibration id in `.env` |
| Every servo `Read timeout` | Turn on the arm's power supply |
| `no grant within 5.0s` | The follower isn't in the room. Check its launch terminal and that both `.env` files have the same room id |
| `take_control` shows `wrist_roll` far off while the wrists look the same | The two wrists were calibrated differently. Recalibrate both the same way |
| Join fails with status 404 | The room id doesn't exist. [Create one](../README.md#credentials) |

More in the [SO-101 on ROS 2 guide](https://docs.zeroruntime.ai/robotics/integrations/ros2/so101).
