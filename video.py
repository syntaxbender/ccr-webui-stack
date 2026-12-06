import base64
import fcntl
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageOps


VIDEO_MODEL = os.environ.get("CCR_VIDEO_MODEL", "ccr-storyboard-video")
MAX_PENDING = int(os.environ.get("CCR_VIDEO_MAX_PENDING", "3"))
MAX_SAVED = int(os.environ.get("CCR_VIDEO_MAX_SAVED", "0"))


def sync_directory(path):
    descriptor = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def atomic_write(path, data):
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(path)
    sync_directory(path.parent)


def video_dimensions(size):
    if not isinstance(size, str) or not re.fullmatch(r"[0-9]{3,4}x[0-9]{3,4}", size):
        raise ValueError("Use a video size in WIDTHxHEIGHT pixels.")
    width, height = map(int, size.split("x"))
    if min(width, height) < 256 or max(width, height) > 1920 or width % 2 or height % 2:
        raise ValueError("Use even video dimensions between 256 and 1920 pixels per edge.")
    if max(width, height) > min(width, height) * 4 or width * height > 1920 * 1080:
        raise ValueError("Use a video aspect ratio up to 4:1 and at most 2,073,600 pixels.")
    return width, height


@dataclass(frozen=True)
class VideoOptions:
    seconds: int
    size: str
    fps: int
    storyboard_quality: str


@dataclass
class VideoJob:
    id: str
    path: Path
    options: VideoOptions
    created_at: int
    status: str = "queued"
    prompt: str | None = None

    def public(self):
        progress = {"queued": 0, "in_progress": 20, "completed": 100, "failed": 0}
        result = {
            "id": self.id, "object": "video", "model": VIDEO_MODEL, "seconds": str(self.options.seconds),
            "size": self.options.size, "fps": self.options.fps, "created_at": self.created_at, "status": self.status,
            "progress": progress[self.status],
        }
        if self.status == "failed":
            result["error"] = {"message": "The CCR storyboard could not be rendered as a video."}
        return result


class VideoQueue:
    def __init__(self, root=None):
        self.root = Path(root) if root else Path(tempfile.mkdtemp(prefix="ccr-videos-"))
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Only one service process may render from a volume at a time.
        self.root_lock = (self.root / ".lock").open("a")
        try:
            fcntl.flock(self.root_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.root_lock.close()
            raise
        self.jobs = {}
        self.lock = threading.Lock()
        self.worker = ThreadPoolExecutor(max_workers=1)
        for manifest in self.root.glob("video_*/job.json"):
            saved = json.loads(manifest.read_bytes())
            job = VideoJob(manifest.parent.name, manifest.parent / "clip.mp4", VideoOptions(**saved.pop("options")), **saved)
            self.jobs[job.id] = job

    def save(self, job):
        state = {"options": asdict(job.options), "created_at": job.created_at, "status": job.status, "prompt": job.prompt}
        atomic_write(job.path.parent / "job.json", json.dumps(state).encode())

    def resume(self, generate_image):
        with self.lock:
            for job in sorted(self.jobs.values(), key=lambda item: item.created_at):
                if job.path.is_file() and job.status in ("queued", "in_progress"):
                    self.finish(job, "completed")
                elif job.status in ("queued", "in_progress"):
                    job.status = "queued"
                    self.save(job)
                    self.worker.submit(self.render, job, generate_image)
                elif job.status == "completed" and not job.path.is_file():
                    self.finish(job, "failed")
                else:
                    self.clean_job_files(job)

    def finish(self, job, status):
        job.status = status
        job.prompt = None
        self.save(job)
        self.clean_job_files(job)

    def clean_job_files(self, job):
        for name in ("reference.txt", "storyboard.png", "clip.partial.mp4"):
            (job.path.parent / name).unlink(missing_ok=True)

    def close(self):
        self.worker.shutdown()
        self.root_lock.close()

    def submit(self, prompt, options, generate_image, reference=None):
        with self.lock:
            pending = sum(job.status in ("queued", "in_progress") for job in self.jobs.values())
            if pending >= MAX_PENDING:
                return None
            job_id = f"video_{uuid.uuid4().hex}"
            job_path = self.root / job_id
            job_path.mkdir(mode=0o700)
            job = VideoJob(job_id, job_path / "clip.mp4", options, int(time.time()), prompt=prompt)
            if reference:
                atomic_write(job_path / "reference.txt", reference.encode())
            self.save(job)
            sync_directory(self.root)
            self.jobs[job.id] = job
            self.worker.submit(self.render, job, generate_image)
            return job.public()

    def get(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            return job.public() if job else None

    def open_content(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
            if not job:
                return "missing", None
            if job.status != "completed":
                return job.status, None
            return "completed", job.path.open("rb")

    def render(self, job, generate_image):
        with self.lock:
            job.status = "in_progress"
            self.save(job)
        partial = job.path.parent / "clip.partial.mp4"
        try:
            direction = (
                "Create a storyboard for one short animation as exactly four equal edge-to-edge panels, "
                "in a clean 2-by-2 grid without any gutters, text, panel borders, or titles. "
                "They are four consecutive frames in reading order, top left first and bottom right last. "
                "Keep the same framing, subject, lighting, and background in every panel. "
                "Show a small, coherent progression of movement from panel to panel. "
                f"The requested scene is: {job.prompt}"
            )
            width, height = video_dimensions(job.options.size)
            sheet_size = "1536x1024" if width >= height else "1024x1536"
            storyboard = job.path.parent / "storyboard.png"
            if not storyboard.is_file():
                reference_path = job.path.parent / "reference.txt"
                references = [reference_path.read_text()] if reference_path.is_file() else []
                if references:
                    direction += " Use the reference image to match the opening frame and maintain its appearance."
                encoded = generate_image(
                    direction,
                    {"size": sheet_size, "quality": job.options.storyboard_quality, "output_format": "png"},
                    references,
                )
                atomic_write(storyboard, base64.b64decode(encoded, validate=True))
            with Image.open(storyboard) as image:
                x, y = image.width // 2, image.height // 2
                boxes = [(0, 0, x, y), (x, 0, 2*x, y), (0, y, x, 2*y), (x, y, 2*x, 2*y)]
                frames = [ImageOps.fit(image.crop(box).convert("RGB"), (width, height), Image.Resampling.LANCZOS) for box in boxes]
            partial.unlink(missing_ok=True)
            render_mp4(frames, width, height, job.options.seconds, job.options.fps, partial)
            with partial.open("rb") as file:
                os.fsync(file.fileno())
            partial.replace(job.path)
            sync_directory(job.path.parent)
        except Exception as error:
            with self.lock:
                self.finish(job, "failed")
            print(f"Video job {job.id} failed: {type(error).__name__}", flush=True)
        else:
            with self.lock:
                self.finish(job, "completed")
                if MAX_SAVED > 0:
                    finished = sorted(
                        (item for item in self.jobs.values() if item.status in ("completed", "failed")),
                        key=lambda item: item.created_at,
                    )
                    for expired in finished[:-MAX_SAVED]:
                        shutil.rmtree(expired.path.parent)
                        del self.jobs[expired.id]


def render_mp4(frames, width, height, seconds, fps, destination):
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-video_size", f"{width}x{height}", "-framerate", str(fps), "-i", "pipe:0",
        "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-preset", "veryfast",
        "-crf", "22", "-movflags", "+faststart", "-an", str(destination),
    ]
    frame_count = seconds * fps
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            for index in range(frame_count):
                position = index * (len(frames) - 1) / (frame_count - 1)
                scene = min(int(position), len(frames) - 2)
                fraction = position - scene
                eased = fraction * fraction * (3 - 2 * fraction)
                frame = Image.blend(frames[scene], frames[scene + 1], eased)
                process.stdin.write(frame.tobytes())
            process.stdin.close()
            if process.wait(timeout=30) != 0:
                raise RuntimeError("FFmpeg could not encode the storyboard.")
        except Exception:
            process.kill()
            raise
