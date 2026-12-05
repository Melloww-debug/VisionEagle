import json
from pathlib import Path

from flask import Flask, render_template, Response, jsonify, request
from vision_engine import VisionEngine

app = Flask(__name__)

print("Starting VisionX AI...")

engine = VisionEngine()

SHORTCUT_ACTIONS = {
    "none",
    "snapshot",
    "close_camera",
    "toggle_pose"
}
DEFAULT_SHORTCUT_SETTINGS = {
    "camera_key": "c",
    "settings_key": "q",
    "gesture_enabled": False,
    "gesture_actions": {
        "palm_to_fist": "close_camera",
        "peace_sign": "snapshot"
    }
}
SHORTCUT_SETTINGS_PATH = Path(app.instance_path) / "shortcuts.json"


def load_shortcut_settings():
    if not SHORTCUT_SETTINGS_PATH.exists():
        return {
            **DEFAULT_SHORTCUT_SETTINGS,
            "gesture_actions": dict(DEFAULT_SHORTCUT_SETTINGS["gesture_actions"])
        }

    settings = json.loads(SHORTCUT_SETTINGS_PATH.read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError("Saved shortcut settings must be an object.")
    camera_key = settings.get("camera_key")
    settings_key = settings.get("settings_key")
    gesture_enabled = settings.get("gesture_enabled")
    gesture_actions = settings.get("gesture_actions")
    if isinstance(gesture_actions, dict):
        gesture_actions = {
            gesture: "none" if action == "toggle_human" else action
            for gesture, action in gesture_actions.items()
        }
    if not valid_shortcut_key(camera_key) or not valid_shortcut_key(settings_key) or camera_key == settings_key:
        raise ValueError("Saved keyboard shortcuts must be different single letters.")
    if not isinstance(gesture_enabled, bool):
        raise ValueError("Saved gesture_enabled setting must be true or false.")
    if not valid_gesture_actions(gesture_actions):
        raise ValueError("Saved hand gesture actions are invalid.")

    return {
        "camera_key": camera_key,
        "settings_key": settings_key,
        "gesture_enabled": gesture_enabled,
        "gesture_actions": dict(gesture_actions)
    }


def valid_shortcut_key(key):
    return isinstance(key, str) and len(key) == 1 and key.isascii() and key.isalpha()


def valid_gesture_actions(actions):
    return (
        isinstance(actions, dict) and
        set(actions) == {"palm_to_fist", "peace_sign"} and
        all(
            isinstance(action, str) and action in SHORTCUT_ACTIONS
            for action in actions.values()
        )
    )


def save_shortcut_settings(settings):
    SHORTCUT_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = SHORTCUT_SETTINGS_PATH.with_suffix(".tmp")
    temporary_path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary_path.replace(SHORTCUT_SETTINGS_PATH)


shortcut_settings = load_shortcut_settings()
engine.set_gesture_actions(shortcut_settings["gesture_actions"])
engine.set_gesture_enabled(shortcut_settings["gesture_enabled"])
engine.features["hands"] = shortcut_settings["gesture_enabled"]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/video_feed")
def video_feed():
    height = request.args.get("height", default=480, type=int)
    if height not in (480, 720, 1080):
        return jsonify({"error": "Unsupported video height"}), 400

    return Response(
        engine.generate_frames(height),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


@app.route("/toggle/<feature>", methods=["POST"])
def toggle_feature(feature):

    if feature not in engine.features:
        return jsonify({"error": "Unknown feature"}), 404

    data = request.get_json(silent=True) or {}
    enabled = data.get("enabled")

    if not isinstance(enabled, bool):
        return jsonify({"error": "Expected enabled: true or false"}), 400

    engine.features[feature] = enabled

    return jsonify({
        "feature": feature,
        "enabled": enabled
    })


@app.route("/status")
def status():
    return jsonify(engine.features)


@app.route("/settings/shortcuts", methods=["GET", "POST"])
def shortcut_settings_route():
    if request.method == "GET":
        return jsonify({
            "camera_key": shortcut_settings["camera_key"],
            "settings_key": shortcut_settings["settings_key"],
            "gesture_actions": shortcut_settings["gesture_actions"]
        })

    data = request.get_json(silent=True) or {}
    camera_key = data.get("camera_key")
    settings_key = data.get("settings_key")
    gesture_actions = data.get("gesture_actions")
    if not valid_shortcut_key(camera_key) or not valid_shortcut_key(settings_key):
        return jsonify({"error": "Keyboard shortcuts must be single letters."}), 400
    camera_key = camera_key.lower()
    settings_key = settings_key.lower()
    if camera_key == settings_key:
        return jsonify({"error": "Camera and settings shortcuts must use different keys."}), 400
    if not valid_gesture_actions(gesture_actions):
        return jsonify({"error": "Choose a valid action for each hand gesture."}), 400

    updated_settings = {
        **shortcut_settings,
        "camera_key": camera_key,
        "settings_key": settings_key,
        "gesture_actions": dict(gesture_actions)
    }
    save_shortcut_settings(updated_settings)
    shortcut_settings.update(updated_settings)
    engine.set_gesture_actions(gesture_actions)
    return jsonify({
        "camera_key": shortcut_settings["camera_key"],
        "settings_key": shortcut_settings["settings_key"],
        "gesture_actions": shortcut_settings["gesture_actions"]
    })


@app.route("/settings/performance", methods=["GET", "POST"])
def performance_settings():
    if request.method == "GET":
        return jsonify({
            "smoothing": engine.smoothing,
            "max_fps": engine.max_fps,
            "jpeg_quality": engine.jpeg_quality
        })

    data = request.get_json(silent=True) or {}
    smoothing = data.get("smoothing")
    max_fps = data.get("max_fps")
    jpeg_quality = data.get("jpeg_quality")
    if smoothing not in ("off", "balanced", "strong"):
        return jsonify({"error": "Unsupported smoothing level"}), 400
    if type(max_fps) is not int or max_fps not in (10, 15, 30):
        return jsonify({"error": "Unsupported processing frame rate"}), 400
    if type(jpeg_quality) is not int or jpeg_quality not in (50, 65, 75, 85, 95):
        return jsonify({"error": "Unsupported JPEG quality"}), 400

    engine.smoothing = smoothing
    engine.max_fps = max_fps
    engine.jpeg_quality = jpeg_quality
    return jsonify({
        "smoothing": smoothing,
        "max_fps": max_fps,
        "jpeg_quality": engine.jpeg_quality
    })


@app.route("/settings/camera", methods=["GET", "POST"])
def camera_settings():
    if request.method == "GET":
        return jsonify({"mirror": engine.mirror_camera})

    data = request.get_json(silent=True) or {}
    mirror = data.get("mirror")
    if not isinstance(mirror, bool):
        return jsonify({"error": "Expected mirror: true or false"}), 400

    engine.mirror_camera = mirror
    return jsonify({"mirror": mirror})


@app.route("/settings/ai", methods=["GET", "POST"])
def ai_settings():
    if request.method == "GET":
        return jsonify({
            "hide_landmarks": engine.hide_landmarks,
            "gesture_enabled": engine.gesture_enabled
        })

    data = request.get_json(silent=True) or {}
    hide_landmarks = data.get("hide_landmarks")
    gesture_enabled = data.get("gesture_enabled")
    if not isinstance(hide_landmarks, bool):
        return jsonify({"error": "Expected hide_landmarks: true or false"}), 400
    if not isinstance(gesture_enabled, bool):
        return jsonify({"error": "Expected gesture_enabled: true or false"}), 400

    updated_shortcuts = dict(shortcut_settings)
    updated_shortcuts["gesture_enabled"] = gesture_enabled
    save_shortcut_settings(updated_shortcuts)
    shortcut_settings.update(updated_shortcuts)
    engine.hide_landmarks = hide_landmarks
    engine.features["hands"] = gesture_enabled
    if engine.gesture_enabled != gesture_enabled:
        engine.set_gesture_enabled(gesture_enabled)
    return jsonify({
        "hide_landmarks": engine.hide_landmarks,
        "gesture_enabled": engine.gesture_enabled
    })


@app.route("/gesture-events")
def gesture_events():
    after = request.args.get("after", default=None, type=int)
    return jsonify(engine.get_gesture_event(after))


if __name__ == "__main__":
    print("VisionX AI server ready!")
    print("Open http://127.0.0.1:5000")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        threaded=True
    )