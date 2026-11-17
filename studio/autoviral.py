"""Auto-Viral Discovery Engine for Velqore Studio.

Automatically discovers high-performing viral videos on YouTube matching target tags/niches,
filters them by view velocity, deduplicates against already-processed content,
and submits them directly into Velqore Studio's video clipping & auto-posting pipeline
on a reliable, configurable timer.
"""

import json
import logging
import math
import re
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, creators, ctx, jobs, media

logger = logging.getLogger("velqore.autoviral")

_lock = threading.RLock()
_scanning = False

DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": config.env("VELQORE_AUTOVIRAL_ENABLED", "0") == "1",
    "tags": [t.strip() for t in config.env("VELQORE_AUTOVIRAL_TAGS", "podcast clips, tech news, motivation, finance advice").split(",") if t.strip()],
    "creator_id": config.env("VELQORE_AUTOVIRAL_CREATOR_ID", ""),             # Creator workspace to assign jobs to
    "interval_value": int(config.env("VELQORE_AUTOVIRAL_INTERVAL_VALUE", "6")),
    "interval_unit": config.env("VELQORE_AUTOVIRAL_INTERVAL_UNIT", "hours"),  # "minutes" or "hours"
    "check_interval_hours": int(config.env("VELQORE_AUTOVIRAL_INTERVAL_HOURS", "6")),   # backward compatibility
    "check_interval_minutes": int(config.env("VELQORE_AUTOVIRAL_INTERVAL_MINUTES", "0")), # backward compatibility
    "min_views": int(config.env("VELQORE_AUTOVIRAL_MIN_VIEWS", "50000")),          # Minimum view count threshold
    "min_duration_min": int(config.env("VELQORE_AUTOVIRAL_MIN_DURATION_MIN", "10")),      # Minimum video duration in minutes (avoids existing shorts)
    "max_duration_min": int(config.env("VELQORE_AUTOVIRAL_MAX_DURATION_MIN", "90")),      # Maximum video duration in minutes (avoids gigantic 5hr streams)
    "max_age_days": int(config.env("VELQORE_AUTOVIRAL_MAX_AGE_DAYS", "14")),          # Only videos uploaded in the past N days
    "max_videos_per_run": int(config.env("VELQORE_AUTOVIRAL_MAX_VIDEOS", "1")),     # Max videos to queue per run
    "auto_post": True,                                                             # Automatically queue finished clips for posting
    "last_run": 0,
    "next_run": 0,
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


def get_interval_seconds(cfg: Dict[str, Any]) -> int:
    """Calculate timer interval in seconds from configuration."""
    unit = str(cfg.get("interval_unit") or "hours").strip().lower()
    val = cfg.get("interval_value")
    if val is not None:
        try:
            val_f = float(val)
            if unit == "minutes":
                return max(60, int(val_f * 60))
            return max(60, int(val_f * 3600))
        except (ValueError, TypeError):
            pass

    mins = cfg.get("check_interval_minutes")
    if mins and int(mins) > 0:
        return max(60, int(mins) * 60)

    hrs = float(cfg.get("check_interval_hours") or 6)
    return max(60, int(hrs * 3600))


def is_scanning() -> bool:
    """Returns True if a viral scan is actively executing right now."""
    return _scanning


def get_config(uid: Optional[str] = None) -> Dict[str, Any]:
    with _lock:
        f = _config_file(uid)
        cfg = dict(DEFAULT_CONFIG)
        if f.exists():
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                cfg.update(data)
            except Exception:
                pass

        sec = get_interval_seconds(cfg)
        cfg["interval_seconds"] = sec
        now = time.time()
        last = float(cfg.get("last_run") or 0)

        if cfg.get("enabled"):
            next_t = float(cfg.get("next_run") or 0)
            if next_t <= 0 or next_t < last:
                next_t = (last + sec) if last > 0 else (now + 15)
            cfg["next_run"] = next_t
            cfg["seconds_remaining"] = max(0, int(next_t - now))
        else:
            cfg["next_run"] = 0
            cfg["seconds_remaining"] = 0

        cfg["is_scanning"] = _scanning
        return cfg


def save_config(new_config: Dict[str, Any], uid: Optional[str] = None) -> Dict[str, Any]:
    with _lock:
        f = _config_file(uid)
        curr = get_config(uid)
        cleaned = dict(new_config)
        cleaned.pop("is_scanning", None)
        cleaned.pop("seconds_remaining", None)
        cfg = {**curr, **cleaned}

        # Keep legacy interval fields in sync
        sec = get_interval_seconds(cfg)
        cfg["interval_seconds"] = sec
        unit = str(cfg.get("interval_unit") or "hours").lower()
        if unit == "minutes":
            cfg["check_interval_minutes"] = int(sec // 60)
            cfg["check_interval_hours"] = round(sec / 3600.0, 2)
        else:
            cfg["check_interval_hours"] = int(sec // 3600)
            cfg["check_interval_minutes"] = int(sec // 60)

        now = time.time()
        if cfg.get("enabled"):
            last = float(cfg.get("last_run") or 0)
            if last == 0:
                cfg["next_run"] = now + 10  # start shortly after enabling
            else:
                cfg["next_run"] = max(now + 5, last + sec)
        else:
            cfg["next_run"] = 0

        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        tmp.replace(f)
        return cfg


def reset_timer(uid: Optional[str] = None) -> Dict[str, Any]:
    """Reset the timer countdown so the next scan runs one full interval from now."""
    with _lock:
        cfg = get_config(uid)
        sec = get_interval_seconds(cfg)
        now = time.time()
        cfg["last_run"] = now
        cfg["next_run"] = now + sec
        cfg["last_run_status"] = "Timer reset: next scan scheduled"
        f = _config_file(uid)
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
        if not any(h.get("id") == entry.get("id") for h in hist):
            hist.insert(0, entry)
            hist = hist[:500]  # keep up to 500 recent items
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(hist, indent=2), encoding="utf-8")
            tmp.replace(f)


def is_already_processed(video_id: str, uid: Optional[str] = None) -> bool:
    hist = get_history(uid)
    return any(h.get("id") == video_id for h in hist)


def _extract_upload_timestamp(entry: Dict[str, Any]) -> float:
    if entry.get("timestamp"):
        return float(entry["timestamp"])
    date_str = str(entry.get("upload_date") or "")
    if len(date_str) == 8 and date_str.isdigit():
        try:
            dt = datetime.strptime(date_str, "%Y%m%d").replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except Exception:
            pass
    return time.time() - (2 * 86400)


def search_tag_candidates(tag: str, limit: int = 6, max_age_days: int = 7) -> List[Dict[str, Any]]:
    """Search YouTube via yt-dlp for a given tag/query without consuming YouTube Data API quota."""
    import yt_dlp

    ydl_opts = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "extract_flat": False,
        "skip_download": True,
        "socket_timeout": 20,
        "playlist_items": f"1:{limit}",
    }

    # Use YouTube's upload date search filter when possible to prioritize fresh viral content
    if max_age_days <= 1:
        sp = "EgIIAg%253D%253D"  # Uploaded today (<24h)
    elif max_age_days <= 7:
        sp = "EgIIAw%253D%253D"  # Uploaded this week
    elif max_age_days <= 30:
        sp = "EgIIBA%253D%253D"  # Uploaded this month
    else:
        sp = None

    queries = []
    if sp:
        queries.append(f"https://www.youtube.com/results?search_query={urllib.parse.quote(tag)}&sp={sp}")
    queries.append(f"ytsearch{limit}:{tag}")

    candidates = []
    seen_ids = set()

    for q in queries:
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                res = ydl.extract_info(q, download=False)
                entries = res.get("entries") or []
                for item in entries:
                    if not item:
                        continue
                    vid_id = item.get("id")
                    if not vid_id or vid_id in seen_ids:
                        continue
                    seen_ids.add(vid_id)
                    url = item.get("webpage_url") or item.get("url") or f"https://www.youtube.com/watch?v={vid_id}"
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
            if candidates:
                break
        except Exception as e:
            logger.warning(f"Error searching for tag '{tag}' with query '{q}': {e}")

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
        if is_already_processed(vid_id, uid):
            continue

        dur = c["duration"]
        views = c["view_count"]
        upload_time = c["upload_time"]

        # If views or duration is missing, fetch full metadata as fallback
        if views == 0 or dur == 0:
            try:
                full_info = media.info(c["url"])
                dur = float(full_info.get("duration") or dur)
                c["duration"] = dur
                views = int(full_info.get("view_count") or views)
                c["view_count"] = views
                if full_info.get("upload_date") or full_info.get("timestamp"):
                    upload_time = _extract_upload_timestamp(full_info)
                    c["upload_time"] = upload_time
            except Exception:
                pass

        if dur > 0 and (dur < min_dur or dur > max_dur):
            continue

        age_sec = now - upload_time
        if age_sec > max_age_sec:
            continue

        if views < min_views and min_views > 0:
            continue

        hours_old = max(1.0, age_sec / 3600.0)
        velocity_score = views / (hours_old ** 0.85)

        c["velocity_score"] = round(velocity_score, 2)
        c["hours_old"] = round(hours_old, 1)
        valid.append(c)

    valid.sort(key=lambda x: x.get("velocity_score", 0), reverse=True)
    return valid


def run_discovery(uid: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
    """Execute one pass of the viral discovery engine within user context."""
    global _scanning
    if _scanning:
        return {"status": "busy", "message": "Discovery scan already in progress"}

    target_uid = uid or (ctx.uid_or_none() if hasattr(ctx, "uid_or_none") else None) or "u_local"

    with _lock:
        _scanning = True

    with ctx.as_user(target_uid):
        try:
            cfg = get_config(target_uid)
            if not cfg["enabled"] and not force:
                return {"status": "disabled", "message": "Auto-viral discovery is currently disabled"}

            tags = [t.strip() for t in cfg.get("tags", []) if t.strip()]
            if not tags:
                return {"status": "no_tags", "message": "No search tags defined"}

            try:
                if jobs.running_now() >= 2:
                    return {"status": "queued_full", "message": "System busy rendering existing jobs"}
            except Exception:
                pass

            all_candidates = []
            max_age = int(cfg.get("max_age_days") or 7)
            for tag in tags:
                tag_results = search_tag_candidates(tag, limit=6, max_age_days=max_age)
                all_candidates.extend(tag_results)
                time.sleep(0.5)

            scored = evaluate_viral_candidates(all_candidates, cfg, target_uid)
            now = time.time()
            sec = get_interval_seconds(cfg)
            if not scored:
                status_msg = f"Checked {len(all_candidates)} video(s) across {len(tags)} tag(s) — none met viral thresholds yet"
                save_config({"last_run": now, "next_run": now + sec, "last_run_status": status_msg}, target_uid)
                return {"status": "empty", "message": status_msg}

            max_videos = max(1, int(cfg.get("max_videos_per_run", 1)))
            winners = scored[:max_videos]

            # Resolve target creator workspace
            target_creator = cfg.get("creator_id") or None
            all_c = creators.all_creators()
            if not target_creator:
                for cr in all_c:
                    if cr.get("autopost") and cr.get("accounts"):
                        target_creator = cr["id"]
                        break
                if not target_creator and all_c:
                    target_creator = all_c[0]["id"]

            c = creators.get(target_creator) if target_creator else None

            # If auto-post is desired and creator has connected accounts, ensure autopost is activated
            if c and cfg.get("auto_post", True) and c.get("accounts") and not c.get("autopost"):
                c["autopost"] = True
                creators.save(c)

            options = {}
            if c:
                options = {
                    "min_len": c.get("min_len", 15),
                    "max_len": c.get("max_len", 60),
                    "max_clips": c.get("max_clips", 6),
                    "style": c.get("style", "bounce"),
                    "layout": c.get("layout", "blur"),
                }

            queued_jobs = []
            for winner in winners:
                url = winner["url"]
                title = winner["title"]
                source = {"type": "url", "url": url, "name": title}

                # Create and enqueue job in Velqore Studio
                job = jobs.create(source, options, enqueue=True, creator=target_creator)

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
                add_to_history(hist_entry, target_uid)
                queued_jobs.append(hist_entry)

            status_msg = f"Queued {len(queued_jobs)} viral video(s) for clipping & auto-posting: " + ", ".join(q["title"][:40] for q in queued_jobs)
            save_config({"last_run": now, "next_run": now + sec, "last_run_status": status_msg}, target_uid)

            return {
                "status": "success",
                "message": status_msg,
                "queued": queued_jobs,
            }

        except Exception as e:
            logger.exception("Error in viral discovery scan")
            now = time.time()
            sec = get_interval_seconds(cfg) if 'cfg' in locals() else 3600
            save_config({"last_run": now, "next_run": now + sec, "last_run_status": f"Error: {e}"}, target_uid)
            return {"status": "error", "message": str(e)}

        finally:
            with _lock:
                _scanning = False


def _active_uids() -> List[str]:
    """Return all active user IDs that can run autoviral."""
    if not config.ACCOUNTS:
        return ["u_local"]
    try:
        from . import auth
        return auth.user_ids() or ["u_local"]
    except Exception:
        return ["u_local"]


def _daemon_loop():
    """Background worker that continuously monitors the timer and executes viral discovery."""
    time.sleep(10)  # initial warm-up on server start
    while True:
        try:
            uids = _active_uids()
            now = time.time()
            for u in uids:
                try:
                    with ctx.as_user(u):
                        cfg = get_config(u)
                        if not cfg.get("enabled"):
                            continue

                        sec = get_interval_seconds(cfg)
                        last_run = float(cfg.get("last_run") or 0)
                        next_run = float(cfg.get("next_run") or 0)

                        # Check if due:
                        # 1) never run before, OR
                        # 2) current time has passed scheduled next_run, OR
                        # 3) current time has passed last_run + interval
                        is_due = (last_run == 0) or (now >= next_run > 0) or ((now - last_run) >= sec)

                        if is_due and not _scanning:
                            logger.info(f"Auto-viral timer fired for user '{u}'. Starting discovery...")
                            run_discovery(uid=u)
                except Exception as user_err:
                    logger.error(f"Error in autoviral daemon for user {u}: {user_err}")
        except Exception as e:
            logger.error(f"Error in autoviral daemon loop: {e}")
        time.sleep(10)


def start():
    """Start the background auto-viral monitoring loop."""
    threading.Thread(target=_daemon_loop, daemon=True, name="autoviral-daemon").start()


def cli():
    """Command line runner: python -m studio.autoviral [run|test|status|config]"""
    args = sys.argv[1:]
    cmd = args[0] if args else "status"

    if cmd == "status":
        cfg = get_config()
        hist = get_history()
        sec = get_interval_seconds(cfg)
        print("\n=== Velqore Studio Auto-Viral Timer Status ===")
        print(f"Enabled:       {cfg['enabled']}")
        print(f"Tags:          {', '.join(cfg['tags'])}")
        print(f"Creator ID:    {cfg['creator_id'] or 'None (Auto-Resolve)'}")
        print(f"Timer Interval:Every {sec // 60} minutes ({sec / 3600:.1f} hours)")
        print(f"Auto-Post:     {cfg.get('auto_post', True)}")
        print(f"Min Views:     {cfg['min_views']:,}")
        print(f"Duration:      {cfg['min_duration_min']}m to {cfg['max_duration_min']}m")
        print(f"Last Run:      {time.ctime(cfg['last_run']) if cfg['last_run'] else 'Never'}")
        print(f"Next Run:      {time.ctime(cfg['next_run']) if cfg.get('next_run') else 'Not scheduled'}")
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
