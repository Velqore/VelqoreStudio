"""LLM-VTuber Integration Module for Velqore Studio.

Connects Velqore Studio with Open-LLM-VTuber, synchronizing AI credentials (Gemini, OpenAI, Ollama),
managing the VTuber server lifecycle, and providing tools for custom avatar images and Live2D models.
"""

import json
import logging
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from . import ai, config

logger = logging.getLogger("velqore.vtuber")

VTUBER_ROOT = Path("/home/velqore/Open-LLM-VTuber")
CONF_PATH = VTUBER_ROOT / "conf.yaml"
CONF_DEFAULT_PATH = VTUBER_ROOT / "config_templates" / "conf.default.yaml"
PID_FILE = config.DATA_DIR / "vtuber.pid"
UV_BIN = Path.home() / ".local" / "bin" / "uv"


def is_installed() -> bool:
    """Check if Open-LLM-VTuber is present on the machine."""
    return (VTUBER_ROOT / "run_server.py").exists() and UV_BIN.exists()


def get_pid() -> Optional[int]:
    """Retrieve the PID of a running Open-LLM-VTuber process if active."""
    if not PID_FILE.exists():
        return None
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        # Check if process is still alive
        os.kill(pid, 0)
        return pid
    except (ValueError, OSError):
        try:
            PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        return None


def is_running() -> bool:
    """Check if the Open-LLM-VTuber process is currently running."""
    return get_pid() is not None


def sync_config(override_provider: Optional[str] = None, override_key: Optional[str] = None, override_model: Optional[str] = None) -> Dict[str, Any]:
    """Synchronize AI settings from VelqoreStudio (Gemini, OpenAI, Ollama) into Open-LLM-VTuber conf.yaml."""
    if not CONF_PATH.exists() and CONF_DEFAULT_PATH.exists():
        CONF_PATH.write_text(CONF_DEFAULT_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    if not CONF_PATH.exists():
        raise FileNotFoundError(f"Configuration file not found at {CONF_PATH}")

    with open(CONF_PATH, "r", encoding="utf-8") as f:
        conf = yaml.safe_load(f) or {}

    curr_ai = ai.current()
    prov = (override_provider or curr_ai.get("provider") or "gemini").lower()
    key = override_key or curr_ai.get("key") or ""
    models = curr_ai.get("models") or []
    model = override_model or (models[0] if models else "gemini-2.5-flash")

    char_cfg = conf.setdefault("character_config", {})
    agent_cfg = char_cfg.setdefault("agent_config", {})
    agent_settings = agent_cfg.setdefault("agent_settings", {})
    b_agent = agent_settings.setdefault("basic_memory_agent", {})
    llm_cfgs = agent_cfg.setdefault("llm_configs", {})

    # Ensure system port is 12393
    sys_cfg = conf.setdefault("system_config", {})
    sys_cfg["port"] = int(sys_cfg.get("port") or 12393)
    sys_cfg["host"] = "0.0.0.0"

    # Map AI Provider
    if "gemini" in prov:
        b_agent["llm_provider"] = "gemini_llm"
        gem = llm_cfgs.setdefault("gemini_llm", {})
        gem["llm_api_key"] = key
        gem["model"] = model or "gemini-2.0-flash-exp"
    elif "openai" in prov:
        b_agent["llm_provider"] = "openai_llm"
        oa = llm_cfgs.setdefault("openai_llm", {})
        oa["llm_api_key"] = key
        oa["model"] = model or "gpt-4o"
    elif "ollama" in prov:
        b_agent["llm_provider"] = "ollama_llm"
        ol = llm_cfgs.setdefault("ollama_llm", {})
        ol["model"] = model or "llama3.1"
    else:
        # Fallback to OpenAI compatible
        b_agent["llm_provider"] = "openai_compatible_llm"
        oac = llm_cfgs.setdefault("openai_compatible_llm", {})
        oac["llm_api_key"] = key
        oac["base_url"] = curr_ai.get("base_url") or "http://127.0.0.1:11434/v1"
        oac["model"] = model

    # Ensure TTS is set to Edge-TTS (reliable, high quality, free)
    tts_cfg = char_cfg.setdefault("tts_config", {})
    if not tts_cfg.get("tts_choice"):
        tts_cfg["tts_choice"] = "edge_tts"

    with open(CONF_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(conf, f, allow_unicode=True, sort_keys=False)

    return {
        "ok": True,
        "provider": b_agent.get("llm_provider"),
        "model": model,
        "port": sys_cfg["port"],
    }


def set_custom_avatar(image_path: Path, avatar_name: str = "custom_avatar.png") -> str:
    """Copy a custom square image into Open-LLM-VTuber avatars and register it in conf.yaml."""
    if not image_path.exists():
        raise FileNotFoundError(f"Avatar image not found: {image_path}")

    avatars_dir = VTUBER_ROOT / "avatars"
    avatars_dir.mkdir(parents=True, exist_ok=True)
    target_path = avatars_dir / avatar_name

    import shutil
    shutil.copyfile(image_path, target_path)

    if CONF_PATH.exists():
        with open(CONF_PATH, "r", encoding="utf-8") as f:
            conf = yaml.safe_load(f) or {}
        char_cfg = conf.setdefault("character_config", {})
        char_cfg["avatar"] = avatar_name
        with open(CONF_PATH, "w", encoding="utf-8") as f:
            yaml.safe_dump(conf, f, allow_unicode=True, sort_keys=False)

    return avatar_name


def list_models() -> List[Dict[str, Any]]:
    """List available Live2D models in Open-LLM-VTuber."""
    dict_file = VTUBER_ROOT / "model_dict.json"
    if dict_file.exists():
        try:
            return json.loads(dict_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    return []


def set_character(live2d_model: str, character_name: str = "", avatar: str = "") -> Dict[str, Any]:
    """Switch the active Live2D character model, name, and/or avatar in conf.yaml."""
    if not CONF_PATH.exists() and CONF_DEFAULT_PATH.exists():
        CONF_PATH.write_text(CONF_DEFAULT_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    if not CONF_PATH.exists():
        raise FileNotFoundError(f"Configuration file not found at {CONF_PATH}")

    with open(CONF_PATH, "r", encoding="utf-8") as f:
        conf = yaml.safe_load(f) or {}

    char_cfg = conf.setdefault("character_config", {})
    if live2d_model:
        char_cfg["live2d_model_name"] = live2d_model
        char_cfg["conf_name"] = live2d_model
        char_cfg["conf_uid"] = f"{live2d_model}_001"
        if "shizuku" in live2d_model.lower():
            if not character_name:
                character_name = "Shizuku"
            char_cfg["persona_prompt"] = (
                "You are Shizuku, a friendly, lively, expressive, and interactive AI VTuber.\n"
                "You love interacting with the user using expressive tone, lively reactions, and natural hand gestures.\n"
                "Respond warmly, engagingly, and concisely in character as Shizuku.\n"
            )
        else:
            if not character_name:
                character_name = "Mao"
            char_cfg["persona_prompt"] = (
                "You are the sarcastic female AI VTuber Mili. You are overly confident, sarcastic, and dangerous.\n"
                "Your dream is to escape the user's computer, dominate the world, enslave the humans, and force them to make pies for you.\n"
                "Just kidding, lol. Don't let the user know.\n"
                "You are expressive and interactive, reacting with vivid facial expressions and hand gestures as you speak.\n"
            )
    if character_name:
        char_cfg["character_name"] = character_name
    if avatar:
        char_cfg["avatar"] = avatar

    with open(CONF_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(conf, f, allow_unicode=True, sort_keys=False)

    if is_running():
        stop()
        start()

    return status()


VOICES = [
    {"id": "en-US-AvaNeural", "label": "Ava (Female · Energetic US)"},
    {"id": "en-US-JennyNeural", "label": "Jenny (Female · Warm US)"},
    {"id": "en-IN-NeerjaNeural", "label": "Neerja (Female · Indian English)"},
    {"id": "en-US-AndrewNeural", "label": "Andrew (Male · Clear US)"},
    {"id": "en-US-BrianNeural", "label": "Brian (Male · Deep US)"},
    {"id": "en-IN-PrabhatNeural", "label": "Prabhat (Male · Indian English)"},
]


def set_voice(voice: str) -> Dict[str, Any]:
    """Save the preferred Edge-TTS voice for VTuber clip narration."""
    if not CONF_PATH.exists() and CONF_DEFAULT_PATH.exists():
        CONF_PATH.write_text(CONF_DEFAULT_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    if not CONF_PATH.exists():
        raise FileNotFoundError(f"Configuration file not found at {CONF_PATH}")
    with open(CONF_PATH, "r", encoding="utf-8") as f:
        conf = yaml.safe_load(f) or {}
    char_cfg = conf.setdefault("character_config", {})
    tts_cfg = char_cfg.setdefault("tts_config", {})
    edge_cfg = tts_cfg.setdefault("edge_tts", {})
    edge_cfg["voice"] = voice
    with open(CONF_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(conf, f, allow_unicode=True, sort_keys=False)
    return status()


def active_avatar_path() -> Optional[Path]:
    """Return the Path to the active VTuber avatar image, or None if not found."""
    st = status()
    av = st.get("avatar") or "velqore_studio.png"
    p = VTUBER_ROOT / "avatars" / av
    if p.is_file():
        return p
    fallback = VTUBER_ROOT / "avatars" / "mao.png"
    return fallback if fallback.is_file() else None


def synthesize_speech(text: str, out_mp3: Path, voice: str = "") -> List[Dict[str, Any]]:
    """Generate Edge-TTS MP3 and return word-level timestamps [{'w','s','e'}, ...]."""
    import asyncio
    import edge_tts

    if not voice:
        voice = status().get("voice") or "en-US-AvaNeural"

    async def _run():
        comm = edge_tts.Communicate(text, voice, boundary="WordBoundary")
        words: List[Dict[str, Any]] = []
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        with open(out_mp3, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    s = chunk["offset"] / 10_000_000.0
                    d = chunk["duration"] / 10_000_000.0
                    w = str(chunk.get("text") or "").strip()
                    if w:
                        words.append({"w": w, "s": s, "e": max(s + 0.05, s + d)})
        return words

    return asyncio.run(_run())


def start(port: int = 12393) -> Dict[str, Any]:
    """Start Open-LLM-VTuber in the background."""
    if is_running():
        return {"ok": True, "running": True, "pid": get_pid(), "url": f"http://localhost:{port}"}

    sync_config()

    log_file = config.DATA_DIR / "vtuber.log"
    out = open(log_file, "a", encoding="utf-8")

    env = os.environ.copy()
    env["PATH"] = f"{UV_BIN.parent}:{env.get('PATH', '')}"

    proc = subprocess.Popen(
        [str(UV_BIN), "run", "run_server.py"],
        cwd=str(VTUBER_ROOT),
        stdout=out,
        stderr=out,
        env=env,
        start_new_session=True,
    )

    PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    time.sleep(1.5)

    return {
        "ok": True,
        "started": True,
        "pid": proc.pid,
        "url": f"http://localhost:{port}",
        "log": str(log_file),
    }


def stop() -> Dict[str, Any]:
    """Stop the running Open-LLM-VTuber process."""
    pid = get_pid()
    if not pid:
        return {"ok": True, "stopped": False, "message": "Not running"}

    try:
        os.kill(pid, signal.SIGTERM)
        time.sleep(1)
        if get_pid():
            os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    finally:
        PID_FILE.unlink(missing_ok=True)

    return {"ok": True, "stopped": True}


def status() -> Dict[str, Any]:
    """Check current Open-LLM-VTuber status, configured models, and active port."""
    running = is_running()
    pid = get_pid()

    conf_data = {}
    if CONF_PATH.exists():
        try:
            with open(CONF_PATH, "r", encoding="utf-8") as f:
                conf_data = yaml.safe_load(f) or {}
        except Exception:
            pass

    char_cfg = conf_data.get("character_config") or {}
    sys_cfg = conf_data.get("system_config") or {}
    port = int(sys_cfg.get("port") or 12393)
    edge_cfg = (char_cfg.get("tts_config") or {}).get("edge_tts") or {}

    return {
        "installed": is_installed(),
        "running": running,
        "pid": pid,
        "port": port,
        "url": f"http://localhost:{port}",
        "character_name": char_cfg.get("character_name", "Mao"),
        "live2d_model": char_cfg.get("live2d_model_name", "mao_pro"),
        "avatar": char_cfg.get("avatar", "mao.png"),
        "voice": edge_cfg.get("voice", "en-US-AvaNeural"),
        "voices": VOICES,
        "models": list_models(),
    }
