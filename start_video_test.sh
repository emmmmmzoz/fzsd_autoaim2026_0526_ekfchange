#!/bin/bash
# start_video_test.sh — Launch video_to_ros.py + armor_detector for offline video testing.
# Usage: ./start_video_test.sh [--build] [--gui] [--red|--blue] <video_path>
set -e

# Resolve workspace root (directory where this script lives).
WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$WS_ROOT"

# ── Parse arguments ────────────────────────────────────────────────────────
BUILD=false
GUI=false
VIDEO_PATH=""
DETECT_COLOR=""   # empty = use default from node_params.yaml

for arg in "$@"; do
  case "$arg" in
    --build) BUILD=true ;;
    --gui)   GUI=true   ;;
    --red)   DETECT_COLOR="0" ;;
    --blue)  DETECT_COLOR="1" ;;
    *)       VIDEO_PATH="$arg" ;;
  esac
done

# ── Source ROS2 environment ─────────────────────────────────────────────────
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
  colcon build --symlink-install --packages-select armor_detector rm_vision_bringup
  if [ -f "$WS_ROOT/install/setup.bash" ]; then
    source "$WS_ROOT/install/setup.bash"
  else
    echo "ERROR: Build failed — install/setup.bash not found." >&2
    exit 1
  fi
else
  if [ -f "$WS_ROOT/install/setup.bash" ]; then
    source "$WS_ROOT/install/setup.bash"
  else
    echo "ERROR: install/setup.bash not found." >&2
    echo "       Run: $0 --build $VIDEO_PATH" >&2
    exit 1
  fi
fi

# ── Resolve video path ───────────────────────────────────────────────────────
# Default video directory (relative to workspace root).
VIDEO_DIR="$WS_ROOT/videos"

if [ -z "$VIDEO_PATH" ]; then
  echo "USAGE: $0 [--build] [--gui] [--red|--blue] <video_path_or_name>" >&2
  echo "  Absolute path:  $0 /absolute/path/to/video.mp4" >&2
  echo "  Short name:     $0 test1   (looks in $VIDEO_DIR/)" >&2
  echo "  --red           set detect_color=0 (RED)" >&2
  echo "  --blue          set detect_color=1 (BLUE)" >&2
  echo "  --gui           launch rqt_image_view for result visualization" >&2
  echo "  --build         rebuild armor_detector before running" >&2
  exit 1
fi

# If the path is absolute, use it directly.
if [[ "$VIDEO_PATH" == /* ]]; then
  if [ ! -f "$VIDEO_PATH" ]; then
    echo "ERROR: Video file not found: $VIDEO_PATH" >&2
    exit 1
  fi
else
  # Short name: try extensions .mp4, .avi, .mov, and plain name under VIDEO_DIR.
  RESOLVED=""
  for ext in ".mp4" ".avi" ".mov" ""; do
    local_cand="$VIDEO_DIR/${VIDEO_PATH}${ext}"
    if [ -f "$local_cand" ]; then
      RESOLVED="$local_cand"
      break
    fi
  done

  if [ -n "$RESOLVED" ]; then
    echo "==> Resolved '$VIDEO_PATH' → $RESOLVED"
    VIDEO_PATH="$RESOLVED"
  else
    echo "ERROR: '$VIDEO_PATH' not found in $VIDEO_DIR/" >&2
    echo "  Tried: ${VIDEO_PATH}, ${VIDEO_PATH}.mp4, ${VIDEO_PATH}.avi, ${VIDEO_PATH}.mov" >&2
    if [ -d "$VIDEO_DIR" ]; then
      echo "  Available videos:" >&2
      ls -1 "$VIDEO_DIR" 2>/dev/null | while read -r f; do
        echo "    $f" >&2
      done
    else
      echo "  Directory $VIDEO_DIR does not exist yet." >&2
    fi
    exit 1
  fi
fi

# ── Locate video_to_ros.py ──────────────────────────────────────────────────
VIDEO_SCRIPT=""
for candidate in                                        \
  "$WS_ROOT/tools/video_to_ros.py"                      \
  "$WS_ROOT/src/rm_vision/rm_vision_bringup/tools/video_to_ros.py"      \
  "$WS_ROOT/src/rm_vision/rm_vision_bringup/scripts/video_to_ros.py"; do
  if [ -f "$candidate" ]; then
    VIDEO_SCRIPT="$candidate"
    break
  fi
done

if [ -z "$VIDEO_SCRIPT" ]; then
  echo "ERROR: video_to_ros.py not found. Checked:" >&2
  echo "  - tools/video_to_ros.py" >&2
  echo "  - src/rm_vision/rm_vision_bringup/tools/video_to_ros.py" >&2
  echo "  - src/rm_vision/rm_vision_bringup/scripts/video_to_ros.py" >&2
  echo "  Set VIDEO_SCRIPT in this script to the correct path." >&2
  exit 1
fi
echo "==> Found video_to_ros.py: $VIDEO_SCRIPT"

# ── Locate config files ─────────────────────────────────────────────────────
# Try the known in-repo layout first, then fall back to generic paths.
find_config() {
  local name="$1"
  for cand in                                                                    \
    "$WS_ROOT/src/fzsd_autoaim2026/src/rm_vision/rm_vision_bringup/config/$name" \
    "$WS_ROOT/src/rm_vision/rm_vision_bringup/config/$name"; do
    if [ -f "$cand" ]; then echo "$cand"; return 0; fi
  done
  echo ""
}

CAMERA_INFO="$(find_config camera_info.yaml)"
NODE_PARAMS="$(find_config node_params.yaml)"

if [ -z "$CAMERA_INFO" ] || [ -z "$NODE_PARAMS" ]; then
  echo "ERROR: Config files not found." >&2
  echo "  camera_info.yaml: ${CAMERA_INFO:-MISSING}" >&2
  echo "  node_params.yaml: ${NODE_PARAMS:-MISSING}" >&2
  exit 1
fi

# ── GUI tools (--gui) ───────────────────────────────────────────────────────
GUI_PIDS=""

if $GUI; then
  # Launch rqt_image_view for detection result visualization.
  if command -v rqt_image_view &>/dev/null; then
    echo "==> Launching rqt_image_view (/detector/result_img)..."
    rqt_image_view /detector/result_img &
    GUI_PIDS="$GUI_PIDS $!"
  else
    echo "WARN: rqt_image_view not found." >&2
    echo "      Install: sudo apt install ros-$ROS_DISTRO-rqt-image-view" >&2
  fi
fi

# ── Cleanup handler — kill background processes on Ctrl+C / exit ────────────
cleanup() {
  echo ""
  echo "==> Shutting down..."
  # Kill armor_detector_node if running.
  if [ -n "$DETECTOR_PID" ] && kill -0 "$DETECTOR_PID" 2>/dev/null; then
    kill "$DETECTOR_PID" 2>/dev/null
    wait "$DETECTOR_PID" 2>/dev/null
  fi
  # Kill video_to_ros.py background process.
  if [ -n "$VIDEO_PID" ] && kill -0 "$VIDEO_PID" 2>/dev/null; then
    kill "$VIDEO_PID" 2>/dev/null
    wait "$VIDEO_PID" 2>/dev/null
  fi
  # Kill GUI tools if any.
  for pid in $GUI_PIDS; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null
      wait "$pid" 2>/dev/null
    fi
  done
  exit 0
}
trap cleanup INT TERM

# ── Launch video_to_ros.py in background ────────────────────────────────────
echo "==> Starting video_to_ros.py (video: $VIDEO_PATH)"
python3 "$VIDEO_SCRIPT" \
  --video "$VIDEO_PATH" \
  --camera-info "$CAMERA_INFO" \
  --scale 0.5 \
  --loop &
VIDEO_PID=$!

# Give the video node a moment to start publishing before detector subscribes.
sleep 1

# ── Launch armor_detector_node in background ───────────────────────────────
echo "==> Starting armor_detector_node..."
ros2 run armor_detector armor_detector_node \
  --ros-args --params-file "$NODE_PARAMS" &
DETECTOR_PID=$!

# Wait for the /armor_detector node to appear in the ROS graph.
echo "==> Waiting for /armor_detector node..."
while ! ros2 node list 2>/dev/null | grep -q "^/armor_detector$"; do
  # If the detector process died, abort instead of spinning forever.
  if ! kill -0 "$DETECTOR_PID" 2>/dev/null; then
    echo "ERROR: armor_detector_node exited unexpectedly." >&2
    cleanup
    exit 1
  fi
  sleep 0.2
done

# Apply manual detect_color override if --red or --blue was specified.
# Video testing does not start vision_serial_driver, so /serial_driver/robot
# is unavailable and use_dynamic_detect_color is not used.
if [ -n "$DETECT_COLOR" ]; then
  echo "==> Setting detect_color to $DETECT_COLOR ($([ "$DETECT_COLOR" = "0" ] && echo "RED" || echo "BLUE"))"
  ros2 param set /armor_detector detect_color "$DETECT_COLOR"
else
  echo "==> Using default detect_color from node_params.yaml"
fi

# Wait for the detector process to finish (block until Ctrl+C or exit).
wait "$DETECTOR_PID"

# If detector exits on its own, clean up.
cleanup
