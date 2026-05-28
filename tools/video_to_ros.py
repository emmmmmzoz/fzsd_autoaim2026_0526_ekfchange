#!/usr/bin/env python3
import argparse
import threading
import time
import yaml
import cv2
import rclpy

from rclpy.node import Node
from rclpy.executors import MultiThreadedExecutor
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import Image, CameraInfo
from cv_bridge import CvBridge


def load_camera_info(yaml_path, frame_id, scale=1.0):
    with open(yaml_path, "r") as f:
        data = yaml.safe_load(f)

    msg = CameraInfo()
    msg.header.frame_id = frame_id

    msg.width = int(int(data["image_width"]) * scale)
    msg.height = int(int(data["image_height"]) * scale)
    msg.distortion_model = data.get("distortion_model", "plumb_bob")

    k_raw = [float(x) for x in data["camera_matrix"]["data"]]
    msg.k = [k_raw[0] * scale, k_raw[1], k_raw[2] * scale,
             k_raw[3], k_raw[4] * scale, k_raw[5] * scale,
             k_raw[6], k_raw[7], k_raw[8]]

    msg.d = [float(x) for x in data["distortion_coefficients"]["data"]]
    msg.r = [float(x) for x in data["rectification_matrix"]["data"]]

    p_raw = [float(x) for x in data["projection_matrix"]["data"]]
    msg.p = [p_raw[0] * scale, p_raw[1], p_raw[2] * scale, p_raw[3],
             p_raw[4], p_raw[5] * scale, p_raw[6] * scale, p_raw[7],
             p_raw[8], p_raw[9], p_raw[10], p_raw[11]]

    return msg


class VideoToRos(Node):
    def __init__(self, video_path, camera_info_path, fps, loop, frame_id, scale=1.0):
        super().__init__("video_to_ros")

        self.cap = cv2.VideoCapture(video_path)
        if not self.cap.isOpened():
            raise RuntimeError(f"Cannot open video: {video_path}")

        self.bridge = CvBridge()
        self.loop = loop
        self.frame_id = frame_id

        # Use video's native FPS if user didn't override it
        native_fps = self.cap.get(cv2.CAP_PROP_FPS)
        if native_fps > 0 and fps == 30.0:
            self.target_hz = native_fps
        else:
            self.target_hz = fps

        self.camera_info = load_camera_info(camera_info_path, frame_id, scale)
        self.target_w = self.camera_info.width
        self.target_h = self.camera_info.height

        video_w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        video_h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.needs_resize = (video_w != self.target_w or video_h != self.target_h)

        best_effort = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=5,
        )

        self.image_pub = self.create_publisher(Image, "/image_raw", best_effort)
        self.info_pub = self.create_publisher(CameraInfo, "/camera_info", best_effort)

        # Thread-safe: latest frame ready for publishing
        self._lock = threading.Lock()
        self._latest_frame = None
        self._running = True

        # Dedicated reader thread for video decode
        self._reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._reader_thread.start()

        # Timer for publishing at target rate
        period = 1.0 / self.target_hz
        self._pub_timer = self.create_timer(period, self._publish_callback)
        self._t0 = time.perf_counter()
        self._frames_pub = 0

        self.get_logger().info(
            f"Video: {video_path} ({video_w}x{video_h} native={native_fps:.1f}fps) "
            f"-> {self.target_w}x{self.target_h}@{self.target_hz:.0f}Hz"
        )

    def _reader_loop(self):
        """Dedicated thread: read + resize + convert at target frame rate."""
        frame_period = 1.0 / self.target_hz
        while self._running and rclpy.ok():
            t_start = time.perf_counter()

            ok, frame_bgr = self.cap.read()
            if not ok:
                if self.loop:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                else:
                    break

            if self.needs_resize:
                frame_bgr = cv2.resize(
                    frame_bgr,
                    (self.target_w, self.target_h),
                    interpolation=cv2.INTER_NEAREST,
                )

            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

            with self._lock:
                self._latest_frame = frame_rgb

            elapsed = time.perf_counter() - t_start
            if elapsed < frame_period:
                time.sleep(frame_period - elapsed)

        self.get_logger().info("Reader thread stopped")

    def _publish_callback(self):
        """Timer callback: publish the latest preprocessed frame."""
        with self._lock:
            frame = self._latest_frame
            self._latest_frame = None

        if frame is None:
            return

        stamp = self.get_clock().now().to_msg()
        img_msg = self.bridge.cv2_to_imgmsg(frame, encoding="rgb8")
        img_msg.header.stamp = stamp
        img_msg.header.frame_id = self.frame_id

        self.camera_info.header.stamp = stamp
        self.image_pub.publish(img_msg)
        self.info_pub.publish(self.camera_info)

        self._frames_pub += 1
        elapsed = time.perf_counter() - self._t0
        if elapsed >= 5.0:
            actual_hz = self._frames_pub / elapsed
            self.get_logger().info(
                f"Publishing at {actual_hz:.1f} Hz (target {self.target_hz:.0f} Hz)"
            )
            self._t0 = time.perf_counter()
            self._frames_pub = 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True)
    parser.add_argument("--camera-info", required=True)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--frame-id", default="aim_camera_optical_frame")
    parser.add_argument("--scale", type=float, default=0.5,
                        help="Resolution scale factor (default: 0.5, so 1440x1080 → 720x540)")

    args = parser.parse_args()

    rclpy.init()
    node = VideoToRos(
        video_path=args.video,
        camera_info_path=args.camera_info,
        fps=args.fps,
        loop=args.loop,
        frame_id=args.frame_id,
        scale=args.scale,
    )
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    executor.spin()


if __name__ == "__main__":
    main()
