# inference

A SmolVLA policy drives the arm instead of a person. The model runs here;
the robot is somewhere else.

```
policy host                              robot host
───────────                              ──────────
checkpoint on disk                       SO101Follower
      │                                        │
      ▼                                        ▼
  PolicyLeader   ─── actions ──────────▶  safety gates ─▶ joints
                 ◀── video + joints ───   observations
```

**Nothing on the follower knows a policy is driving.** It is the same
follower a human operator talks to, and applies the same clamps, watchdog
and deadman either way — `so101/follower.py` would work here unchanged.

Two scripts, one per machine, and this directory is self-contained — copy
it and it works.

| | runs on | needs |
|---|---|---|
| `follower.py` | the robot | an SO-101, calibrated, plus its cameras |
| `smolvla_leader.py` | wherever the model runs | a SmolVLA checkpoint: on disk, on the Hugging Face Hub, or trained in the dashboard |

## Needs

- Python 3.12+ and `pip install -U "zeroruntime-teleops[lerobot]>=0.2.0" "lerobot[smolvla]==0.6.1" python-dotenv opencv-python-headless`
- A room id and a token, the same on both hosts (and `ZERORUNTIME_E2EE_KEY`,
  if you use end-to-end encryption)

```bash
cp .env.example .env
```

Then open `.env` and fill it in.

One copy per host: the session lines match, the hardware lines do not.

`ZERORUNTIME_TASK` is required, unless the policy is a training job id: SmolVLA is language conditioned, and the string has
to match what the checkpoint was trained on.

## Getting a checkpoint

Use [`zero-runtime/smolvla_so101_pick_place_bowl`](https://huggingface.co/zero-runtime/smolvla_so101_pick_place_bowl):
SmolVLA fine-tuned on an SO-101 picking up an orange cube and placing it in
a white bowl.

`smolvla_leader.py` takes the repo id directly and downloads it; there is
nothing to convert:

```
ZERORUNTIME_POLICY_PATH=zero-runtime/smolvla_so101_pick_place_bowl
ZERORUNTIME_TASK=pick up the orange cube and place it in the white bowl
ZERORUNTIME_DATASET_ROOT=zero-runtime/so101_pick_place_bowl
```

The task must be that sentence, word for word: it is the one task the
checkpoint was trained on. The rate (10 Hz), the joint order and the start
pose are read from its training dataset,
[`zero-runtime/so101_pick_place_bowl`](https://huggingface.co/datasets/zero-runtime/so101_pick_place_bowl).
When the leader takes control, the arm first moves to that start pose, then
the policy takes over; `--home current` skips the move.
Leave that line out and the leader falls back to the dataset named inside the
checkpoint, and to 30 Hz if it cannot find one; the startup lines say which.

It was trained on three cameras. Set `CAMERA_LABELS` at the top of
`follower.py` to the names they had when it was recorded:

```python
CAMERA_LABELS = ["top", "wrist", "side"]
```

The leader maps them to the checkpoint's `camera1`, `camera2`, `camera3`
by itself. Cameras are labelled in the order they are found, so check the
camera lines the follower prints at startup: if `top` is really the wrist
camera, the policy sees the wrong scene. If a camera is missing, the arm
just holds.

It does this task, on a setup like the one it was recorded on: same
cameras, similar placement, an orange cube and a white bowl. A different
scene or task needs your own fine-tune.

## Using a policy trained in the dashboard

Copy the training job id from the Training page and use it as the policy:

```
ZERORUNTIME_POLICY_PATH=123e4567-e89b-42d3-a456-426614174000
```

or pass `--policy <id>`. The leader downloads the checkpoint once with your
`ZERORUNTIME_AUTH_TOKEN` into `~/.cache/zeroruntime/policies/<id>/`
(`ZERORUNTIME_CACHE` moves it); later runs start from the cache. The rate,
joint order and task come from the training job, so `ZERORUNTIME_TASK` and
`ZERORUNTIME_DATASET_ROOT` can stay empty; set `ZERORUNTIME_TASK` only to
override it. The training job must have finished.

The dashboard does not serve the training episodes, so the arm starts from
where it is. Pass `--home` with a pose to move there first.

## Run

On the robot:

```bash
python follower.py
```

On the machine running the model:

```bash
python smolvla_leader.py --check   # once per machine: times inference, no robot
python smolvla_leader.py
```

The follower's settings are a block at the top of `follower.py`
(`MAX_SPEED`, the camera format); the leader's are flags and `.env` lines,
listed by `python smolvla_leader.py --help`. Set `cloud_recording=True` in the
follower to record each run to the cloud (billed). End-to-end encryption
turns cloud recording off.

If control is lost to a network drop, the leader takes it back by itself and
the policy replans from where the arm held. If the robot is e-stopped, the
leader exits: restart `follower.py` to clear the e-stop, then run the leader
again.

Ctrl-c releases the deadman: the command stream stops, the follower's
watchdog runs out and the arm holds. The model cannot refuse that stop.
