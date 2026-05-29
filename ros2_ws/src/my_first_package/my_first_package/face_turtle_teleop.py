import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node


class MjpegCamera:
    def __init__(self, url):
        self.stream = urllib.request.urlopen(url, timeout=5)
        self.buffer = b''

    def isOpened(self):
        return True

    def read(self):
        while True:
            chunk = self.stream.read(4096)
            if not chunk:
                return False, None
            self.buffer += chunk

            start = self.buffer.find(b'\xff\xd8')
            end = self.buffer.find(b'\xff\xd9', start + 2)
            if start == -1 or end == -1:
                if len(self.buffer) > 2_000_000:
                    self.buffer = self.buffer[-200_000:]
                continue

            jpg = self.buffer[start:end + 2]
            self.buffer = self.buffer[end + 2:]
            frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
            return frame is not None, frame

    def release(self):
        self.stream.close()


class FaceTurtleTeleop(Node):
    def __init__(self):
        super().__init__('face_turtle_teleop')

        self.declare_parameter('camera_index', 0)
        self.declare_parameter('camera_url', '')
        self.declare_parameter('cmd_vel_topic', '/turtle1/cmd_vel')
        self.declare_parameter('deadband', 0.08)
        self.declare_parameter('linear_gain', 1.4)
        self.declare_parameter('angular_gain', 2.8)
        self.declare_parameter('max_linear', 1.8)
        self.declare_parameter('max_angular', 2.8)
        self.declare_parameter('lost_timeout', 0.5)
        self.declare_parameter('invert_x', False)
        self.declare_parameter('invert_y', False)
        self.declare_parameter('show_debug', False)
        self.declare_parameter('cascade_path', '')

        cmd_vel_topic = self.get_parameter('cmd_vel_topic').value
        self.cmd_pub = self.create_publisher(Twist, cmd_vel_topic, 10)

        camera_url = self.get_parameter('camera_url').value
        camera_index = int(self.get_parameter('camera_index').value)
        if camera_url.startswith(('http://', 'https://')):
            source = camera_url
            self.cap = MjpegCamera(camera_url)
        else:
            source = camera_url if camera_url else camera_index
            self.cap = cv2.VideoCapture(source)
        if not self.cap.isOpened():
            raise RuntimeError(
                f'Could not open camera source {source!r}. '
                'On Docker Desktop for Mac, pass a camera stream with camera_url.'
            )

        cascade_path = self.find_cascade_path()
        self.face_cascade = cv2.CascadeClassifier(cascade_path)
        if self.face_cascade.empty():
            raise RuntimeError(f'Could not load Haar cascade: {cascade_path}')

        self.last_face_time = 0.0
        self.timer = self.create_timer(1.0 / 30.0, self.process_frame)
        self.get_logger().info(f'Publishing face-based turtle commands to {cmd_vel_topic}')

    def process_frame(self):
        ok, frame = self.cap.read()
        if not ok:
            self.stop_turtle()
            self.get_logger().warning('Camera frame read failed.')
            return

        height, width = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)
        faces = self.face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(60, 60),
        )

        twist = Twist()
        face = self.pick_largest_face(faces)
        if face is not None:
            x, y, w, h = face
            face_cx = x + w / 2.0
            face_cy = y + h / 2.0

            err_x = (face_cx - width / 2.0) / (width / 2.0)
            err_y = (height / 2.0 - face_cy) / (height / 2.0)
            if bool(self.get_parameter('invert_x').value):
                err_x *= -1.0
            if bool(self.get_parameter('invert_y').value):
                err_y *= -1.0
            err_x = self.apply_deadband(err_x)
            err_y = self.apply_deadband(err_y)

            linear_gain = float(self.get_parameter('linear_gain').value)
            angular_gain = float(self.get_parameter('angular_gain').value)
            max_linear = float(self.get_parameter('max_linear').value)
            max_angular = float(self.get_parameter('max_angular').value)

            twist.linear.x = self.clamp(linear_gain * err_y, -max_linear, max_linear)
            twist.angular.z = self.clamp(-angular_gain * err_x, -max_angular, max_angular)
            self.last_face_time = time.monotonic()

            self.draw_debug(frame, face, err_x, err_y, twist)
        elif time.monotonic() - self.last_face_time > float(self.get_parameter('lost_timeout').value):
            self.stop_turtle()

        if face is not None:
            self.cmd_pub.publish(twist)

        if bool(self.get_parameter('show_debug').value):
            cv2.imshow('face_turtle_teleop', frame)
            cv2.waitKey(1)

    @staticmethod
    def pick_largest_face(faces):
        if len(faces) == 0:
            return None
        return max(faces, key=lambda item: item[2] * item[3])

    def apply_deadband(self, value):
        deadband = float(self.get_parameter('deadband').value)
        return 0.0 if abs(value) < deadband else value

    def find_cascade_path(self):
        configured_path = str(self.get_parameter('cascade_path').value)
        candidates = []
        if configured_path:
            candidates.append(configured_path)
        if hasattr(cv2, 'data') and hasattr(cv2.data, 'haarcascades'):
            candidates.append(str(Path(cv2.data.haarcascades) / 'haarcascade_frontalface_default.xml'))
        candidates.extend([
            '/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml',
            '/usr/share/opencv/haarcascades/haarcascade_frontalface_default.xml',
        ])

        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                return candidate

        raise RuntimeError(
            'Could not find haarcascade_frontalface_default.xml. '
            'Install opencv-data or pass -p cascade_path:=/path/to/xml.'
        )

    @staticmethod
    def clamp(value, low, high):
        return max(low, min(high, value))

    @staticmethod
    def draw_debug(frame, face, err_x, err_y, twist):
        height, width = frame.shape[:2]
        center = (width // 2, height // 2)
        x, y, w, h = face
        face_center = (int(x + w / 2), int(y + h / 2))

        cv2.line(frame, (center[0], 0), (center[0], height), (80, 180, 255), 1)
        cv2.line(frame, (0, center[1]), (width, center[1]), (80, 180, 255), 1)
        cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 220, 120), 2)
        cv2.circle(frame, face_center, 5, (0, 220, 120), -1)
        cv2.arrowedLine(frame, center, face_center, (0, 220, 120), 2)
        cv2.putText(
            frame,
            f'err=({err_x:+.2f}, {err_y:+.2f}) lin={twist.linear.x:+.2f} ang={twist.angular.z:+.2f}',
            (12, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    def stop_turtle(self):
        self.cmd_pub.publish(Twist())

    def destroy_node(self):
        self.stop_turtle()
        if hasattr(self, 'cap'):
            self.cap.release()
        cv2.destroyAllWindows()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = FaceTurtleTeleop()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
