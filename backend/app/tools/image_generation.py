"""
鍥惧儚鐢熸垚宸ュ叿 - 浣跨敤 SiliconFlow API 鐢熸垚鍥惧儚
"""
import base64
import json
import logging
import os
import re
import requests
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlparse
from langchain_core.tools import tool
from pydantic import BaseModel, Field
from dotenv import load_dotenv

logger = logging.getLogger(__name__)


def normalize_image_base_url(base_url: str) -> str:
    return base_url.replace("sapi.microsoft.icu", "sapi.micosoft.icu")

# 鍙€夛細鐢ㄤ簬灏嗕笅杞藉浘鐗囩粺涓€杞崲鍒?sRGB锛屽噺灏?<img> 涓?canvas 娓叉煋宸紓
try:
    from PIL import Image, ImageCms  # type: ignore
    from io import BytesIO
except Exception:  # pragma: no cover
    Image = None
    ImageCms = None
    BytesIO = None  # type: ignore
    logger.warning("Pillow is not installed; image color normalization will be skipped.")

# 浼樺厛鍔犺浇 backend/.env锛堥伩鍏嶇洿鎺ヨ繍琛屽伐鍏疯剼鏈椂鐜鏈姞杞斤級
BASE_DIR = Path(__file__).parent.parent.parent
ENV_PATH = BASE_DIR / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

# Image APIs can use a different relay than the chat model.
IMAGE_API_KEY = os.getenv("IMAGE_API_KEY", os.getenv("OPENAI_API_KEY", "")).strip()
IMAGE_BASE_URL = os.getenv(
    "IMAGE_BASE_URL",
    os.getenv("OPENAI_BASE_URL", "https://api.siliconflow.cn/v1")
).strip()
IMAGE_BASE_URL = normalize_image_base_url(IMAGE_BASE_URL)
IMAGE_BASE_URLS = os.getenv("IMAGE_BASE_URLS", IMAGE_BASE_URL).strip()
IMAGE_BASE_URLS = normalize_image_base_url(IMAGE_BASE_URLS)

# 鍥惧儚鐢熸垚/缂栬緫妯″瀷鍙€氳繃鐜鍙橀噺瑕嗙洊
IMAGE_MODEL_NAME = os.getenv("IMAGE_MODEL_NAME", "Qwen/Qwen-Image").strip()
EDIT_IMAGE_MODEL_NAME = os.getenv("EDIT_IMAGE_MODEL_NAME", "Qwen/Qwen-Image-Edit-2509").strip()
IMAGE_SIZE = os.getenv("IMAGE_SIZE", "1024x1024").strip()
IMAGE_SIZE_PARAM = os.getenv("IMAGE_SIZE_PARAM", "size").strip()
IMAGE_QUALITY = os.getenv("IMAGE_QUALITY", "").strip()
IMAGE_OUTPUT_FORMAT = os.getenv("IMAGE_OUTPUT_FORMAT", "").strip()
IMAGE_RESPONSE_FORMAT = os.getenv("IMAGE_RESPONSE_FORMAT", "").strip()
if not IMAGE_RESPONSE_FORMAT and IMAGE_MODEL_NAME == "gpt-image-2":
    IMAGE_RESPONSE_FORMAT = "b64_json"
try:
    IMAGE_TIMEOUT = int(os.getenv("IMAGE_TIMEOUT", "180").strip() or "180")
except ValueError:
    IMAGE_TIMEOUT = 180
IMAGE_DISABLE_PROXY_RETRY = os.getenv("IMAGE_DISABLE_PROXY_RETRY", "true").strip().lower() == "true"
IMAGE_GENERATION_PATH = os.getenv("IMAGE_GENERATION_PATH", "/v1/images/generations").strip()
EDIT_IMAGE_PATH = os.getenv("EDIT_IMAGE_PATH", IMAGE_GENERATION_PATH).strip()
IMAGE_GENERATION_PATHS = os.getenv(
    "IMAGE_GENERATION_PATHS",
    f"{IMAGE_GENERATION_PATH},/images/generations,/v1/chat/completions,/v1/responses"
).strip()
EDIT_IMAGE_PATHS = os.getenv("EDIT_IMAGE_PATHS", EDIT_IMAGE_PATH).strip()

# 鍥剧墖瀛樺偍鐩綍
# BASE_DIR 宸插湪涓婃柟瀹氫箟
STORAGE_DIR = BASE_DIR / "storage"
IMAGES_DIR = STORAGE_DIR / "images"

# 纭繚鍥剧墖瀛樺偍鐩綍瀛樺湪
IMAGES_DIR.mkdir(parents=True, exist_ok=True)


def _build_image_file_path(prompt: str = "", ext: str = ".png") -> Tuple[Path, str]:
    if not ext.startswith("."):
        ext = f".{ext}"

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    unique_id = str(uuid.uuid4())[:8]
    safe_prompt = "".join(c if c.isalnum() or c in (" ", "-", "_") else "" for c in prompt[:30])
    safe_prompt = safe_prompt.replace(" ", "_")
    filename = f"{timestamp}_{unique_id}_{safe_prompt}{ext}" if safe_prompt else f"{timestamp}_{unique_id}{ext}"
    return IMAGES_DIR / filename, filename


def save_base64_image(b64_json: str, prompt: str = "") -> str:
    """Save a base64 image response from OpenAI-compatible image APIs."""
    try:
        image_bytes = base64.b64decode(b64_json)
        file_path, filename = _build_image_file_path(prompt, ".png")

        with open(file_path, "wb") as f:
            f.write(image_bytes)

        http_path = f"/storage/images/{filename}"
        logger.info(f"Base64 image saved: {file_path}")
        return http_path
    except Exception as e:
        logger.error(f"Failed to save base64 image: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        raise


def _extract_image_from_text(text: str) -> Tuple[Optional[str], Optional[str]]:
    if not text:
        return None, None

    try:
        parsed = json.loads(text)
        result_type, image_ref = extract_image_reference(parsed)
        if image_ref:
            return result_type, image_ref
    except Exception:
        pass

    data_match = re.search(r"data:image/[^;]+;base64,([A-Za-z0-9+/=\s]+)", text)
    if data_match:
        return "b64_json", re.sub(r"\s+", "", data_match.group(1))

    url_match = re.search(r"https?://[^\s)\"'>]+", text)
    if url_match:
        return "url", url_match.group(0)

    return None, None


def _extract_sse_text(text: str) -> str:
    chunks = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue

        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue

        try:
            event = json.loads(payload)
        except Exception:
            chunks.append(payload)
            continue

        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            message = choice.get("message") or {}
            content = delta.get("content") or message.get("content")
            if content:
                chunks.append(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))

        if event.get("output_text"):
            chunks.append(str(event["output_text"]))

    return "\n".join(chunks)


def extract_image_reference(data: dict) -> Tuple[Optional[str], Optional[str]]:
    """Extract image URL/base64 from common image API response formats."""
    items = data.get("images") or data.get("data") or []
    if items:
        first = items[0] or {}
        if first.get("url"):
            return "url", first["url"]
        if first.get("b64_json"):
            return "b64_json", first["b64_json"]

    choices = data.get("choices") or []
    if choices:
        content = ((choices[0] or {}).get("message") or {}).get("content")
        if isinstance(content, list):
            content = "\n".join(str(part.get("text") or part) for part in content)
        if isinstance(content, str):
            return _extract_image_from_text(content)

    for output in data.get("output") or []:
        for content in output.get("content") or []:
            text = content.get("text") or content.get("content")
            if isinstance(text, str):
                result_type, image_ref = _extract_image_from_text(text)
                if image_ref:
                    return result_type, image_ref

    output_text = data.get("output_text")
    if isinstance(output_text, str):
        return _extract_image_from_text(output_text)

    return None, None


def build_api_url(base_url: str, path: str) -> str:
    if not path:
        path = "/v1/images/generations"
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def parse_base_urls(urls_text: str) -> list[str]:
    urls = [u.strip() for u in urls_text.split(",") if u.strip()]
    if IMAGE_BASE_URL and IMAGE_BASE_URL not in urls:
        urls.insert(0, IMAGE_BASE_URL)
    return urls or [IMAGE_BASE_URL]


def parse_api_paths(paths_text: str) -> list[str]:
    paths = [p.strip() for p in paths_text.split(",") if p.strip()]
    return paths or ["/v1/images/generations"]


def build_payload(path: str, prompt: str, model: str, image_url: Optional[str] = None) -> dict:
    normalized_path = path.lower()
    if "chat/completions" in normalized_path:
        task = prompt if not image_url else f"{prompt}\nSource image: {image_url}"
        text = (
            "Generate an image for the following prompt. "
            "Return only a direct image URL or a data:image/png;base64 value, no explanation.\n"
            f"Prompt: {task}"
        )
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": text}],
            "stream": False,
            "size": IMAGE_SIZE,
        }
        if IMAGE_QUALITY:
            payload["quality"] = IMAGE_QUALITY
        if IMAGE_OUTPUT_FORMAT:
            payload["output_format"] = IMAGE_OUTPUT_FORMAT
        if IMAGE_RESPONSE_FORMAT:
            payload["response_format"] = IMAGE_RESPONSE_FORMAT
        return payload

    if "responses" in normalized_path:
        payload = {"model": model, "input": prompt}
        if IMAGE_SIZE_PARAM:
            payload[IMAGE_SIZE_PARAM] = IMAGE_SIZE
        if IMAGE_QUALITY:
            payload["quality"] = IMAGE_QUALITY
        if IMAGE_OUTPUT_FORMAT:
            payload["output_format"] = IMAGE_OUTPUT_FORMAT
        if IMAGE_RESPONSE_FORMAT:
            payload["response_format"] = IMAGE_RESPONSE_FORMAT
        if image_url:
            payload["image"] = image_url
        return payload

    payload = {"model": model, "prompt": prompt}
    if image_url:
        payload["image"] = image_url
    if IMAGE_SIZE_PARAM and not image_url:
        payload[IMAGE_SIZE_PARAM] = IMAGE_SIZE
    if IMAGE_QUALITY:
        payload["quality"] = IMAGE_QUALITY
    if IMAGE_OUTPUT_FORMAT:
        payload["output_format"] = IMAGE_OUTPUT_FORMAT
    if IMAGE_RESPONSE_FORMAT:
        payload["response_format"] = IMAGE_RESPONSE_FORMAT
    return payload


def post_with_image_session(url: str, payload: dict, headers: dict) -> requests.Response:
    try:
        return requests.post(url, json=payload, headers=headers, timeout=IMAGE_TIMEOUT)
    except requests.exceptions.SSLError:
        if not IMAGE_DISABLE_PROXY_RETRY:
            raise

        logger.warning("Image API SSL error; retrying without system proxy/environment settings.")
        session = requests.Session()
        session.trust_env = False
        return session.post(url, json=payload, headers=headers, timeout=IMAGE_TIMEOUT)


def post_image_request(paths_text: str, prompt: str, model: str, image_url: Optional[str] = None) -> Tuple[Optional[dict], Optional[str]]:
    headers = {
        "Authorization": f"Bearer {IMAGE_API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream, image/*",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PolyStudio/1.0",
    }
    last_error = None
    errors = []

    for base_url in parse_base_urls(IMAGE_BASE_URLS):
        for path in parse_api_paths(paths_text):
            url = build_api_url(base_url, path)
            payload = build_payload(path, prompt, model, image_url)
            logger.info(f"馃殌 璋冪敤 OpenAI-compatible image API: url={url}, model={model}")

            try:
                response = post_with_image_session(url, payload, headers)
            except requests.RequestException as e:
                last_error = f"url={url}, request error={type(e).__name__}: {e}"
                errors.append(last_error)
                logger.warning(f"Image API request failed: {last_error}")
                continue

            if response.status_code == 200:
                content_type = response.headers.get("content-type", "").lower()
                if content_type.startswith("image/"):
                    b64_json = base64.b64encode(response.content).decode("ascii")
                    return {"data": [{"b64_json": b64_json}]}, url

                try:
                    return response.json(), url
                except ValueError:
                    text = response.text.strip()
                    if "text/event-stream" in content_type or text.startswith("data:"):
                        text = _extract_sse_text(text)
                    result_type, image_ref = _extract_image_from_text(text)
                    if image_ref:
                        key = "url" if result_type == "url" else "b64_json"
                        return {"data": [{key: image_ref}]}, url

                    snippet = text[:240] if text else f"<{len(response.content)} bytes>"
                    last_error = f"url={url}, status=200, non-json response, content-type={content_type}, body={snippet}"
                    errors.append(last_error)
                    logger.warning(f"Image API path returned non-json response: {last_error}")
                    continue

            last_error = f"url={url}, status={response.status_code}, body={response.text}"
            errors.append(last_error)
            logger.warning(f"Image API path failed: {last_error}")

            if response.status_code not in (400, 404, 405, 422):
                break

    if errors:
        return None, " | ".join(errors)
    return None, last_error


def download_and_save_image(image_url: str, prompt: str = "") -> str:
    """
    涓嬭浇鍥剧墖骞朵繚瀛樺埌鏈湴
    
    Args:
        image_url: 鍥剧墖URL
        prompt: 鎻愮ず璇嶏紙鐢ㄤ簬鐢熸垚鏂囦欢鍚嶏級
    
    Returns:
        鏈湴鏂囦欢璺緞锛堢浉瀵硅矾寰勶級
    """
    try:
        logger.info(f"馃摜 寮€濮嬩笅杞藉浘鐗? {image_url}")
        
        # 涓嬭浇鍥剧墖
        response = requests.get(image_url, timeout=60)
        response.raise_for_status()
        
        # 浠嶶RL鑾峰彇鏂囦欢鎵╁睍鍚嶏紝濡傛灉娌℃湁鍒欓粯璁や负png
        parsed_url = urlparse(image_url)
        path = parsed_url.path
        ext = os.path.splitext(path)[1] or ".png"
        if not ext.startswith("."):
            ext = ".png"
        
        file_path, filename = _build_image_file_path(prompt, ext)

        # 淇濆瓨鏂囦欢锛堜紭鍏堣繘琛?sRGB 褰掍竴鍖栵紝閬垮厤 Excalidraw(canvas) 涓庤亰澶?<img>) 瑙傛劅涓嶄竴鑷达級
        saved = False
        if Image is not None and BytesIO is not None:
            try:
                im = Image.open(BytesIO(response.content))
                im.load()

                # 缁熶竴杞崲鍒?sRGB锛屽苟绉婚櫎 ICC profile
                # 璇存槑锛?img> 閫氬父浼氬仛 ICC/骞胯壊鍩熷埌鏄剧ず鍣ㄨ壊鍩熺殑杞崲锛屼絾 2D canvas 寰€寰€宸ヤ綔鍦?sRGB锛?
                # 瀵艰嚧鍚屽浘鍦ㄨ亰澶╀笌鐢绘澘鈥滆鎰熶笉涓€鑷粹€濄€傛垜浠湪钀界洏鍓嶆妸鍍忕礌鍊煎綊涓€鍖栧埌 sRGB 骞跺幓鎺?ICC銆?
                if ImageCms is not None:
                    icc = getattr(im, "info", {}).get("icc_profile")
                    if icc:
                        try:
                            src_profile = ImageCms.ImageCmsProfile(BytesIO(icc))
                            dst_profile = ImageCms.createProfile("sRGB")
                            output_mode = "RGBA" if (
                                im.mode in ("RGBA", "LA") or ("transparency" in getattr(im, "info", {}))
                            ) else "RGB"
                            im = ImageCms.profileToProfile(im, src_profile, dst_profile, outputMode=output_mode)
                        except Exception:
                            # ICC 杞崲澶辫触锛氶€€鍖栦负鏅€氭ā寮忚浆鎹紙涓嶆姏锛?
                            pass

                # 褰诲簳鍘绘帀 ICC锛堥伩鍏嶆祻瑙堝櫒涓ゆ潯娓叉煋閾捐矾鎸変笉鍚?profile 瑙ｉ噴锛?
                try:
                    if getattr(im, "info", None) and "icc_profile" in im.info:
                        im.info.pop("icc_profile", None)
                except Exception:
                    pass

                # 鍏抽敭绛栫暐锛?
                # - 鑻ュ浘鐗囦笉閫忔槑锛氱粺涓€瀛樹负 JPEG锛堝幓鎺?PNG 鐨?gAMA/sRGB/cHRM 绛夎壊褰╁潡宸紓锛屽噺灏?<img> vs canvas 鍋忚壊锛?
                # - 鑻ュ浘鐗囧惈閫忔槑锛氬瓨涓?PNG锛堜繚鐣?alpha锛?
                has_alpha = im.mode in ("RGBA", "LA") or ("transparency" in getattr(im, "info", {}))
                is_transparent = False
                if has_alpha:
                    try:
                        alpha = im.getchannel("A")
                        lo, hi = alpha.getextrema()
                        is_transparent = lo < 255
                    except Exception:
                        is_transparent = True

                if not is_transparent:
                    # Opaque -> JPEG
                    if im.mode != "RGB":
                        im = im.convert("RGB")
                    filename = os.path.splitext(filename)[0] + ".jpg"
                    file_path = IMAGES_DIR / filename
                    im.save(file_path, format="JPEG", quality=95, optimize=True, progressive=True)
                else:
                    # Transparent -> PNG
                    filename = os.path.splitext(filename)[0] + ".png"
                    file_path = IMAGES_DIR / filename
                    if im.mode not in ("RGBA", "RGB"):
                        im = im.convert("RGBA")
                    im.save(file_path, format="PNG", optimize=True)

                saved = True
                logger.info("Image normalized to sRGB and saved.")
            except Exception as e:
                logger.warning(f"鈿狅笍 sRGB 褰掍竴鍖栧け璐ワ紝鍥為€€涓哄師濮嬪瓧鑺備繚瀛? {e}")

        if not saved:
            with open(file_path, "wb") as f:
                f.write(response.content)
        
        # 杩斿洖HTTP璁块棶璺緞锛堜互/storage/寮€澶达紝鍓嶇鍙互鐩存帴浣跨敤锛?
        http_path = f"/storage/images/{filename}"
        logger.info(f"鉁?鍥剧墖宸蹭繚瀛樺埌鏈湴: {file_path}")
        logger.info(f"   鍙€氳繃HTTP璁块棶: {http_path}")
        return http_path
        
    except Exception as e:
        logger.error(f"鉂?涓嬭浇鍥剧墖澶辫触: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        # 濡傛灉涓嬭浇澶辫触锛岃繑鍥炲師濮婾RL
        return image_url

class GenerateImageInput(BaseModel):
    """鍥惧儚鐢熸垚杈撳叆鍙傛暟"""
    prompt: str = Field(description="鍥惧儚鐢熸垚鐨勬彁绀鸿瘝锛岃缁嗘弿杩版兂瑕佺敓鎴愮殑鍥惧儚鍐呭锛屽繀椤绘槸鑻辨枃")

@tool("generate_image", args_schema=GenerateImageInput)
def generate_image_tool(prompt: str) -> str:
    """
    AI 缁樼敾锛堝浘鐗囩敓鎴愶級鏈嶅姟锛岃緭鍏ユ枃鏈弿杩帮紝杩斿洖鍩轰簬鏂囨湰淇℃伅缁樺埗鐨勫浘鐗?URL銆?
    
    Args:
        prompt: 鍥惧儚鐢熸垚鐨勬彁绀鸿瘝
    
    Returns:
        鐢熸垚鐨勫浘鍍廢RL鐨凧SON瀛楃涓叉垨閿欒淇℃伅
    """
    try:
        if not IMAGE_API_KEY:
            return "Error generating image: IMAGE_API_KEY or OPENAI_API_KEY is not configured in backend/.env"
        logger.info(f"馃帹 寮€濮嬬敓鎴愬浘鍍? prompt={prompt}")

        data, error_msg = post_image_request(IMAGE_GENERATION_PATHS, prompt, IMAGE_MODEL_NAME)

        if data is None:
            error_msg = f"API调用失败: {error_msg}"
            logger.error(f"❌ {error_msg}")
            return f"Error generating image: {error_msg}"
        logger.info(f"馃摜 API鍝嶅簲: {json.dumps(data, ensure_ascii=False)}")
        
        # 瑙ｆ瀽杩斿洖缁撴灉
        # 棰勬湡鏍煎紡: {"images": [{"url": "..."}]}
        result_type, image_ref = extract_image_reference(data)
        if image_ref:
            local_path = (
                download_and_save_image(image_ref, prompt)
                if result_type == "url"
                else save_base64_image(image_ref, prompt)
            )
            result = {
                'image_url': local_path,
                'original_url': image_ref if result_type == "url" else "",
                'local_path': local_path,
                'prompt': prompt,
                'message': f'Image generated and saved locally. Image URL: {local_path}.'
            }

            result_json = json.dumps(result, ensure_ascii=False)
            logger.info(f"Image generation succeeded: saved={local_path}")
            return result_json

        if "images" in data and len(data["images"]) > 0:
            image_url = data["images"][0].get("url")
            if image_url:
                # 涓嬭浇骞朵繚瀛樺浘鐗囧埌鏈湴
                local_path = download_and_save_image(image_url, prompt)
                
                # 杩斿洖缁撴灉锛歩mage_url 浣跨敤鏈湴璺緞锛岀‘淇濆巻鍙茶褰曚腑淇濆瓨鐨勬槸鏈湴璺緞锛堜笉浼氳繃鏈燂級
                # original_url 淇濈暀鍘熷URL鐢ㄤ簬璋冭瘯鎴栧浠?
                # 娉ㄦ剰锛歩mage_url瀛楁鏄敤浜庡悗缁璭dit_image宸ュ叿鐨勪富瑕佹爣璇嗙
                result = {
                    'image_url': local_path,  # 涓昏浣跨敤鏈湴璺緞锛屽墠绔洿鎺ヤ娇鐢ㄨ繖涓紝涔熸槸edit_image宸ュ叿闇€瑕佺殑URL
                    'original_url': image_url,  # 淇濈暀鍘熷URL浣滀负澶囦唤
                    'local_path': local_path,  # 鏄庣‘鏍囪瘑鏈湴璺緞
                    'prompt': prompt,
                    'message': f'Image generated and saved locally. Image URL: {local_path}.'
                }
                
                result_json = json.dumps(result, ensure_ascii=False)
                logger.info(f"鉁?鍥惧儚鐢熸垚鎴愬姛: 宸蹭繚瀛樺埌鏈湴 {local_path}, 鍘熷URL={image_url}")
                return result_json
        
        return f"Error: No image URL in response. Response: {json.dumps(data)}"
        
    except Exception as e:
        logger.error(f"鉂?鍥惧儚鐢熸垚澶辫触: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return f"Error generating image: {str(e)}"

class EditImageInput(BaseModel):
    """鍥惧儚缂栬緫杈撳叆鍙傛暟"""
    prompt: str = Field(description="Image edit prompt, preferably in English.")
    image_url: str = Field(description="Source image URL or local /storage/... path.")

@tool("edit_image", args_schema=EditImageInput)
def edit_image_tool(prompt: str, image_url: str) -> str:
    """
    AI 鍥惧儚缂栬緫鏈嶅姟锛屽熀浜庡凡鏈夊浘鐗囧拰鏂囨湰鎻愮ず璇嶄慨鏀瑰浘鐗囥€?
    鍙互鐢ㄦ潵淇敼鍥剧墖椋庢牸銆佸唴瀹圭瓑銆?
    
    閲嶈鎻愮ず锛?
    - 褰撶敤鎴疯姹備慨鏀广€佺紪杈戞垨鍙樻崲涔嬪墠鐢熸垚鐨勫浘鐗囨椂锛屽簲璇ヤ粠瀵硅瘽鍘嗗彶涓煡鎵句箣鍓峠enerate_image宸ュ叿杩斿洖鐨勭粨鏋?
    - 鍦ㄥ伐鍏疯繑鍥炵殑JSON缁撴灉涓煡鎵?image_url"瀛楁锛岃繖灏辨槸闇€瑕佺紪杈戠殑鍥剧墖URL
    - 濡傛灉鐢ㄦ埛娌℃湁鏄庣‘鎻愪緵鍥剧墖URL锛屽繀椤讳粠瀵硅瘽鍘嗗彶涓煡鎵炬渶杩戠敓鎴愮殑鍥剧墖URL
    
    Args:
        prompt: 鍥惧儚缂栬緫鐨勬彁绀鸿瘝
        image_url: 鍘熷浘URL鎴栨湰鍦拌矾寰勶紙濡?storage/images/鏂囦欢鍚嶏級銆傚鏋滄槸鏈湴璺緞锛屼細鑷姩杞崲涓哄畬鏁碪RL銆?
    
    Returns:
        鐢熸垚鐨勫浘鍍廢RL鐨凧SON瀛楃涓叉垨閿欒淇℃伅
    """
    try:
        if not IMAGE_API_KEY:
            return "Error editing image: IMAGE_API_KEY or OPENAI_API_KEY is not configured in backend/.env"
        logger.info(f"馃帹 寮€濮嬬紪杈戝浘鍍? prompt={prompt}, image_url={image_url}")
        
        # 澶勭悊鏈湴璺緞锛氬鏋滄槸鏈湴璺緞锛堜互/storage/寮€澶达級锛岃浆鎹负瀹屾暣URL
        actual_image_url = image_url
        if image_url.startswith("/storage/"):
            # 鏈湴璺緞锛岄渶瑕佽浆鎹负瀹屾暣URL
            # 榛樿浣跨敤localhost:8000锛屽疄闄呴儴缃叉椂闇€瑕佷粠鐜鍙橀噺鑾峰彇
            base_url = os.getenv("BASE_URL", "http://localhost:8000")
            actual_image_url = f"{base_url}{image_url}"
            logger.info(f"馃攧 鏈湴璺緞杞崲涓哄畬鏁碪RL: {image_url} -> {actual_image_url}")
        
        data, error_msg = post_image_request(EDIT_IMAGE_PATHS, prompt, EDIT_IMAGE_MODEL_NAME, actual_image_url)

        if data is None:
            error_msg = f"API调用失败: {error_msg}"
            logger.error(f"❌ {error_msg}")
            return f"Error editing image: {error_msg}"

        logger.info(f"馃摜 API鍝嶅簲: {json.dumps(data, ensure_ascii=False)}")
        
        # 瑙ｆ瀽杩斿洖缁撴灉
        result_type, new_image_ref = extract_image_reference(data)
        if new_image_ref:
            local_path = (
                download_and_save_image(new_image_ref, prompt)
                if result_type == "url"
                else save_base64_image(new_image_ref, prompt)
            )
            result = {
                'image_url': local_path,
                'original_url': new_image_ref if result_type == "url" else "",
                'local_path': local_path,
                'prompt': prompt,
                'source_image': image_url,
                'message': 'Image edited and saved locally.'
            }

            result_json = json.dumps(result, ensure_ascii=False)
            logger.info(f"Image edit succeeded: saved={local_path}")
            return result_json

        if "images" in data and len(data["images"]) > 0:
            new_image_url = data["images"][0].get("url")
            if new_image_url:
                # 涓嬭浇骞朵繚瀛樺浘鐗囧埌鏈湴
                local_path = download_and_save_image(new_image_url, prompt)
                
                # 杩斿洖缁撴灉锛歩mage_url 浣跨敤鏈湴璺緞锛岀‘淇濆巻鍙茶褰曚腑淇濆瓨鐨勬槸鏈湴璺緞锛堜笉浼氳繃鏈燂級
                # original_url 淇濈暀鍘熷URL鐢ㄤ簬璋冭瘯鎴栧浠?
                # 娉ㄦ剰锛歩mage_url瀛楁鏄敤浜庡悗缁璭dit_image宸ュ叿鐨勪富瑕佹爣璇嗙
                result = {
                    'image_url': local_path,  # 涓昏浣跨敤鏈湴璺緞锛屽墠绔洿鎺ヤ娇鐢ㄨ繖涓紝涔熸槸edit_image宸ュ叿闇€瑕佺殑URL
                    'original_url': new_image_url,  # 淇濈暀鍘熷URL浣滀负澶囦唤
                    'local_path': local_path,  # 鏄庣‘鏍囪瘑鏈湴璺緞
                    'prompt': prompt,
                    'source_image': image_url,  # 璁板綍婧愬浘鐗嘦RL
                    'message': 'Image edited and saved locally.'
                }
                
                result_json = json.dumps(result, ensure_ascii=False)
                logger.info(f"鉁?鍥惧儚缂栬緫鎴愬姛: 宸蹭繚瀛樺埌鏈湴 {local_path}, 鍘熷URL={new_image_url}")
                return result_json
        
        return f"Error: No image URL in response. Response: {json.dumps(data)}"
        
    except Exception as e:
        logger.error(f"鉂?鍥惧儚缂栬緫澶辫触: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return f"Error editing image: {str(e)}"


if __name__ == "__main__":
    """娴嬭瘯宸ュ叿"""
    from dotenv import load_dotenv
    from pathlib import Path
    
    # 鍔犺浇 .env 鏂囦欢锛堜粠 backend 鐩綍锛?
    env_path = Path(__file__).parent.parent.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
        print(f"鉁?宸插姞杞界幆澧冨彉閲? {env_path}")
    else:
        print(f"鈿狅笍  鏈壘鍒?.env 鏂囦欢: {env_path}")
        print("   璇风‘淇濆凡閰嶇疆鐜鍙橀噺鎴栧垱寤?.env 鏂囦欢")
    
    logging.basicConfig(level=logging.INFO)
    
    # 娴嬭瘯鐢熸垚鍥剧墖
    print("\n娴嬭瘯 generate_image 宸ュ叿...")
    result = generate_image_tool.invoke({"prompt": "a beautiful sunset over the ocean"})
    print("鐢熸垚缁撴灉:", result)
    
    # 娴嬭瘯缂栬緫鍥剧墖锛堥渶瑕佸厛鏈夌敓鎴愮殑鍥剧墖URL锛?
    # print("\n娴嬭瘯 edit_image 宸ュ叿...")
    # result = edit_image_tool.invoke({
    #     "prompt": "make it more colorful",
    #     "image_url": "/storage/images/xxx.jpg"
    # })
    # print("缂栬緫缁撴灉:", result)
