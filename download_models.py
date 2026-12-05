from pathlib import Path
from urllib.request import urlretrieve

models = {
    "hand_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/"
        "hand_landmarker/hand_landmarker/float16/1/"
        "hand_landmarker.task"
    ),
    "pose_landmarker_lite.task": (
        "https://storage.googleapis.com/mediapipe-models/"
        "pose_landmarker/pose_landmarker_lite/float16/1/"
        "pose_landmarker_lite.task"
    )
}

folder = Path("models")
folder.mkdir(exist_ok=True)

for filename, url in models.items():
    destination = folder / filename

    if destination.exists():
        print(f"{filename} already exists!")
    else:
        print(f"Downloading {filename}...")
        urlretrieve(url, destination)
        print(f"{filename} downloaded!")

print("VisionX AI models ready!")