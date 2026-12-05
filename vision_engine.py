import math
import threading
import time

import cv2
import mediapipe as mp

from pathlib import Path
from mediapipe.tasks import python
from mediapipe.tasks.python import vision


class VisionEngine:

    def __init__(self):
        print("Loading VisionX AI models...")

        self.folder = Path("models")

        # MediaPipe hand tracking
        hand_options = vision.HandLandmarkerOptions(
            base_options=python.BaseOptions(
                model_asset_path=str(
                    self.folder / "hand_landmarker.task"
                )
            ),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2
        )

        self.hands = vision.HandLandmarker.create_from_options(
            hand_options
        )

        # MediaPipe pose tracking
        pose_options = vision.PoseLandmarkerOptions(
            base_options=python.BaseOptions(
                model_asset_path=str(
                    self.folder / "pose_landmarker_lite.task"
                )
            ),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=2
        )

        self.pose = vision.PoseLandmarker.create_from_options(
            pose_options
        )

        self.features = {
            "hands": False,
            "pose": True
        }

        self.smoothing = "balanced"
        self.mirror_camera = False
        self.hide_landmarks = False
        self.max_fps = 30
        self.jpeg_quality = 85
        self.gesture_enabled = False
        self._camera_lock = threading.Lock()
        self._gesture_lock = threading.Lock()
        self.last_timestamp = 0
        self.frame_number = 0
        self._smoothing_history = {}
        self._gesture_candidate = None
        self._gesture_candidate_frames = 0
        self._gesture_stable_state = None
        self._gesture_last_seen = 0.0
        self._gesture_last_snapshot = 0.0
        self._gesture_event_id = 0
        self._gesture_action = None
        self.gesture_actions = {
            "palm_to_fist": "close_camera",
            "peace_sign": "snapshot"
        }

        print("VisionX AI models loaded!")

    def smooth_values(self, key, values):
        current = tuple(float(value) for value in values)
        alpha = {
            "off": 1.0,
            "balanced": 0.4,
            "strong": 0.22
        }[self.smoothing]
        previous = self._smoothing_history.get(key)

        if previous and self.frame_number - previous[0] <= 3 and len(previous[1]) == len(current):
            current = tuple(
                old * (1 - alpha) + new * alpha
                for old, new in zip(previous[1], current)
            )

        self._smoothing_history[key] = (self.frame_number, current)
        return current

    def set_gesture_enabled(self, enabled):
        with self._gesture_lock:
            self.gesture_enabled = enabled
            self._clear_gesture_state()

    def set_gesture_actions(self, actions):
        with self._gesture_lock:
            self.gesture_actions = dict(actions)
            self._clear_gesture_state()

    def _clear_gesture_state(self):
        self._gesture_candidate = None
        self._gesture_candidate_frames = 0
        self._gesture_stable_state = None
        self._gesture_last_seen = 0.0

    def get_gesture_event(self, after=None):
        with self._gesture_lock:
            if after is not None and self._gesture_event_id > after:
                return {"id": self._gesture_event_id, "action": self._gesture_action}
            return {"id": self._gesture_event_id, "action": None}

    @staticmethod
    def classify_hand_gesture(landmarks):
        wrist = landmarks[0]
        extended_fingers = []
        for tip_index, joint_index in ((8, 6), (12, 10), (16, 14), (20, 18)):
            tip = landmarks[tip_index]
            joint = landmarks[joint_index]
            tip_distance = math.hypot(tip.x - wrist.x, tip.y - wrist.y)
            joint_distance = math.hypot(joint.x - wrist.x, joint.y - wrist.y)
            extended_fingers.append(tip_distance > joint_distance * 1.1)

        if extended_fingers == [True, True, False, False]:
            return "peace"
        if sum(extended_fingers) >= 3:
            return "palm"
        if sum(extended_fingers) <= 1:
            return "not_palm"
        return None

    def update_hand_gesture(self, landmarks):
        now = time.monotonic()
        with self._gesture_lock:
            if not self.gesture_enabled:
                self._clear_gesture_state()
                return

            if self._gesture_last_seen and now - self._gesture_last_seen > 0.5:
                self._clear_gesture_state()

            if not landmarks:
                return

            self._gesture_last_seen = now
            state = self.classify_hand_gesture(landmarks)
            if state is None:
                self._gesture_candidate = None
                self._gesture_candidate_frames = 0
                return

            if state == self._gesture_candidate:
                self._gesture_candidate_frames += 1
            else:
                self._gesture_candidate = state
                self._gesture_candidate_frames = 1

            if self._gesture_candidate_frames < 3 or state == self._gesture_stable_state:
                return

            previous_state = self._gesture_stable_state
            action = None
            if state == "peace":
                action = self.gesture_actions["peace_sign"]
            elif previous_state == "palm" and state == "not_palm":
                action = self.gesture_actions["palm_to_fist"]
            self._gesture_stable_state = state

            if action != "none" and (
                action != "snapshot" or now - self._gesture_last_snapshot >= 2
            ):
                self._gesture_event_id += 1
                self._gesture_action = action
                if action == "snapshot":
                    self._gesture_last_snapshot = now

    def draw_landmarks(self, frame, landmarks, connections, history_key):
        if self.hide_landmarks:
            return

        height, width = frame.shape[:2]
        coordinates = []
        for landmark in landmarks:
            coordinates.extend((landmark.x * width, landmark.y * height))

        smoothed = self.smooth_values(history_key, coordinates)
        points = [
            (int(smoothed[index]), int(smoothed[index + 1]))
            for index in range(0, len(smoothed), 2)
        ]

        for start, end in connections:
            cv2.line(
                frame,
                points[start],
                points[end],
                (0, 255, 0),
                2
            )

        for point in points:
            cv2.circle(
                frame,
                point,
                3,
                (0, 200, 255),
                -1
            )

    def generate_frames(self, height=480):
        with self._camera_lock:
            yield from self._generate_frames(height)

    def _generate_frames(self, height):
        camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

        width = round(height * 16 / 9)
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

        if not camera.isOpened():
            camera.release()
            raise RuntimeError("Could not open webcam")

        hand_connections = [
            (0,1),(1,2),(2,3),(3,4),
            (0,5),(5,6),(6,7),(7,8),
            (5,9),(9,10),(10,11),(11,12),
            (9,13),(13,14),(14,15),(15,16),
            (13,17),(17,18),(18,19),(19,20),
            (0,17)
        ]

        pose_connections = [
            (11,12),(11,13),(13,15),(12,14),(14,16),
            (11,23),(12,24),(23,24),
            (23,25),(25,27),(27,29),(29,31),
            (24,26),(26,28),(28,30),(30,32)
        ]

        try:
            while True:
                frame_started = time.monotonic()

                success, frame = camera.read()

                if not success:
                    break

                if self.mirror_camera:
                    frame = cv2.flip(frame, 1)

                self.frame_number += 1
                if self.frame_number % 120 == 0:
                    self._smoothing_history = {
                        key: value
                        for key, value in self._smoothing_history.items()
                        if self.frame_number - value[0] <= 120
                    }

                frame = cv2.resize(frame, (width, height))

                rgb = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB
                )

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb
                )

                timestamp = int(time.time() * 1000)

                if timestamp <= self.last_timestamp:
                    timestamp = self.last_timestamp + 1

                self.last_timestamp = timestamp

                # HAND TRACKING
                if self.features["hands"]:

                    hand_results = self.hands.detect_for_video(
                        mp_image,
                        timestamp
                    )
                    self.update_hand_gesture(
                        hand_results.hand_landmarks[0] if hand_results.hand_landmarks else None
                    )

                    for index, hand in enumerate(hand_results.hand_landmarks):
                        self.draw_landmarks(
                            frame,
                            hand,
                            hand_connections,
                            ("hands", index)
                        )
                else:
                    self.update_hand_gesture(None)

                # POSE DETECTION
                if self.features["pose"]:

                    pose_results = self.pose.detect_for_video(
                        mp_image,
                        timestamp
                    )

                    for index, person in enumerate(pose_results.pose_landmarks):
                        self.draw_landmarks(
                            frame,
                            person,
                            pose_connections,
                            ("pose", index)
                        )

                success, buffer = cv2.imencode(
                    ".jpg",
                    frame,
                    [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality]
                )

                if not success:
                    continue

                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n"
                    + buffer.tobytes()
                    + b"\r\n"
                )

                frame_delay = 1 / self.max_fps - (time.monotonic() - frame_started)
                if frame_delay > 0:
                    time.sleep(frame_delay)

        finally:
            camera.release()

            print("VisionX AI camera stopped.")

    def close(self):
        self.hands.close()
        self.pose.close()