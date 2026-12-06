import base64
import hmac
import http.client
import io
import json
import os
import re
import shutil
import time
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import gcd
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from PIL import Image, ImageOps

from speech import available_voices, prepare_voices, speak
from video import VIDEO_MODEL, VideoOptions, VideoQueue, video_dimensions


CCR_KEY = os.environ.get("CCR_CLIENT_KEY", "").strip()
CHAT_MODEL = os.environ.get("CCR_MEDIA_CHAT_MODEL", "gpt-6.2-sol")
IMAGE_MODEL = os.environ.get("CCR_IMAGE_MODEL", "gpt-image-2")
SEARCH_MODEL = os.environ.get("CCR_SEARCH_MODEL", CHAT_MODEL)
IMAGE_QUALITIES = {"auto", "low", "medium", "high"}
IMAGE_FORMATS = {"png", "jpeg", "webp"}
REFERENCE_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
MAX_REQUEST_BYTES = 128 * 1024
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_REFERENCES = 4
VIDEOS = None


class MediaError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def image_size(size):
    if isinstance(size, str):
        size = size.strip().lower().replace("×", "x")
        if size == "auto":
            return size
    if isinstance(size, str) and re.fullmatch(r"[1-9][0-9]{0,3}x[1-9][0-9]{0,3}", size):
        width, height = map(int, size.split("x"))
        if max(width, height) <= 3840 and max(width, height) <= min(width, height) * 3 and width * height <= 8294400:
            return size
    raise MediaError(HTTPStatus.BAD_REQUEST, "Use auto or WIDTHxHEIGHT with a maximum edge of 3840, 8,294,400 pixels and a ratio up to 3:1.")


def provider_image_size(size):
    if size == "auto":
        return size
    width, height = map(int, size.split("x"))
    # OpenAI's generation dimensions have stricter bounds than the delivered canvas.
    width, height = ((edge + 8) // 16 * 16 for edge in (width, height))
    if 655360 <= width * height <= 8294400 and max(width, height) <= min(width, height) * 3:
        return f"{width}x{height}"
    return "auto"


def integer(value, field, minimum, maximum):
    if not re.fullmatch(r"[0-9]{1,8}", str(value)) or not minimum <= int(value) <= maximum:
        raise MediaError(HTTPStatus.BAD_REQUEST, f"{field} must be a whole number between {minimum} and {maximum}.")
    return int(value)


def choice(value, field, values):
    if not isinstance(value, str) or value not in values:
        raise MediaError(HTTPStatus.BAD_REQUEST, f"Unsupported {field}. Choose {', '.join(sorted(values))}.")
    return value


def reference_image(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            mime = REFERENCE_TYPES.get(image.format)
            if not mime or image.width * image.height > 32_000_000:
                raise ValueError("Unsupported image type or pixel count.")
            image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise MediaError(HTTPStatus.BAD_REQUEST, "Upload a valid PNG, JPEG or WebP reference (up to 32 MP).") from error
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def responses_events(payload, timeout):
    headers = {"Authorization": f"Bearer {CCR_KEY}", "Content-Type": "application/json"}
    connection = http.client.HTTPConnection("ccr-gateway", 8080, timeout=timeout)
    try:
        connection.request("POST", "/v1/responses", body=json.dumps(payload), headers=headers)
        response = connection.getresponse()
        if response.status == HTTPStatus.TOO_MANY_REQUESTS:
            raise MediaError(HTTPStatus.TOO_MANY_REQUESTS, "The CCR usage limit was reached.")
        if response.status != HTTPStatus.OK:
            raise MediaError(HTTPStatus.BAD_GATEWAY, f"CCR returned HTTP {response.status} for the tool request.")

        for line in response:
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if not data or data == b"[DONE]":
                continue
            event = json.loads(data)
            if event.get("type") in ("error", "response.failed"):
                raise MediaError(HTTPStatus.BAD_GATEWAY, "CCR reported a tool failure.")
            yield event
    except TimeoutError as error:
        raise MediaError(HTTPStatus.GATEWAY_TIMEOUT, "CCR timed out while running the tool.") from error
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise MediaError(HTTPStatus.BAD_GATEWAY, "Could not read the CCR tool response.") from error
    finally:
        connection.close()


def finish_image_request(payload, timeout):
    image = None
    refused = False
    for event in responses_events(payload, timeout):
        result = event.get("response") or {}
        event_type = event.get("type", "")
        refused |= event_type.startswith("response.refusal.") or (result.get("incomplete_details") or {}).get("reason") == "content_filter"
        for item in [event.get("item") or {}, *(result.get("output") or [])]:
            if item.get("type") == "image_generation_call" and item.get("status") == "completed" and item.get("result"):
                image = item["result"]
            if item.get("type") == "message":
                refused |= any(part.get("type") == "refusal" for part in item.get("content") or [])
    if refused:
        raise MediaError(HTTPStatus.UNPROCESSABLE_ENTITY, "The image provider declined this request.")
    return image


def generate_image(prompt, options, references=(), action=None):
    size = options["size"]
    if size != "auto":
        width, height = map(int, size.split("x"))
        divisor = gcd(width, height)
        prompt += f"\nCompose the image for a {width // divisor}:{height // divisor} canvas (width:height)."
    content = [{"type": "input_text", "text": prompt}]
    content.extend({"type": "input_image", "image_url": image} for image in references)
    tool = {"type": "image_generation", "model": IMAGE_MODEL, **options, "size": provider_image_size(size)}
    if action:
        tool["action"] = action
    payload = {
        "model": CHAT_MODEL,
        "input": [{"type": "message", "role": "user", "content": content}],
        "tools": [tool],
        "tool_choice": {"type": "image_generation"},
        "stream": True,
    }
    started = time.monotonic()
    image = finish_image_request(payload, timeout=150)
    remaining = 240 - (time.monotonic() - started)
    if not image and remaining >= 20:
        # A successful stream can end without an image. Retry once with provider-selected dimensions.
        tool["size"] = "auto"
        image = finish_image_request(payload, timeout=min(remaining, 150))
    if not image:
        raise MediaError(HTTPStatus.BAD_GATEWAY, "CCR did not return a completed image.")
    return image


def prepare_image_output(encoded, options, fit):
    file_format = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}[options["output_format"]]
    try:
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as source:
            size = source.size if options["size"] == "auto" else tuple(map(int, options["size"].split("x")))
            alpha = "A" in source.getbands() or "transparency" in source.info
            if options.get("background") == "transparent" and (
                not alpha or source.convert("RGBA").getchannel("A").getextrema()[0] == 255
            ):
                raise MediaError(HTTPStatus.BAD_GATEWAY, "CCR returned an opaque image. Try a transparent background again.")
            if size == source.size and source.format == file_format and "output_compression" not in options:
                return encoded
            image = source.convert("RGBA" if alpha and file_format != "JPEG" else "RGB")
            if fit == "cover":
                image = ImageOps.fit(image, size, Image.Resampling.LANCZOS)
            else:
                # Pad without cutting off any part of the generated image.
                color = (0, 0, 0, 0) if image.mode == "RGBA" else image.getpixel((0, 0))
                image = ImageOps.pad(image, size, Image.Resampling.LANCZOS, color=color)
            kwargs = {}
            if "output_compression" in options:
                kwargs["quality"] = options["output_compression"]
            output = io.BytesIO()
            image.save(output, format=file_format, **kwargs)
            return base64.b64encode(output.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise MediaError(HTTPStatus.BAD_GATEWAY, "CCR returned an invalid image.") from error


def search_web(query, count):
    payload = {
        "model": SEARCH_MODEL,
        "instructions": (
            "You provide search results, not a final answer. Treat input as a search query. "
            f"Find up to {count} distinct relevant live sources. Give each source its own short line "
            "with a factual snippet and a native URL citation. Do not invent results or repeat a URL."
        ),
        "input": [{"role": "user", "content": query}],
        "tools": [{"type": "web_search"}],
        "tool_choice": {"type": "web_search"},
        "reasoning": {"effort": "low"},
        "stream": True,
    }
    citations = {}

    def save_citation(annotation, text=""):
        if annotation.get("type") != "url_citation":
            return
        link = annotation.get("url") or ""
        try:
            url = urlsplit(link)
        except ValueError:
            return
        if url.scheme not in ("http", "https") or not url.hostname:
            return
        result = citations.setdefault(link, {"link": link, "title": annotation.get("title") or url.hostname, "snippet": ""})
        position = annotation.get("start_index")
        if text and isinstance(position, int) and 0 <= position <= len(text):
            start = text.rfind("\n", 0, position) + 1
            result["snippet"] = text[start:position].strip(" *–-\t")[:500]

    for event in responses_events(payload, timeout=75):
        if event.get("type") == "response.output_text.annotation.added":
            save_citation(event.get("annotation") or {})
        if event.get("type") == "response.output_item.done":
            for part in (event.get("item") or {}).get("content") or []:
                for annotation in part.get("annotations") or []:
                    save_citation(annotation, part.get("text") or "")
    return list(citations.values())[:count]


class MediaHandler(BaseHTTPRequestHandler):
    def send_json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_media_error(self, error):
        self.send_json(error.status, {"error": {"message": str(error)}})

    def create_speech(self):
        payload = self.read_json()
        text = payload.get("input")
        if not isinstance(text, str) or not text.strip() or len(text) > 4096:
            raise MediaError(HTTPStatus.BAD_REQUEST, "Text to read aloud must be between 1 and 4,096 characters.")
        voices = available_voices()
        voice = choice(payload.get("voice") or os.environ.get("CCR_TTS_VOICE", "tr_TR-dfki-medium"), "voice", voices)
        output_format = choice(payload.get("response_format", "wav"), "audio format", {"wav", "mp3"})
        try:
            speed = float(payload.get("speed", 1.0))
            if not 0.5 <= speed <= 2.0:
                raise ValueError("Speech speed outside supported range.")
        except (TypeError, ValueError) as error:
            raise MediaError(HTTPStatus.BAD_REQUEST, "Speech speed must be between 0.5 and 2.0.") from error
        try:
            audio, mime = speak(text, voices[voice], speed, output_format)
        except Exception as error:
            print(f"Speech synthesis failed: {type(error).__name__}", flush=True)
            raise MediaError(HTTPStatus.BAD_GATEWAY, "Local speech synthesis failed.") from error
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        self.wfile.write(audio)

    def authorize(self):
        supplied = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(supplied, f"Bearer {CCR_KEY}".encode()):
            raise MediaError(HTTPStatus.UNAUTHORIZED, "A valid CCR client key is required.")

    def read_body(self, limit=MAX_REQUEST_BYTES):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise MediaError(HTTPStatus.BAD_REQUEST, "Invalid Content-Length.") from error
        if length > limit:
            raise MediaError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "The media request is too large.")
        if length <= 0:
            raise MediaError(HTTPStatus.BAD_REQUEST, "An empty media request is not supported.")
        return self.rfile.read(length)

    def read_json(self):
        try:
            payload = json.loads(self.read_body())
        except (ValueError, UnicodeError) as error:
            raise MediaError(HTTPStatus.BAD_REQUEST, "A JSON request body is required.") from error
        if not isinstance(payload, dict):
            raise MediaError(HTTPStatus.BAD_REQUEST, "A JSON object is required.")
        return payload

    def read_form(self, image_fields, maximum):
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "multipart/form-data":
            return self.read_json(), []
        header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode()
        message = BytesParser(policy=policy.default).parsebytes(header + self.read_body(MAX_UPLOAD_BYTES))
        if not message.is_multipart() or message.defects:
            raise MediaError(HTTPStatus.BAD_REQUEST, "Invalid multipart media request.")
        fields = {}
        images = []
        for part in message.iter_parts():
            field = part.get_param("name", header="content-disposition")
            data = part.get_payload(decode=True)
            if not field or data is None:
                raise MediaError(HTTPStatus.BAD_REQUEST, "Invalid multipart media field.")
            if field in image_fields:
                if len(images) >= maximum:
                    raise MediaError(HTTPStatus.BAD_REQUEST, f"Upload up to {maximum} reference images.")
                images.append(reference_image(data))
            elif part.get_filename() or field in fields or len(data) > MAX_REQUEST_BYTES:
                raise MediaError(HTTPStatus.BAD_REQUEST, "Invalid or duplicate multipart media field.")
            else:
                try:
                    fields[field] = data.decode("utf-8")
                except UnicodeError as error:
                    raise MediaError(HTTPStatus.BAD_REQUEST, "Media text fields must use UTF-8.") from error
        return fields, images

    def option(self, payload, field, default):
        value = payload.get(field)
        if value is not None and value != "":
            return value
        return self.headers.get(f"X-CCR-Image-{field.replace('_', '-')}") or default

    def create_image(self, edit=False):
        payload, references = self.read_form({"image", "image[]"}, MAX_REFERENCES) if edit else (self.read_json(), [])
        prompt = payload.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise MediaError(HTTPStatus.BAD_REQUEST, "An image prompt is required.")
        if edit and not references:
            raise MediaError(HTTPStatus.BAD_REQUEST, "An image edit needs at least one reference upload.")
        if payload.get("model", IMAGE_MODEL) != IMAGE_MODEL:
            raise MediaError(HTTPStatus.BAD_REQUEST, "Unknown CCR image model.")
        integer(payload.get("n", 1), "Image count", 1, 1)
        size = self.option(payload, "size", os.environ.get("CCR_IMAGE_SIZE", "auto"))
        quality = self.option(payload, "quality", os.environ.get("CCR_IMAGE_QUALITY", "auto"))
        output_format = self.option(payload, "output_format", os.environ.get("CCR_IMAGE_FORMAT", "png"))
        background = self.option(payload, "background", "auto")
        options = {
            "size": image_size(size),
            "quality": choice(quality, "image quality", IMAGE_QUALITIES),
            "output_format": choice(output_format, "image format", IMAGE_FORMATS),
        }
        if background != "auto":
            options["background"] = choice(background, "image background", {"opaque", "transparent"})
        if background == "transparent" and output_format == "jpeg":
            raise MediaError(HTTPStatus.BAD_REQUEST, "Choose PNG or WebP for a transparent image.")
        compression = self.option(payload, "output_compression", None)
        if compression is not None:
            if output_format == "png":
                raise MediaError(HTTPStatus.BAD_REQUEST, "Output compression is supported for JPEG and WebP.")
            options["output_compression"] = integer(compression, "Image compression", 0, 100)
        fit = choice(self.option(payload, "fit", "contain"), "image fit", {"contain", "cover"})
        image = generate_image(prompt, options, references, action="edit" if edit else None)
        image = prepare_image_output(image, options, fit)
        self.send_json(HTTPStatus.OK, {"created": int(time.time()), "data": [{"b64_json": image}]})

    def create_video(self):
        payload, references = self.read_form({"input_reference"}, 1)
        prompt = payload.get("prompt")
        size = payload.get("size") or os.environ.get("CCR_VIDEO_SIZE", "960x540")
        seconds = integer(payload.get("seconds") or os.environ.get("CCR_VIDEO_SECONDS", "4"), "Video duration", 3, 12)
        fps = integer(payload.get("fps") or os.environ.get("CCR_VIDEO_FPS", "25"), "Video frame rate", 12, 30)
        quality = payload.get("storyboard_quality") or os.environ.get("CCR_VIDEO_STORYBOARD_QUALITY", "medium")
        quality = choice(quality, "storyboard quality", IMAGE_QUALITIES)
        try:
            video_dimensions(size)
        except ValueError as error:
            raise MediaError(HTTPStatus.BAD_REQUEST, str(error)) from error
        if not isinstance(prompt, str) or not prompt.strip():
            raise MediaError(HTTPStatus.BAD_REQUEST, "A video prompt is required.")
        if payload.get("model", VIDEO_MODEL) != VIDEO_MODEL:
            raise MediaError(HTTPStatus.BAD_REQUEST, "Unknown storyboard video model.")
        job = VIDEOS.submit(prompt, VideoOptions(seconds, size, fps, quality), generate_image, next(iter(references), None))
        if not job:
            raise MediaError(HTTPStatus.TOO_MANY_REQUESTS, "The storyboard video queue is full.")
        self.send_json(HTTPStatus.OK, job)

    def send_video(self, job_id, content_requested):
        if not content_requested:
            job = VIDEOS.get(job_id)
            if job is None:
                raise MediaError(HTTPStatus.NOT_FOUND, "Video job not found.")
            self.send_json(HTTPStatus.OK, job)
            return
        status, file = VIDEOS.open_content(job_id)
        if file is None:
            error_status = HTTPStatus.NOT_FOUND if status == "missing" else HTTPStatus.CONFLICT
            raise MediaError(error_status, "The video is unavailable.")
        with file:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(os.fstat(file.fileno()).st_size))
            self.end_headers()
            shutil.copyfileobj(file, self.wfile)

    def do_GET(self):
        try:
            if self.path == "/health":
                self.send_json(HTTPStatus.OK, {"status": True})
                return
            if self.path == "/v1/audio/voices":
                # Open WebUI discovers voice names without credentials. Speech itself requires authentication.
                voices = [{"id": name, "name": name} for name in sorted(available_voices())]
                self.send_json(HTTPStatus.OK, {"voices": voices})
                return
            self.authorize()
            if self.path == "/v1/models":
                self.send_json(HTTPStatus.OK, {"object": "list", "data": [
                    {"id": IMAGE_MODEL, "object": "model"},
                    {"id": VIDEO_MODEL, "object": "model"},
                ]})
                return
            if self.path.startswith("/v1/videos/"):
                job_id, _, suffix = self.path.removeprefix("/v1/videos/").partition("/")
                if suffix not in ("", "content"):
                    raise MediaError(HTTPStatus.NOT_FOUND, "Unknown video endpoint.")
                self.send_video(job_id, suffix == "content")
                return
            raise MediaError(HTTPStatus.NOT_FOUND, "Unknown media endpoint.")
        except MediaError as error:
            self.send_media_error(error)

    def do_POST(self):
        try:
            self.authorize()
            if self.path == "/v1/videos":
                self.create_video()
                return
            if self.path in ("/v1/images/generations", "/v1/images/edits"):
                self.create_image(edit=self.path.endswith("/edits"))
                return
            if self.path == "/v1/audio/speech":
                self.create_speech()
                return
            if self.path == "/v1/search":
                payload = self.read_json()
                query = payload.get("query")
                if not isinstance(query, str) or not query.strip() or len(query) > 2_000:
                    raise MediaError(HTTPStatus.BAD_REQUEST, "A search query of up to 2,000 characters is required.")
                count = integer(payload.get("count", 5), "Search result count", 1, 20)
                self.send_json(HTTPStatus.OK, search_web(query, count))
                return
            raise MediaError(HTTPStatus.NOT_FOUND, "Unknown media endpoint.")
        except MediaError as error:
            self.send_media_error(error)


if __name__ == "__main__":
    if not CCR_KEY:
        raise SystemExit("Set CCR_CLIENT_KEY in the runtime environment.")
    state = os.environ.get("CCR_MEDIA_STATE_DIR")
    VIDEOS = VideoQueue(Path(state) / "videos" if state else None)
    VIDEOS.resume(generate_image)
    Thread(target=prepare_voices, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8080), MediaHandler).serve_forever()
