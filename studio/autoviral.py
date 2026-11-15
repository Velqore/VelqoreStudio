"""Auto-Viral Discovery Engine for Velqore Studio.

Automatically discovers high-performing viral videos on YouTube matching target tags/niches,
filters them by view velocity, deduplicates against already-processed content,
and submits them directly into Velqore Studio's video clipping & auto-posting pipeline.
"""

import json
import logging
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, creators, ctx, jobs, media

logger = logging.getLogger("velqore.autoviral")

_lock = threading.RLock()
_scanning = False

DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": config.env("PEAKCUT_AUTOVIRAL_ENABLED", "0") == "1",
    "tags": [t.strip() for t in config.env("PEAKCUT_AUTOVIRAL_TAGS", "podcast clips, tech news, motivation, finance advice").split(",") if t.strip()],
    "creator_id": config.env("PEAKCUT_AUTOVIRAL_CREATOR_ID", ""),             # Creator workspace to assign jobs to
    "check_interval_hours": int(config.env("PEAKCUT_AUTOVIRAL_INTERVAL_HOURS", "6")),   # How often to scan for new viral videos
    "min_views": int(config.env("PEAKCUT_AUTOVIRAL_MIN_VIEWS", "50000")),          # Minimum view count threshold
    "min_duration_min": int(config.env("PEAKCUT_AUTOVIRAL_MIN_DURATION_MIN", "10")),      # Minimum video duration in minutes (avoids existing shorts)
    "max_duration_min": int(config.env("PEAKCUT_AUTOVIRAL_MAX_DURATION_MIN", "90")),      # Maximum video duration in minutes (avoids gigantic 5hr streams)
    "max_age_days": int(config.env("PEAKCUT_AUTOVIRAL_MAX_AGE_DAYS", "14")),          # Only videos uploaded in the past N days
    "max_videos_per_run": int(config.env("PEAKCUT_AUTOVIRAL_MAX_VIDEOS", "1")),     # Max videos to queue per run
    "last_run": 0,
    "last_run_status": "",
}


def _config_file(uid: Optional[str] = None) -> Path:
    target_uid = uid or (ctx.uid_or_none() if hasattr(ctx, "uid_or_none") else None)
    if target_uid:
        try:
            return config.user_dir(target_uid) / "autoviral.json"
        except Exception:
            pass
    return config.DATA_DIR / "autoviral.json"


def _history_file(uid: Optional[str] = None) -> Path:
    target_uid = uid or (ctx.uid_or_none() if hasattr(ctx, "uid_or_none") else None)
    if target_uid:
        try:
            return config.user_dir(target_uid) / "autoviral_history.json"
        except Exception:
            pass
    return config.DATA_DIR / "autoviral_history.json"


def get_config(uid: Optional[str] = None) -> Dict[str, Any]:
    with _lock:
        f = _config_file(uid)
        if f.exists():
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                return {**DEFAULT_CONFIG, **data}
            except Exception:
                pass
        return dict(DEFAULT_CONFIG)


def save_config(new_config: Dict[str, Any], uid: Optional[str] = None) -> Dict[str, Any]:
    with _lock:
        f = _config_file(uid)
        cfg = {**get_config(uid), **new_config}
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        tmp.replace(f)
        return cfg


def get_history(uid: Optional[str] = None) -> List[Dict[str, Any]]:
    with _lock:
        f = _history_file(uid)
        if f.exists():
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                return []
        return []


def add_to_history(entry: Dict[str, Any], uid: Optional[str] = None):
    with _lock:
        f = _history_file(uid)
        hist = get_history(uid)
        # Avoid duplicate entries in history list
        if not any(h.get("id") == entry.get("id") for h in hist):
            hist.insert(0, entry)
            # Keep up to 500 recent entries
            hist = hist[:500]
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(hist, indent=2), encoding="utf-8")
            tmp.replace(f)


def is_already_processed(video_id: str, uid: Optional[str] = None) -> bool:
    hist = get_history(uid)
    return any(h.get("id") == video_id for h in hist)


def _extract_upload_timestamp(entry: Dict[str, Any]) -> float:
    # yt-dlp returns timestamp or upload_date (YYYYMMDD)
    if entry.get("timestamp"):
        return float(entry["timestamp"])
    date_str = str(entry.get("upload_date") or "")
    if len(date_str) == 8 and date_str.isdigit():
        try:
            dt = datetime.strptime(date_str, "%Y%m%d").replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except Exception:
            pass
    # Fallback to current time minus 2 days if unknown
    return time.time() - (2 * 86400)


def search_tag_candidates(tag: str, limit: int = 15) -> List[Dict[str, Any]]:
    """Search YouTube via yt-dlp for a given tag/query without consuming YouTube Data API quota."""
    import yt_dlp

    ydl_opts = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "socket_timeout": 25,
    }

    candidates = []
    query = f"ytsearch{limit}:{tag}"
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            res = ydl.extract_info(query, download=False)
            entries = res.get("entries") or []
            for item in entries:
                if not item:
                    continue
                vid_id = item.get("id")
                if not vid_id:
                    continue
                url = item.get("url") or f"https://www.youtube.com/watch?v={vid_id}"
                candidates.append({
                    "id": vid_id,
                    "url": url,
                    "title": item.get("title") or "Unknown Title",
                    "uploader": item.get("uploader") or item.get("channel") or "",
                    "duration": float(item.get("duration") or 0),
                    "view_count": int(item.get("view_count") or 0),
                    "upload_time": _extract_upload_timestamp(item),
                    "tag": tag,
                })
    except Exception as e:
        logger.warning(f"Error searching for tag '{tag}': {e}")

    return candidates


def evaluate_viral_candidates(candidates: List[Dict[str, Any]], cfg: Dict[str, Any], uid: Optional[str] = None) -> List[Dict[str, Any]]:
    """Filter and score candidates based on viral velocity and criteria."""
    now = time.time()
    min_dur = cfg["min_duration_min"] * 60
    max_dur = cfg["max_duration_min"] * 60
    max_age_sec = cfg["max_age_days"] * 86400
    min_views = cfg["min_views"]

    valid = []
    for c in candidates:
        vid_id = c["id"]
        # Deduplication check
        if is_already_processed(vid_id, uid):
            continue

        # Duration check (if duration is known)
        dur = c["duration"]
        if dur > 0 and (dur < min_dur or dur > max_dur):
            continue

        # Age check
        age_sec = now - c["upload_time"]
        if age_sec > max_age_sec:
            continue

        # View count check
        views = c["view_count"]
        # If flat search did not include view count or duration, try a fast single info probe
        if views == 0 or dur == 0:
            try:
                full_info = media.info(c["url"])
                dur = full_info.get("duration", dur)
                c["duration"] = dur
                if dur < min_dur or dur > max_dur:
                    continue
            except Exception:
                pass

        if views < min_views and min_views > 0:
            continue

        # Viral velocity score: views per hour (with dampening on age)
        hours_old = max(1.0, age_sec / 3600.0)
        # Exponential velocity formula: rewards fresh videos with rapid growth
        velocity_score = views / (hours_old ** 0.85)

        c["velocity_score"] = round(velocity_score, 2)
        c["hours_old"] = round(hours_old, 1)
        valid.append(c)

    # Sort descending by viral velocity score
    valid.sort(key=lambda x: x.get("velocity_score", 0), reverse=True)
    return valid


def run_discovery(uid: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
    """Execute one pass of the viral discovery engine."""
    global _scanning
    if _scanning:
        return {"status": "busy", "message": "Discovery scan already in progress"}

    with _lock:
        _scanning = True

    try:
        cfg = get_config(uid)
        if not cfg["enabled"] and not force:
            return {"status": "disabled", "message": "Auto-viral discovery is currently disabled"}

        tags = [t.strip() for t in cfg.get("tags", []) if t.strip()]
        if not tags:
            return {"status": "no_tags", "message": "No search tags defined"}

        # Check existing queue to avoid overloading Velqore Studio
        try:
            if jobs.running_now() >= 2:
                return {"status": "queued_full", "message": "System busy rendering existing jobs"}
        except Exception:
            pass

        all_candidates = []
        for tag in tags:
            tag_results = search_tag_candidates(tag, limit=12)
            all_candidates.extend(tag_results)
            time.sleep(1)  # small pause between searches

        scored = evaluate_viral_candidates(all_candidates, cfg, uid)
        if not scored:
            save_config({"last_run": time.time(), "last_run_status": "No new viral candidates found"}, uid)
            return {"status": "empty", "message": "No new videos met the viral thresholds"}

        # Pick top N videos
        max_videos = max(1, int(cfg.get("max_videos_per_run", 1)))
        winners = scored[:max_videos]

        target_creator = cfg.get("creator_id") or None
        queued_jobs = []

        for winner in winners:
            url = winner["url"]
            title = winner["title"]
            source = {"type": "url", "url": url, "name": title}

            # Retrieve creator's custom clip settings if available
            c = creators.get(target_creator) if target_creator else None
            options = {}
            if c:
                options = {
                    "min_len": c.get("min_len", 15),
                    "max_len": c.get("max_len", 60),
                    "max_clips": c.get("max_clips", 6),
                    "style": c.get("style", "bounce"),
                    "layout": c.get("layout", "blur"),
                }

            # Create and enqueue job in Velqore Studio
            job = jobs.create(source, options, enqueue=True, creator=target_creator)

            # Record in history
            hist_entry = {
                "id": winner["id"],
                "title": title,
                "uploader": winner["uploader"],
                "url": url,
                "views": winner["view_count"],
                "velocity_score": winner.get("velocity_score", 0),
                "tag": winner["tag"],
                "queued_at": time.time(),
                "job_id": job["id"],
                "creator_id": target_creator,
            }
            add_to_history(hist_entry, uid)
            queued_jobs.append(hist_entry)

        status_msg = f"Queued {len(queued_jobs)} viral video(s): " + ", ".join(q["title"][:40] for q in queued_jobs)
        save_config({"last_run": time.time(), "last_run_status": status_msg}, uid)

        return {
            "status": "success",
            "message": status_msg,
            "queued": queued_jobs,
        }

    except Exception as e:
        logger.exception("Error in viral discovery scan")
        save_config({"last_run": time.time(), "last_run_status": f"Error: {e}"}, uid)
        return {"status": "error", "message": str(e)}

    finally:
        with _lock:
            _scanning = False


def _daemon_loop():
    """Background worker that periodically triggers viral video discovery."""
    time.sleep(15)  # initial wait for server startup
    while True:
        try:
            cfg = get_config()
            if cfg.get("enabled"):
                interval_sec = max(1, int(cfg.get("check_interval_hours", 6))) * 3600
                last_run = float(cfg.get("last_run", 0))
                if time.time() - last_run >= interval_sec:
                    logger.info("Auto-viral schedule triggered. Starting discovery...")
                    run_discovery()
        except Exception as e:
            logger.error(f"Error in autoviral daemon loop: {e}")
        time.sleep(60)


def start():
    """Start the background auto-viral monitoring loop."""
    threading.Thread(target=_daemon_loop, daemon=True, name="autoviral-daemon").start()


# ---------------------------------------------------------------- CLI Interface
def cli():
    """Command line runner: python -m studio.autoviral [run|test|status|config]"""
    args = sys.argv[1:]
    cmd = args[0] if args else "status"

    if cmd == "status":
        cfg = get_config()
        hist = get_history()
        print("\n=== Velqore Studio Auto-Viral Status ===")
        print(f"Enabled:       {cfg['enabled']}")
        print(f"Tags:          {', '.join(cfg['tags'])}")
        print(f"Creator ID:    {cfg['creator_id'] or 'None (Default)'}")
        print(f"Interval:      Every {cfg['check_interval_hours']} hours")
        print(f"Min Views:     {cfg['min_views']:,}")
        print(f"Duration:      {cfg['min_duration_min']}m to {cfg['max_duration_min']}m")
        print(f"Last Run:      {time.ctime(cfg['last_run']) if cfg['last_run'] else 'Never'}")
        print(f"Last Status:   {cfg['last_run_status']}")
        print(f"Total Clipped: {len(hist)} videos in history\n")

    elif cmd == "run":
        print("Starting immediate viral discovery pass...")
        res = run_discovery(force=True)
        print("Result:", json.dumps(res, indent=2))

    elif cmd == "test":
        query = args[1] if len(args) > 1 else "AI podcast"
        print(f"Testing search for tag: '{query}'...")
        candidates = search_tag_candidates(query, limit=5)
        cfg = get_config()
        scored = evaluate_viral_candidates(candidates, cfg)
        print(f"\nFound {len(scored)} candidate(s):")
        for s in scored:
            print(f"- [{s.get('velocity_score')}] {s['title']} ({s['view_count']:,} views, {s['duration']/60:.1f}m) -> {s['url']}")

    else:
        print("Usage: python -m studio.autoviral [status | run | test <tag>]")


if __name__ == "__main__":
    cli()
