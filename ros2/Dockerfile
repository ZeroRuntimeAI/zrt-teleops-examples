# The ros2/ example in one image: ROS 2 Jazzy, the SO-101 driver, the SDK and
# the built bringup package. compose.yaml runs it; README.md has the steps.
FROM ros:jazzy-ros-base

# The README's apt line; the base image already has colcon.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ros-jazzy-ros2-control ros-jazzy-ros2-controllers \
        ros-jazzy-controller-manager \
        ros-jazzy-xacro ros-jazzy-robot-state-publisher python3-venv \
        git build-essential pkg-config ros-jazzy-tl-expected \
        libspdlog-dev libfmt-dev librange-v3-dev libserial-dev \
    && rm -rf /var/lib/apt/lists/*

# --system-site-packages: rclpy comes from apt, not PyPI.
ARG SDK="zeroruntime-teleops[ros2]>=0.2.0"
RUN python3 -m venv --system-site-packages /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir "$SDK"
ENV PATH=/opt/venv/bin:$PATH

# The working directory.
WORKDIR /ws
COPY bringup bringup
# The servo driver from source, with feetech-speed-acceleration.patch: the
# released one sends every command with a fixed speed and a gentle
# acceleration, and the follower trails the leader by ~0.4 s. See the README.
COPY feetech-speed-acceleration.patch .
RUN git clone --depth 1 --branch 0.2.2 https://github.com/JafarAbdi/feetech_ros2_driver \
    && git -C feetech_ros2_driver apply ../feetech-speed-acceleration.patch
RUN . /opt/ros/jazzy/setup.sh && colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release
COPY env.sh .
# `docker compose exec <role> bash` gets the env.sh shortcuts.
RUN echo 'source /ws/env.sh; source /ws/install/setup.bash' >> /root/.bashrc

ENTRYPOINT ["bash", "-c", "source /opt/ros/jazzy/setup.bash && source /ws/install/setup.bash && exec \"$@\"", "--"]
CMD ["bash"]
