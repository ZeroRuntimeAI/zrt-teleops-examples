# /brag plan — ZeroRuntime Teleops

**What it is:** a Python SDK that puts a robot and whoever drives it (a person, or a trained policy) in one room, over the internet. It records every session as training data and trains a policy from it.
**For:** robotics teams running SO-101 / LeRobot / ROS 2 arms who want remote teleop, data collection and policy deployment without building the plumbing.
**Sets it apart:** the leader can be a person or a model. "Its follower is the same follower, and does not know a policy is driving it" (examples README).
**Most impressive claim:** the same arm, driven first by a human and then by a SmolVLA policy trained on those sessions, with nothing on the robot changed.
**Visual hook:** a real SO-101 reaching for a cube, with the line "This robot arm has two drivers."
**Real UI and flow shown:** phone footage of live teleop → the real ZeroRuntime dashboard (67 recorded episodes → LeRobot dataset → *Train a policy*, SmolVLA) → the policy's own run (side camera, cube → bowl).
**Tone:** `polished`, landscape 1920×1080 at 30fps, 21.6s.
**Share caption:** see share-copy.txt.

## Angle
Two drivers, one arm. The video sets up a reveal: the person is driver one, and the model trained on that person's sessions is driver two.

## Visual identity
- Ground #0A0A0A with a faint 40px pixel grid. Ink #F2F4F7, muted #8A919B. Accent #8ECFF2 (the brand light blue), used for one thing per shot.
- The ZeroRuntime pixel-tile logo (`logo-dark.svg`). Geist and Geist Mono.
- Phone footage plays full-bleed. Dashboard captures and the 640×480 policy camera always sit inside a card (radius 14, 1px line), never full screen. The policy card has a `3×` badge.

## Music
100 BPM, 4/4, A minor (Am–F–C–G). 1 beat = 0.6s = 18 frames, 1 bar = 2.4s. Synthesized in `work/music.py`: soft pad and pluck arpeggio from the first frame, then kick, hats and sub bass from the first cut. The beat grid starts at frame 0. The groove drops at the outro and a final Am chord rings out. SFX in key on the same grid: an airy swell into each cut, soft tonal ticks on the cursor clicks, and a shimmer on the logo.

## Storyboard (cuts on beats)
| # | Time | Beat | Shot | On-screen text |
|---|---|---|---|---|
| 1 Hook | 0.0–3.6 | 0–6 | IMG_5513 src 1.0–4.6s, full-bleed, slow push-in: the follower arm reaches for the yellow cube | "This robot arm has two drivers." (lands by 0.9s) |
| 2 Person | 3.6–8.4 | 6–14 | Operator view src 8.0–12.8s: hand on the leader arm, the follower's live cameras on the monitor. Dips to the ground at the end | eyebrow `DRIVER 01 · HUMAN`; "One is a person." then "Live video one way. Actions the other." (README copy) |
| 3 Data | 8.4–13.2 | 14–22 | Card: real recording page (67 episodes, "pick up the orange cube and place it in the white bowl"). Cursor clicks *Convert to dataset*. On beat 18 (10.8s) it cuts to the dataset page and the real *Train a policy* drawer slides in (SmolVLA selected); cursor clicks *Train* | eyebrow `RECORD → DATASET → TRAIN`; "Every session becomes training data." |
| 4 Model | 13.2–18.6 | 22–31 | Card: side.mp4 src 1.5–15.5s at 3× (the policy's best cube take, no cuts inside it), then a freeze on the cube in the bowl. Task string under the card | eyebrow `DRIVER 02 · SMOLVLA`; "The other is the model." then "Same room. Same follower. Same safety limits."; chip "✓ cube in bowl" |
| 5 Outro | 18.6–21.6 | 31–36 | ZeroRuntime logo, quickstart line, install command, repo URL | "Run the quickstart. No robot required." / `pip install zeroruntime-teleops` / github.com/ZeroRuntimeAI/zrt-teleops-examples |

## Privacy
The dashboard captures show recording and dataset UUIDs and robot task names only: no people, credentials or org billing. The operator's face is kept out (the person shot starts at 8.0s, after the face leaves the frame). Room tokens and `.env` files were never read.

## Left out (offered as re-rolls)
- The ball the policy never saw in training (side.mp4 105.5–126.5s). It's a strong beat, but it doesn't fit in 22s next to the cube take.
- The Torq dashboard in sample-data mode: it has no training flow, and its amber palette conflicts with the ZeroRuntime brand.
