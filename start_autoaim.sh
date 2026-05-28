#!/bin/bash
# start_autoaim.sh — One-click launcher for the RM auto-aim ROS2 system.
set -e

# Resolve workspace root (directory where this script lives).
WORKSPACE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$WORKSPACE_ROOT"

# ── Parse arguments ────────────────────────────────────────────────────────
BUILD=false
GUI=false

for arg in "$@"; do
  case "$arg" in
    --build) BUILD=true ;;
    --gui)   GUI=true   ;;
  esac
done

# ── Source ROS2 environment ─────────────────────────────────────────────────
# Prefer current distro, fall back to humble.
if [ -n "$ROS_DISTRO" ] && [ -f "/opt/ros/$ROS_DISTRO/setup.bash" ]; then
  source "/opt/ros/$ROS_DISTRO/setup.bash"
elif [ -f "/opt/ros/humble/setup.bash" ]; then
  source /opt/ros/humble/setup.bash
else
  echo "ERROR: No ROS2 setup.bash found. Source ROS2 manually and retry." >&2
  exit 1
fi

# ── Build (if requested) and source workspace overlay ─────────────────────
# Build against ROS base only; source the overlay only after building.
if $BUILD; then
  echo "==> Building workspace (symlink install)..."
  colcon build --symlink-install
  if [ -f "$WORKSPACE_ROOT/install/setup.bash" ]; then
    source "$WORKSPACE_ROOT/install/setup.bash"
  else
    echo "ERROR: Build failed — install/setup.bash not found." >&2
    exit 1
  fi
else
  if [ -f "$WORKSPACE_ROOT/install/setup.bash" ]; then
    source "$WORKSPACE_ROOT/install/setup.bash"
  else
    echo "ERROR: install/setup.bash not found. Run '$0 --build' first." >&2
    exit 1
  fi
fi

# ── Check serial device ─────────────────────────────────────────────────────
# Only warn, never auto-fix permissions.
if [ -e /dev/ttyACM0 ]; then
  if [ -r /dev/ttyACM0 ] && [ -w /dev/ttyACM0 ]; then
    echo "==> /dev/ttyACM0 found and accessible."
  else
    echo "WARN: /dev/ttyACM0 exists but may not be readable/writable." >&2
    echo "      Run: sudo chmod 666 /dev/ttyACM0   (or add user to 'dialout' group)" >&2
  fi
else
  echo "WARN: /dev/ttyACM0 not found — serial driver will fail to connect." >&2
fi

# ── GUI tools (--gui) ───────────────────────────────────────────────────────
# Track PIDs for cleanup on exit.
GUI_PIDS=""

cleanup_gui() {
  echo ""
  echo "==> Shutting down GUI tools..."
  for pid in $GUI_PIDS; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null
      wait "$pid" 2>/dev/null
    fi
  done
}

if $GUI; then
  # Check and launch rqt_image_view for detection visualization.
  if command -v rqt_image_view &>/dev/null; then
    echo "==> Launching rqt_image_view (/detector/result_img)..."
    rqt_image_view /detector/result_img &
    GUI_PIDS="$GUI_PIDS $!"
  else
    echo "WARN: rqt_image_view not found." >&2
    echo "      Install: sudo apt install ros-$ROS_DISTRO-rqt-image-view" >&2
  fi

  # Check and launch rqt_plot for aim target + robot state.
  if command -v rqt_plot &>/dev/null; then
    echo "==> Launching rqt_plot (aim target + robot state)..."
    rqt_plot \
      /serial_driver/aim_target/aim_yaw \
      /serial_driver/aim_target/aim_pitch \
      /serial_driver/aim_target/aim_y_vel \
      /serial_driver/aim_target/aim_p_vel \
      /serial_driver/robot/self_yaw \
      /serial_driver/robot/self_pitch &
    GUI_PIDS="$GUI_PIDS $!"
  else
    echo "WARN: rqt_plot not found." >&2
    echo "      Install: sudo apt install ros-$ROS_DISTRO-rqt-plot" >&2
  fi

  # Register cleanup on exit / Ctrl+C.
  trap cleanup_gui EXIT INT TERM
fi

# ── Launch ──────────────────────────────────────────────────────────────────
echo "==> Launching autoaim..."
if [ -n "$GUI_PIDS" ]; then
  # GUI tools run in background; run launch in foreground so Ctrl+C reaches us.
  ros2 launch rm_vision_bringup autoaim.launch.py
  cleanup_gui
else
  exec ros2 launch rm_vision_bringup autoaim.launch.py
fi
