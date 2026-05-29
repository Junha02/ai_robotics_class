ARG ROS_DISTRO=humble
FROM ros:${ROS_DISTRO}-ros-base

ENV DEBIAN_FRONTEND=noninteractive
ARG ROS_DISTRO=humble
ENV ROS_DISTRO=${ROS_DISTRO}
ENV COLCON_WS=/root/ros2_ws
ENV DISPLAY=:1
ENV NOVNC_PORT=6080
ENV VNC_PORT=5901
ENV VNC_GEOMETRY=1440x900x24

SHELL ["/bin/bash", "-c"]

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    locales \
    software-properties-common \
    && locale-gen en_US en_US.UTF-8 \
    && update-locale LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8 \
    && add-apt-repository universe \
    && apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    dbus-x11 \
    git \
    novnc \
    python3-colcon-common-extensions \
    python3-rosdep \
    python3-vcstool \
    ros-dev-tools \
    ros-${ROS_DISTRO}-desktop \
    ros-${ROS_DISTRO}-ros-base \
    ros-${ROS_DISTRO}-rqt \
    ros-${ROS_DISTRO}-rqt-graph \
    vim \
    websockify \
    x11-apps \
    x11vnc \
    xfce4 \
    xfce4-terminal \
    xvfb \
    && (rosdep init || true) \
    && rosdep update \
    && rm -rf /var/lib/apt/lists/*

ENV LANG=en_US.UTF-8
ENV LC_ALL=en_US.UTF-8

COPY docker/start-novnc /usr/local/bin/start-novnc
RUN chmod +x /usr/local/bin/start-novnc

RUN mkdir -p ${COLCON_WS}/src /root/.colcon \
    && printf '%s\n' \
        'build:' \
        '  symlink-install: true' \
        '  cmake-args:' \
        '    - -DCMAKE_BUILD_TYPE=Release' \
        > /root/.colcon/defaults.yaml \
    && echo "source /opt/ros/${ROS_DISTRO}/setup.bash" >> /root/.bashrc \
    && echo "if [ -f ${COLCON_WS}/install/setup.bash ]; then source ${COLCON_WS}/install/setup.bash; fi" >> /root/.bashrc \
    && echo "alias cb='cd ${COLCON_WS} && colcon build'" >> /root/.bashrc \
    && echo "alias cbs='cd ${COLCON_WS} && colcon build --symlink-install --cmake-args -DCMAKE_BUILD_TYPE=Release'" >> /root/.bashrc

WORKDIR ${COLCON_WS}

CMD ["bash"]
