import base64
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import Image

import video


def test_storyboard(*_args):
    with io.BytesIO() as buffer:
        Image.new("RGB", (512, 512), "navy").save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()


def run_interrupted_job(root):
    def wait_during_render(*_args):
        (root.parent / "encoding").touch()
        threading.Event().wait()

    video.render_mp4 = wait_during_render
    queue = video.VideoQueue(root)
    queue.submit("Synthetic recovery test", video.VideoOptions(3, "256x256", 12, "low"), test_storyboard)
    threading.Event().wait()


class VideoQueueRecovery(unittest.TestCase):
    def test_job_and_completed_clip_survive_process_kill(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "videos"
            worker = subprocess.Popen([sys.executable, __file__, "interrupted-worker", str(root)])
            try:
                deadline = time.monotonic() + 15
                while not (root.parent / "encoding").exists():
                    if worker.poll() is not None or time.monotonic() >= deadline:
                        self.fail("Worker did not reach the encoding checkpoint")
                    time.sleep(0.05)
            finally:
                worker.kill()
                worker.wait(timeout=5)

            manifest = next(root.glob("video_*/job.json"))
            job_id = manifest.parent.name
            self.assertEqual(json.loads(manifest.read_text())["status"], "in_progress")

            def unexpected_upstream_call(*_args):
                self.fail("A saved storyboard should be reused")

            recovered = video.VideoQueue(root)
            recovered.resume(unexpected_upstream_call)
            recovered.close()

            reopened = video.VideoQueue(root)
            try:
                self.assertEqual(reopened.get(job_id)["status"], "completed")
                status, file = reopened.open_content(job_id)
                self.assertEqual(status, "completed")
                with file:
                    self.assertIn(b"ftyp", file.read(16))
                self.assertIsNone(json.loads(manifest.read_text())["prompt"])
                self.assertFalse((manifest.parent / "storyboard.png").exists())
            finally:
                reopened.close()


if __name__ == "__main__" and sys.argv[1:2] == ["interrupted-worker"]:
    run_interrupted_job(Path(sys.argv[2]))
