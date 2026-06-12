"""
PolyStudio 设置 API 路由
支持 Skills 配置、MCP 服务器配置、环境变量配置
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from pathlib import Path
from typing import Any
import json
import re
import logging
from app.services import skill_service
from app.services import workspace_service

logger = logging.getLogger(__name__)

router = APIRouter()

# 存储路径
BASE_DIR = Path(__file__).parent.parent.parent
STORAGE_DIR = BASE_DIR / "storage"
SETTINGS_FILE = STORAGE_DIR / "settings.json"
ENV_FILE = BASE_DIR / ".env"

# 默认 skills 配置
DEFAULT_SKILLS = [
    {
        "id": "image_generation",
        "name": "图片生成",
        "description": "火山引擎文生图/图生图",
        "enabled": True,
        "category": "image",
    },
    {
        "id": "video_generation",
        "name": "视频生成",
        "description": "火山引擎文/图生视频",
        "enabled": True,
        "category": "video",
    },
    {
        "id": "video_concatenation",
        "name": "视频拼接",
        "description": "长视频分镜拼接工作流",
        "enabled": True,
        "category": "video",
    },
    {
        "id": "model_3d",
        "name": "3D 模型生成",
        "description": "腾讯混元文/图生3D",
        "enabled": True,
        "category": "3d",
    },
    {
        "id": "virtual_anchor",
        "name": "虚拟人生成",
        "description": "ComfyUI 口型同步视频",
        "enabled": True,
        "category": "avatar",
    },
    {
        "id": "tts",
        "name": "语音合成",
        "description": "豆包 TTS 音色设计与语音合成",
        "enabled": True,
        "category": "audio",
    },
    {
        "id": "audio_mixing",
        "name": "音频混音",
        "description": "音频拼接、BGM 选择与混音",
        "enabled": True,
        "category": "audio",
    },
    {
        "id": "xiaohongshu_post",
        "name": "小红书帖子",
        "description": "生成完整的小红书图文帖子，含标题、正文、话题标签",
        "enabled": True,
        "category": "content",
    },
]


def _load_settings() -> dict:
    """读取 settings.json，若不存在则返回默认值"""
    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.warning(f"Failed to load settings.json: {e}")
    return {}


def _save_settings(data: dict) -> None:
    """保存到 settings.json"""
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ─────────────────────────────────────────
# Skills 配置
# ─────────────────────────────────────────

class SkillItem(BaseModel):
    id: str
    name: str
    description: str
    enabled: bool
    category: str


class SkillsPayload(BaseModel):
    skills: list[SkillItem]


@router.get("/settings/skills")
async def get_skills():
    """返回 skills 配置列表，已保存的启用状态会覆盖默认值"""
    stored = _load_settings().get("skills", {})
    skills = []
    for s in DEFAULT_SKILLS:
        item = dict(s)
        if s["id"] in stored:
            item["enabled"] = stored[s["id"]]
        skills.append(item)
    return {"skills": skills}


@router.put("/settings/skills")
async def put_skills(payload: SkillsPayload):
    """保存 skills 启用状态"""
    data = _load_settings()
    data["skills"] = {s.id: s.enabled for s in payload.skills}
    _save_settings(data)
    return {"ok": True}


# ─────────────────────────────────────────
# Installed Skills（基于 SKILL.md 文件的 skills）
# ─────────────────────────────────────────

class InstalledSkillResponse(BaseModel):
    id: str
    name: str
    description: str
    source: str   # "public" | "custom"
    enabled: bool


class SkillToggleRequest(BaseModel):
    enabled: bool


@router.get("/settings/skills/installed")
async def get_installed_skills():
    """返回所有已安装的 skill（来自 skills/ 目录的 SKILL.md 文件）及其启用状态"""
    skills = skill_service.get_skills_with_state()
    return [
        InstalledSkillResponse(
            id=s.id,
            name=s.name,
            description=s.description,
            source=s.source,
            enabled=s.enabled,
        )
        for s in skills
    ]


@router.put("/settings/skills/installed/{skill_id}")
async def toggle_installed_skill(skill_id: str, payload: SkillToggleRequest):
    """启用或禁用指定的 installed skill"""
    # 验证 skill 存在
    skills = skill_service.get_skills_with_state()
    skill = next((s for s in skills if s.id == skill_id), None)
    if skill is None:
        raise HTTPException(status_code=404, detail=f"Skill not found: {skill_id}")

    skill_service.set_skill_enabled(skill_id, payload.enabled)
    return InstalledSkillResponse(
        id=skill.id,
        name=skill.name,
        description=skill.description,
        source=skill.source,
        enabled=payload.enabled,
    )


@router.get("/settings/skills/installed/{skill_id}/content")
async def get_installed_skill_content(skill_id: str):
    """返回指定 installed skill 的 SKILL.md 原始文本"""
    skills = skill_service.get_skills_with_state()
    skill = next((s for s in skills if s.id == skill_id), None)
    if skill is None:
        raise HTTPException(status_code=404, detail=f"Skill not found: {skill_id}")
    try:
        content = skill.md_path.read_text(encoding="utf-8")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read SKILL.md: {e}")
    return {"id": skill_id, "content": content}


# ─────────────────────────────────────────
# MCP 服务器配置
# ─────────────────────────────────────────

@router.get("/settings/mcp")
async def get_mcp():
    """返回 MCP servers 配置"""
    data = _load_settings()
    return {"mcpServers": data.get("mcpServers", {})}


@router.put("/settings/mcp")
async def put_mcp(payload: dict[str, Any]):
    """保存 MCP servers 配置"""
    data = _load_settings()
    data["mcpServers"] = payload.get("mcpServers", {})
    _save_settings(data)
    return {"ok": True}


# ─────────────────────────────────────────
# 环境变量配置
# ─────────────────────────────────────────

# 需要脱敏显示的字段前缀
SENSITIVE_PATTERNS = ["KEY", "SECRET", "TOKEN", "PASSWORD"]

# 按分组定义关心的 env keys（含描述）
ENV_GROUPS = [
    {
        "group": "LLM 配置",
        "keys": [
            {"key": "OPENAI_API_KEY", "desc": "OpenAI 兼容接口 API Key（SiliconFlow / 火山引擎等）", "sensitive": True},
            {"key": "OPENAI_BASE_URL", "desc": "OpenAI 兼容接口 Base URL", "sensitive": False},
            {"key": "MODEL_NAME", "desc": "主模型名称", "sensitive": False},
            {"key": "RECURSION_LIMIT", "desc": "LangGraph 多步推理递归上限", "sensitive": False},
        ],
    },
    {
        "group": "图片生成",
        "keys": [
            {"key": "IMAGE_API_KEY", "desc": "图片中转站 API Key（OpenAI 兼容图片接口）", "sensitive": True},
            {"key": "IMAGE_BASE_URL", "desc": "图片中转站 Base URL", "sensitive": False},
            {"key": "IMAGE_BASE_URLS", "desc": "图片中转站备用 Base URL（逗号分隔）", "sensitive": False},
            {"key": "VOLCANO_API_KEY", "desc": "火山引擎 API Key", "sensitive": True},
            {"key": "VOLCANO_BASE_URL", "desc": "火山引擎 Base URL", "sensitive": False},
            {"key": "VOLCANO_IMAGE_MODEL", "desc": "图片生成模型", "sensitive": False},
            {"key": "VOLCANO_EDIT_MODEL", "desc": "图片编辑模型", "sensitive": False},
            {"key": "IMAGE_MODEL_NAME", "desc": "备用图片生成模型名称", "sensitive": False},
            {"key": "EDIT_IMAGE_MODEL_NAME", "desc": "备用图片编辑模型名称", "sensitive": False},
            {"key": "IMAGE_SIZE", "desc": "图片尺寸（如 1024x1024）", "sensitive": False},
            {"key": "IMAGE_SIZE_PARAM", "desc": "图片尺寸参数名（通常为 size）", "sensitive": False},
            {"key": "IMAGE_QUALITY", "desc": "图片质量（如 auto / high / medium / low）", "sensitive": False},
            {"key": "IMAGE_OUTPUT_FORMAT", "desc": "输出格式（如 png / jpeg / webp）", "sensitive": False},
            {"key": "IMAGE_RESPONSE_FORMAT", "desc": "图片响应格式（如 b64_json / url）", "sensitive": False},
            {"key": "IMAGE_TIMEOUT", "desc": "图片 API 请求超时秒数（建议 180）", "sensitive": False},
            {"key": "IMAGE_DISABLE_PROXY_RETRY", "desc": "SSL 失败时禁用系统代理重试（true/false）", "sensitive": False},
            {"key": "IMAGE_GENERATION_PATH", "desc": "图片生成接口路径（默认 /v1/images/generations）", "sensitive": False},
            {"key": "EDIT_IMAGE_PATH", "desc": "图片编辑接口路径（默认同生成接口）", "sensitive": False},
            {"key": "IMAGE_GENERATION_PATHS", "desc": "图片生成备用接口路径（逗号分隔）", "sensitive": False},
            {"key": "EDIT_IMAGE_PATHS", "desc": "图片编辑备用接口路径（逗号分隔）", "sensitive": False},
            {"key": "BASE_URL", "desc": "本地服务基础 URL（用于图片可访问地址拼接）", "sensitive": False},
        ],
    },
    {
        "group": "视频生成",
        "keys": [
            {"key": "VIDEO_API_KEY", "desc": "LK888 视频 API Key（留空则复用豆包 TTS 或图片 Key）", "sensitive": True},
            {"key": "VIDEO_BASE_URL", "desc": "LK888 视频 Base URL", "sensitive": False},
            {"key": "VIDEO_MODEL", "desc": "LK888 视频模型名称", "sensitive": False},
            {"key": "VIDEO_MODELS", "desc": "LK888 视频备用模型列表（逗号分隔）", "sensitive": False},
            {"key": "VIDEO_GENERATE_PATH", "desc": "LK888 视频创建任务接口路径", "sensitive": False},
            {"key": "VIDEO_STATUS_PATH", "desc": "LK888 视频任务查询接口路径", "sensitive": False},
            {"key": "VIDEO_RESOLUTION", "desc": "视频清晰度（grok-video-3 支持 720P / 1080P）", "sensitive": False},
            {"key": "VIDEO_SAMPLE_COUNT", "desc": "视频生成数量", "sensitive": False},
            {"key": "VIDEO_POLL_SECONDS", "desc": "视频任务轮询总秒数（视频建议 900，即 15 分钟）", "sensitive": False},
            {"key": "VIDEO_POLL_INTERVAL", "desc": "视频任务轮询间隔秒数（建议 5）", "sensitive": False},
            {"key": "VOLCANO_VIDEO_MODEL", "desc": "旧版火山视频模型（当前普通视频已改用 LK888）", "sensitive": False},
            {"key": "VOLCANO_THINKING_ENABLED", "desc": "是否启用思考模式（true/false）", "sensitive": False},
        ],
    },
    {
        "group": "3D 模型生成",
        "keys": [
            {"key": "TENCENT_AI3D_API_KEY", "desc": "腾讯混元 3D API Key", "sensitive": True},
            {"key": "TENCENT_AI3D_BASE_URL", "desc": "腾讯混元 3D Base URL", "sensitive": False},
        ],
    },
    {
        "group": "语音合成 (TTS)",
        "keys": [
            {"key": "DASHSCOPE_API_KEY", "desc": "旧版 Qwen TTS API Key（TTS_PROVIDER=qwen 时使用）", "sensitive": True},
            {"key": "DASHSCOPE_BASE_URL", "desc": "旧版 Qwen TTS Base URL（TTS_PROVIDER=qwen 时使用）", "sensitive": False},
            {"key": "TTS_PROVIDER", "desc": "TTS 提供商（doubao / qwen）", "sensitive": False},
            {"key": "DOUBAO_TTS_API_KEY", "desc": "豆包 TTS API Key（留空则使用 OPENAI_API_KEY）", "sensitive": True},
            {"key": "DOUBAO_TTS_BASE_URL", "desc": "豆包 TTS Base URL", "sensitive": False},
            {"key": "DOUBAO_TTS_MODEL", "desc": "豆包 TTS 模型名称", "sensitive": False},
            {"key": "DOUBAO_TTS_SPEAKER", "desc": "豆包 TTS speaker 音色标识", "sensitive": False},
            {"key": "DOUBAO_TTS_RESPONSE_FORMAT", "desc": "豆包 TTS 输出格式（wav / mp3）", "sensitive": False},
            {"key": "DOUBAO_TTS_SPEECH_RATE", "desc": "豆包 TTS 语速（-50 到 100，默认 0）", "sensitive": False},
            {"key": "DOUBAO_TTS_EMOTION", "desc": "豆包 TTS 情绪（auto / happy / sad 等）", "sensitive": False},
            {"key": "DOUBAO_TTS_EMOTION_SCALE", "desc": "豆包 TTS 情绪强度（1 到 5）", "sensitive": False},
            {"key": "DOUBAO_TTS_PATHS", "desc": "豆包 TTS 备用接口路径（逗号分隔）", "sensitive": False},
            {"key": "DOUBAO_TTS_RESULT_PATHS", "desc": "豆包 TTS 任务结果查询路径（逗号分隔，支持 {task_id}）", "sensitive": False},
            {"key": "DOUBAO_TTS_POLL_SECONDS", "desc": "豆包 TTS 任务轮询总秒数", "sensitive": False},
            {"key": "DOUBAO_TTS_POLL_INTERVAL", "desc": "豆包 TTS 任务轮询间隔秒数", "sensitive": False},
        ],
    },
    {
        "group": "ComfyUI 虚拟人",
        "keys": [
            {"key": "COMFYUI_SERVER_ADDRESS", "desc": "ComfyUI 服务器地址", "sensitive": False},
            {"key": "COMFYUI_WORKFLOW_PATH", "desc": "ComfyUI 工作流 JSON 文件路径", "sensitive": False},
            {"key": "FACE_DETECTION_METHOD", "desc": "人脸检测方法（opencv / llm）", "sensitive": False},
        ],
    },
    {
        "group": "调试配置",
        "keys": [
            {"key": "MOCK_MODE", "desc": "Mock 模式（true 时不调用真实 API）", "sensitive": False},
            {"key": "MOCK_IMAGE_PATH", "desc": "Mock 图片路径", "sensitive": False},
            {"key": "MOCK_MODEL_PATH", "desc": "Mock 3D 模型路径", "sensitive": False},
            {"key": "MOCK_VIDEO_PATH", "desc": "Mock 视频路径", "sensitive": False},
            {"key": "LOG_LEVEL", "desc": "日志级别（DEBUG / INFO / WARNING / ERROR）", "sensitive": False},
        ],
    },
]


def _parse_env_file() -> dict[str, str]:
    """解析 .env 文件，返回 {key: value} 字典"""
    result: dict[str, str] = {}
    if not ENV_FILE.exists():
        return result
    with open(ENV_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, _, v = line.partition("=")
                result[k.strip()] = v.strip()
    return result


def _write_env_key(key: str, value: str) -> None:
    """更新或追加 .env 文件中的指定 key"""
    if not ENV_FILE.exists():
        ENV_FILE.write_text(f"{key}={value}\n", encoding="utf-8")
        return
    content = ENV_FILE.read_text(encoding="utf-8")
    lines = content.splitlines(keepends=True)
    pattern = re.compile(r"^" + re.escape(key) + r"\s*=")
    found = False
    new_lines = []
    for line in lines:
        if pattern.match(line):
            new_lines.append(f"{key}={value}\n")
            found = True
        else:
            new_lines.append(line)
    if not found:
        # 追加到末尾
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines.append("\n")
        new_lines.append(f"{key}={value}\n")
    ENV_FILE.write_text("".join(new_lines), encoding="utf-8")


@router.get("/settings/env")
async def get_env():
    """返回环境变量配置（敏感字段脱敏）"""
    env_values = _parse_env_file()
    groups = []
    for group_def in ENV_GROUPS:
        items = []
        for kdef in group_def["keys"]:
            key = kdef["key"]
            raw_value = env_values.get(key, "")
            sensitive = kdef["sensitive"]
            items.append({
                "key": key,
                "value": raw_value,
                "desc": kdef["desc"],
                "sensitive": sensitive,
            })
        groups.append({"group": group_def["group"], "items": items})
    return {"groups": groups}


class EnvUpdateItem(BaseModel):
    key: str
    value: str


class EnvUpdatePayload(BaseModel):
    updates: list[EnvUpdateItem]


@router.put("/settings/env")
async def put_env(payload: EnvUpdatePayload):
    """更新 .env 文件中的指定键值对"""
    # 仅允许更新已知 key
    known_keys = {kdef["key"] for g in ENV_GROUPS for kdef in g["keys"]}
    for item in payload.updates:
        if item.key not in known_keys:
            raise HTTPException(status_code=400, detail=f"Unknown key: {item.key}")
        _write_env_key(item.key, item.value)
    return {"ok": True}


# ─────────────────────────────────────────
# Workspace 配置（USER.md / SOUL.md / MEMORY.md）
# ─────────────────────────────────────────

class WorkspaceFileResponse(BaseModel):
    id: str        # 文件名，如 "USER.md"
    name: str      # 显示名称
    desc: str      # 描述
    content: str   # 文件内容


class WorkspaceFileUpdatePayload(BaseModel):
    content: str


@router.get("/settings/workspace")
async def get_workspace_files():
    """返回所有工作空间文件列表及内容"""
    workspace_service.ensure_workspace_defaults()
    result = []
    for filename, (name, desc) in workspace_service.WORKSPACE_FILES.items():
        try:
            content = workspace_service.load_workspace_file(filename)
        except Exception as e:
            logger.warning(f"Failed to load workspace file {filename}: {e}")
            content = ""
        result.append(WorkspaceFileResponse(id=filename, name=name, desc=desc, content=content))
    return result


@router.get("/settings/workspace/{filename}")
async def get_workspace_file(filename: str):
    """返回指定工作空间文件内容"""
    if filename not in workspace_service.WORKSPACE_FILES:
        raise HTTPException(status_code=404, detail=f"Unknown workspace file: {filename}")
    workspace_service.ensure_workspace_defaults()
    try:
        content = workspace_service.load_workspace_file(filename)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read {filename}: {e}")
    name, desc = workspace_service.WORKSPACE_FILES[filename]
    return WorkspaceFileResponse(id=filename, name=name, desc=desc, content=content)


@router.put("/settings/workspace/{filename}")
async def put_workspace_file(filename: str, payload: WorkspaceFileUpdatePayload):
    """保存指定工作空间文件内容"""
    if filename not in workspace_service.WORKSPACE_FILES:
        raise HTTPException(status_code=404, detail=f"Unknown workspace file: {filename}")
    try:
        workspace_service.save_workspace_file(filename, payload.content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save {filename}: {e}")
    return {"ok": True}
