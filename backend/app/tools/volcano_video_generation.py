"""Video generation tool backed by LK888 media generation API."""

import base64
import copy
import json
import logging
import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv
from langchain_core.tools import tool
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent.parent.parent
ENV_PATH = BASE_DIR / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

VIDEO_API_KEY = (
    os.getenv("VIDEO_API_KEY", "").strip()
    or os.getenv("DOUBAO_TTS_API_KEY", "").strip()
    or os.getenv("IMAGE_API_KEY", "").strip()
)
VIDEO_BASE_URL = os.getenv("VIDEO_BASE_URL", "https://api.lk888.ai").strip()
VIDEO_MODEL = os.getenv("VIDEO_MODEL", "grok-video-3").strip()
VIDEO_MODELS = [
    item.strip()
    for item in os.getenv("VIDEO_MODELS", VIDEO_MODEL).split(",")
    if item.strip()
]
VIDEO_GENERATE_PATH = os.getenv("VIDEO_GENERATE_PATH", "/v1/media/generate").strip()
VIDEO_STATUS_PATH = os.getenv("VIDEO_STATUS_PATH", "/v1/media/status?task_id={task_id}").strip()
VIDEO_RESOLUTION = os.getenv("VIDEO_RESOLUTION", "720P").strip()
VIDEO_SAMPLE_COUNT = int(os.getenv("VIDEO_SAMPLE_COUNT", "1").strip() or "1")
VIDEO_POLL_SECONDS = int(os.getenv("VIDEO_POLL_SECONDS", "900").strip() or "900")
VIDEO_POLL_INTERVAL = int(os.getenv("VIDEO_POLL_INTERVAL", "5").strip() or "5")

STORAGE_DIR = BASE_DIR / "storage"
VIDEOS_DIR = STORAGE_DIR / "videos"
VIDEOS_DIR.mkdir(parents=True, exist_ok=True)

MOCK_MODE = os.getenv("MOCK_MODE", "false").lower() == "true"
MOCK_VIDEO_PATH = os.getenv("MOCK_VIDEO_PATH", "").strip()
if MOCK_MODE and not MOCK_VIDEO_PATH:
    raise RuntimeError(
        "MOCK_MODE=true 时，必须配置 MOCK_VIDEO_PATH。"
        "请在 backend/.env 中设置 MOCK_VIDEO_PATH=/storage/videos/your_video.mp4"
    )


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {VIDEO_API_KEY}",
        "Content-Type": "application/json",
    }


def _build_url(path: str, **kwargs: str) -> str:
    formatted = path.format(**kwargs)
    return f"{VIDEO_BASE_URL.rstrip('/')}/{formatted.lstrip('/')}"


def _read_image_as_data_url(image_url: str) -> str:
    parsed = urlparse(image_url)
    if image_url.startswith("/storage/"):
        file_path = BASE_DIR / image_url.lstrip("/")
    elif parsed.hostname in {"localhost", "127.0.0.1", "0.0.0.0"} and parsed.path.startswith("/storage/"):
        file_path = BASE_DIR / parsed.path.lstrip("/")
    else:
        return image_url

    if not file_path.exists():
        raise FileNotFoundError(f"本地图片不存在: {file_path}")

    ext = file_path.suffix.lower()
    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".gif": "image/gif",
    }.get(ext, "image/jpeg")

    data = base64.b64encode(file_path.read_bytes()).decode("utf-8")
    return f"data:{mime};base64,{data}"


def _public_image_url_or_none(image_url: Optional[str]) -> Optional[str]:
    if not image_url:
        return None
    if image_url.startswith("/storage/") or image_url.startswith("data:"):
        return None
    parsed = urlparse(image_url)
    if parsed.scheme not in {"http", "https"}:
        return None
    if parsed.hostname in {"localhost", "127.0.0.1", "0.0.0.0"}:
        return None
    return image_url


def _normalize_sora_duration(duration: Optional[int]) -> str:
    allowed = [4, 8, 12]
    if duration is None:
        return "8"
    return str(min(allowed, key=lambda item: abs(item - duration)))


def _orientation_from_ratio(ratio: str) -> str:
    cleaned = (ratio or "16:9").strip()
    if cleaned in {"9:16", "3:4", "portrait"}:
        return "portrait"
    return "landscape"


def _size_from_orientation(orientation: str) -> str:
    return "720x1280" if orientation == "portrait" else "1280x720"


def _normalize_grok_ratio(ratio: str) -> str:
    cleaned = (ratio or "").strip()
    if cleaned in {"2:3", "3:2", "1:1"}:
        return cleaned
    if cleaned in {"9:16", "3:4", "portrait"}:
        return "2:3"
    if cleaned in {"1:1", "square"}:
        return "1:1"
    return "3:2"


def _normalize_grok_duration(duration: Optional[int]) -> str:
    if duration is None:
        return "6"
    return "10" if duration >= 8 else "6"


def _normalize_grok_size(value: str) -> str:
    return "1080P" if (value or "").lower() in {"1080p", "1080", "hd"} else "720P"


def _truncate_for_log(value: Any, max_length: int = 160) -> Any:
    if isinstance(value, dict):
        copied = copy.deepcopy(value)
        for key, item in copied.items():
            if key.lower() in {"image", "image_url", "first_frame", "last_frame"}:
                copied[key] = _truncate_for_log(item, max_length)
            else:
                copied[key] = _truncate_for_log(item, max_length)
        return copied
    if isinstance(value, list):
        return [_truncate_for_log(item, max_length) for item in value]
    if isinstance(value, str) and len(value) > max_length:
        return f"{value[:max_length]}... (truncated, total length: {len(value)})"
    return value


def _extract_task_id(data: dict[str, Any]) -> Optional[str]:
    candidates = [
        data.get("task_id"),
        data.get("id"),
        data.get("data", {}).get("task_id") if isinstance(data.get("data"), dict) else None,
        data.get("data", {}).get("id") if isinstance(data.get("data"), dict) else None,
    ]
    for candidate in candidates:
        if candidate:
            return str(candidate)
    return None


def _walk_for_url(value: Any) -> Optional[str]:
    if isinstance(value, str):
        if value.startswith(("http://", "https://", "/storage/videos/")):
            return value
        return None
    if isinstance(value, dict):
        preferred_keys = [
            "result_url",
            "video_url",
            "url",
            "file_url",
            "media_url",
            "download_url",
            "output_url",
        ]
        for key in preferred_keys:
            found = _walk_for_url(value.get(key))
            if found:
                return found
        for item in value.values():
            found = _walk_for_url(item)
            if found:
                return found
    if isinstance(value, list):
        for item in value:
            found = _walk_for_url(item)
            if found:
                return found
    return None


def _status_value(data: dict[str, Any]) -> str:
    status = data.get("state") or data.get("status") or data.get("status_group")
    if status is None and isinstance(data.get("data"), dict):
        nested = data["data"]
        status = nested.get("state") or nested.get("status") or nested.get("status_group")
    return str(status or "").lower()


def _is_final(data: dict[str, Any]) -> bool:
    if data.get("is_final") is True:
        return True
    if isinstance(data.get("data"), dict) and data["data"].get("is_final") is True:
        return True
    return _status_value(data) in {"success", "succeeded", "completed", "done", "finished", "failed", "error"}


def _is_failed(data: dict[str, Any]) -> bool:
    return _status_value(data) in {"failed", "error"} or bool(data.get("error"))


def download_and_save_video(video_url: str, prompt: str = "") -> str:
    if video_url.startswith("/storage/videos/"):
        return video_url

    logger.info("Downloading generated video: %s", video_url)
    response = requests.get(video_url, timeout=300, stream=True)
    response.raise_for_status()

    parsed_url = urlparse(video_url)
    ext = os.path.splitext(parsed_url.path)[1] or ".mp4"
    if len(ext) > 8 or not ext.startswith("."):
        ext = ".mp4"

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    unique_id = str(uuid.uuid4())[:8]
    safe_prompt = "".join(c if c.isalnum() or c in (" ", "-", "_") else "" for c in prompt[:30]).strip()
    safe_prompt = safe_prompt.replace(" ", "_")
    filename = f"lk888_{timestamp}_{unique_id}_{safe_prompt}{ext}" if safe_prompt else f"lk888_{timestamp}_{unique_id}{ext}"
    file_path = VIDEOS_DIR / filename

    with open(file_path, "wb") as f:
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                f.write(chunk)

    local_path = f"/storage/videos/{filename}"
    logger.info("Video saved: %s", local_path)
    return local_path


def submit_video_generation_task(
    prompt: str,
    duration: Optional[int] = None,
    ratio: str = "16:9",
    image_url: Optional[str] = None,
    start_image_url: Optional[str] = None,
    end_image_url: Optional[str] = None,
    mode: str = "text",
    model: Optional[str] = None,
) -> str:
    if not VIDEO_API_KEY:
        raise ValueError("未配置 VIDEO_API_KEY（也可以复用 DOUBAO_TTS_API_KEY 或 IMAGE_API_KEY）")

    selected_model = model or VIDEO_MODEL
    if selected_model == "sora-2":
        orientation = _orientation_from_ratio(ratio)
        seconds = _normalize_sora_duration(duration)
        params: dict[str, Any] = {
            "duration": seconds,
            "orientation": orientation,
            "aspect_ratio": "9:16" if orientation == "portrait" else "16:9",
            "size": _size_from_orientation(orientation),
            "seconds": seconds,
        }
    elif selected_model.startswith("omni_flash"):
        params = {
            "aspect_ratio": ratio,
        }
    elif selected_model == "veo3.1-lite":
        params = {
            "aspect_ratio": ratio if ratio in {"16:9", "9:16"} else "16:9",
            "quality": VIDEO_RESOLUTION if VIDEO_RESOLUTION in {"sd", "4k"} else "sd",
            "enhance_prompt": True,
        }
    elif selected_model == "grok-video-3":
        params = {
            "aspect_ratio": _normalize_grok_ratio(ratio),
            "size": _normalize_grok_size(VIDEO_RESOLUTION),
            "duration": _normalize_grok_duration(duration),
        }
    else:
        params = {
            "aspectRatio": ratio,
            "durationSeconds": duration or 8,
            "resolution": VIDEO_RESOLUTION,
            "sampleCount": VIDEO_SAMPLE_COUNT,
        }

    if mode == "image":
        if not image_url:
            raise ValueError("图生视频模式需要提供 image_url")
        if selected_model == "sora-2":
            params["input_reference"] = _read_image_as_data_url(image_url)
        elif selected_model == "grok-video-3":
            public_url = _public_image_url_or_none(image_url)
            if public_url:
                params["images"] = [public_url]
            else:
                logger.warning("grok-video-3 only accepts public image URLs; falling back to text-to-video.")
        else:
            params["images"] = [_read_image_as_data_url(image_url)]
    elif mode == "start_end":
        if not start_image_url or not end_image_url:
            raise ValueError("首尾帧模式需要提供 start_image_url 和 end_image_url")
        if selected_model == "sora-2":
            # Sora-2 only accepts one reference image. Use the first frame as reference.
            params["input_reference"] = _read_image_as_data_url(start_image_url)
        elif selected_model == "grok-video-3":
            # Grok-video-3 accepts at most one first-frame reference image.
            public_url = _public_image_url_or_none(start_image_url)
            if public_url:
                params["images"] = [public_url]
            else:
                logger.warning("grok-video-3 only accepts public image URLs; falling back to text-to-video.")
        else:
            params["images"] = [
                _read_image_as_data_url(start_image_url),
                _read_image_as_data_url(end_image_url),
            ]

    payload = {
        "model": selected_model,
        "prompt": prompt,
        "params": params,
    }
    if selected_model == "sora-2":
        payload.update({
            "duration": params["duration"],
            "orientation": params["orientation"],
            "seconds": params["seconds"],
            "size": params["size"],
        })
        if "input_reference" in params:
            payload["input_reference"] = params["input_reference"]
    url = _build_url(VIDEO_GENERATE_PATH)

    logger.info(
        "Calling LK888 video API: url=%s, model=%s, token=%s",
        url,
        payload["model"],
        _mask_secret(VIDEO_API_KEY),
    )
    logger.info("Video request payload: %s", json.dumps(_truncate_for_log(payload), ensure_ascii=False))

    response = requests.post(url, json=payload, headers=_headers(), timeout=60)
    if response.status_code >= 400:
        raise Exception(f"API调用失败: url={url}, status={response.status_code}, body={response.text}")

    data = response.json()
    task_id = _extract_task_id(data)
    if not task_id:
        raise Exception(f"API响应中未找到 task_id: {json.dumps(data, ensure_ascii=False)}")

    logger.info("Video task submitted: task_id=%s", task_id)
    return task_id


def query_video_generation_task(task_id: str, max_wait_time: Optional[int] = None) -> dict[str, Any]:
    if not VIDEO_API_KEY:
        raise ValueError("未配置 VIDEO_API_KEY")

    url = _build_url(VIDEO_STATUS_PATH, task_id=task_id)
    max_wait = max_wait_time or VIDEO_POLL_SECONDS
    start_time = time.time()

    logger.info("Polling LK888 video task: url=%s", url)
    while True:
        if time.time() - start_time > max_wait:
            raise TimeoutError(f"视频任务超时: 超过 {max_wait} 秒仍未完成")

        response = requests.get(url, headers=_headers(), timeout=30)
        if response.status_code >= 400:
            raise Exception(f"查询任务失败: url={url}, status={response.status_code}, body={response.text}")

        data = response.json()
        logger.info("Video task status: %s", json.dumps(_truncate_for_log(data), ensure_ascii=False))

        if _is_failed(data):
            error_msg = data.get("error") or data.get("message") or data.get("status") or data.get("state")
            raise Exception(f"视频任务失败: {error_msg}")

        video_url = _walk_for_url(data)
        if _is_final(data) and video_url:
            return {
                "status": _status_value(data) or "success",
                "video_url": video_url,
                "task_id": task_id,
                "raw_response": data,
            }

        time.sleep(VIDEO_POLL_INTERVAL)


class GenerateVolcanoVideoInput(BaseModel):
    """Input schema for the existing video generation tool."""

    prompt: str = Field(description="视频生成提示词，详细描述想要生成的视频内容")
    duration: Optional[int] = Field(default=None, description="视频时长，单位秒；LK888/Veo 常用 8 秒")
    ratio: str = Field(default="16:9", description="视频宽高比，例如 16:9、9:16、1:1")
    mode: str = Field(default="text", description="生成模式：text 文生视频；image 图生视频；start_end 首尾帧视频")
    image_url: Optional[str] = Field(default=None, description="图生视频首帧图片路径或 URL")
    start_image_url: Optional[str] = Field(default=None, description="首尾帧模式的首帧图片路径或 URL")
    end_image_url: Optional[str] = Field(default=None, description="首尾帧模式的尾帧图片路径或 URL")


@tool("generate_volcano_video", args_schema=GenerateVolcanoVideoInput)
def generate_volcano_video_tool(
    prompt: str,
    duration: Optional[int] = None,
    ratio: str = "16:9",
    mode: str = "text",
    image_url: Optional[str] = None,
    start_image_url: Optional[str] = None,
    end_image_url: Optional[str] = None,
) -> str:
    """
    Generate a video with the LK888 media API.

    The tool name is kept as generate_volcano_video for compatibility with
    existing prompts and frontend mappings.
    """
    if MOCK_MODE:
        result = {
            "video_url": MOCK_VIDEO_PATH,
            "original_url": MOCK_VIDEO_PATH,
            "local_path": MOCK_VIDEO_PATH,
            "prompt": prompt,
            "mode": mode,
            "duration": duration,
            "ratio": ratio,
            "provider": "lk888",
            "mock": True,
            "message": "[MOCK] 视频已生成",
        }
        return json.dumps(result, ensure_ascii=False)

    errors: list[str] = []
    for model in VIDEO_MODELS or [VIDEO_MODEL]:
        try:
            task_id = submit_video_generation_task(
                prompt=prompt,
                duration=duration,
                ratio=ratio,
                image_url=image_url,
                start_image_url=start_image_url,
                end_image_url=end_image_url,
                mode=mode,
                model=model,
            )
            task_result = query_video_generation_task(task_id, max_wait_time=VIDEO_POLL_SECONDS)
            video_url = task_result.get("video_url")
            if not video_url:
                return json.dumps({"error": "任务完成但未找到视频 URL", "task_id": task_id, "model": model}, ensure_ascii=False)

            local_path = download_and_save_video(video_url, prompt)
            result = {
                "video_url": local_path,
                "original_url": video_url,
                "local_path": local_path,
                "prompt": prompt,
                "mode": mode,
                "duration": duration or 8,
                "ratio": ratio,
                "task_id": task_id,
                "provider": "lk888",
                "model": model,
                "message": "视频已生成并保存到本地",
            }
            return json.dumps(result, ensure_ascii=False)
        except Exception as e:
            error = f"{model}: {str(e)}"
            errors.append(error)
            logger.error("LK888 video generation failed with model %s: %s", model, str(e))
            if "暂未配置渠道" not in str(e) and "not configured" not in str(e).lower():
                break

    return json.dumps({
        "error": "生成视频时出错: 当前视频模型在中转站分组下没有可用渠道，请在后台开通该模型，或把 VIDEO_MODELS 改成已开通的视频模型。",
        "details": errors,
    }, ensure_ascii=False)
