#!/usr/bin/env bash
# Installs the dependencies and builds the SO-101 servo driver and the bringup
# package into ./install. Safe to run again. `./build.sh --driver-only` only
# fetches and patches the driver; the Dockerfile uses that.
set -eo pipefail
cd "$(dirname "$0")"

# The servo driver, with each joint's speed and acceleration taken from
# bringup/urdf/so101.urdf.xacro (feetech-speed-acceleration.patch). The
# released package fixes both, and the follower then trails the leader.
[ -d feetech_ros2_driver ] ||
    git clone --quiet --depth 1 --branch 0.2.2 https://github.com/JafarAbdi/feetech_ros2_driver
# Checked by content, not by the folder: a run that stopped before the patch
# went in must not go on to build the unpatched driver.
if ! git -C feetech_ros2_driver apply --reverse --check ../feetech-speed-acceleration.patch 2>/dev/null; then
    git -C feetech_ros2_driver apply ../feetech-speed-acceleration.patch
fi
if [ "${1:-}" = --driver-only ]; then exit 0; fi

source /opt/ros/jazzy/setup.bash
[ -e /etc/ros/rosdep/sources.list.d/20-default.list ] || sudo rosdep init
rosdep update
rosdep install --from-paths . --ignore-src -y
colcon build --symlink-install
