#!/usr/bin/env python3
"""Download the transcript of every video on a YouTube channel or in a playlist.

One file per video plus an index.csv, through the GetYouTubeTranscript API
(https://getyoutubetranscript.com/docs). Python 3.9+, standard library only.

    export GYT_API_KEY=sk_live_...
    python yt_channel_transcripts.py @mkbhd --limit 50
    python yt_channel_transcripts.py "https://www.youtube.com/playlist?list=PL..." --timestamps

Run it again later and it only fetches the videos it does not have yet.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

API_BASE = os.environ.get("GYT_API_BASE", "https://getyoutubetranscript.com/api/v1")
BATCH_SIZE = 100  # the API accepts up to 100 videos per batch
RESULT_PAGE_SIZE = 50
POLL_SECONDS = 3
BATCH_TIMEOUT_SECONDS = 30 * 60
MAX_ATTEMPTS = 5
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
PLAYLIST_ID = re.compile(r"^(PL|UU|UL|FL|OL|RD)[A-Za-z0-9_-]{10,}$")
PENDING_FILE = ".pending-batch.json"
VIDEO_ID_IN_NAME = re.compile(r"\[([A-Za-z0-9_-]{11})\]\.[a-z]+$")
MAX_TITLE_BYTES = 200  # Linux allows 255 bytes per file name; a Hindi or Japanese character takes 3
UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message


def api_request(method: str, path: str, api_key: str, params: dict | None = None, body: dict | None = None, headers: dict | None = None) -> dict:
    """Call the API and return the `data` object. Retries rate limits and server errors with a growing wait."""
    url = f"{API_BASE}{path}"
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    request_headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json", "User-Agent": "youtube-channel-transcripts/1.0.1"}
    if headers:
        request_headers.update(headers)
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"

    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = urllib.request.Request(url, data=payload, method=method, headers=request_headers)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8")).get("data", {})
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = {}
            if error.code in RETRYABLE_STATUS and attempt < MAX_ATTEMPTS:
                retry_after = error.headers.get("Retry-After", "")
                time.sleep(float(retry_after) if retry_after.isdigit() else 2 ** attempt)
                continue
            raise ApiError(error.code, str(parsed.get("code", "HTTP_ERROR")), str(parsed.get("message", raw[:200]))) from None
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == MAX_ATTEMPTS:
                raise ApiError(0, "NETWORK_ERROR", str(error)) from None
            time.sleep(2 ** attempt)
    raise ApiError(0, "NETWORK_ERROR", "gave up after retries")


def playlist_id_from(source: str) -> str | None:
    """Return the playlist id when `source` is a playlist URL or id, otherwise None (it is a channel)."""
    if "list=" in source:
        return urllib.parse.parse_qs(urllib.parse.urlparse(source).query).get("list", [None])[0]
    return source if PLAYLIST_ID.match(source) else None


def list_videos(source: str, api_key: str, limit: int | None, tab: str, sort: str) -> list[dict]:
    """Walk every page of a channel's uploads or a playlist. Each page costs 1 credit."""
    playlist_id = playlist_id_from(source)
    path = "/playlist" if playlist_id else "/channel/videos"
    first_page = {"list": playlist_id} if playlist_id else {"channel": source, "tab": tab, "sort": sort}

    videos: list[dict] = []
    seen_ids: set[str] = set()
    params = first_page
    while True:
        page = api_request("GET", path, api_key, params=params)
        for video in page.get("videos", []):
            if video.get("id") and video["id"] not in seen_ids:
                seen_ids.add(video["id"])
                videos.append(video)
        print(f"  listed {len(videos)} videos", file=sys.stderr)
        if limit and len(videos) >= limit:
            return videos[:limit]
        token = page.get("continuation_token")
        if not page.get("has_more") or not token:
            return videos
        params = {"continuation": token}


def already_downloaded(out_dir: Path) -> set[str]:
    found = set()
    for file in out_dir.iterdir() if out_dir.exists() else []:
        match = VIDEO_ID_IN_NAME.search(file.name)
        if match:
            found.add(match.group(1))
    return found


def safe_filename(title: str, video_id: str, extension: str) -> str:
    cleaned = UNSAFE_FILENAME_CHARS.sub(" ", title or "untitled")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")[:120]
    cleaned = cleaned.encode("utf-8")[:MAX_TITLE_BYTES].decode("utf-8", "ignore").rstrip(" .") or "untitled"
    return f"{cleaned} [{video_id}].{extension}"


def clock(seconds: float) -> str:
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def render(item: dict, output_format: str) -> str:
    if output_format == "json":
        return json.dumps(item, ensure_ascii=False, indent=2)
    url = f"https://www.youtube.com/watch?v={item['video_id']}"
    if item.get("segments"):
        text = "\n".join(f"[{clock(segment.get('start', 0))}] {segment.get('text', '')}" for segment in item["segments"])
    else:
        text = item.get("transcript", "")
    if output_format == "md":
        return f"# {item.get('title', '')}\n\n- Video: {url}\n- Channel: {item.get('author_name', '')}\n- Language: {item.get('language_code', '')}\n\n{text}\n"
    return f"{item.get('title', '')}\n{url}\nChannel: {item.get('author_name', '')}\nLanguage: {item.get('language_code', '')}\n\n{text}\n"


def pending_path(out_dir: Path) -> Path:
    return out_dir / PENDING_FILE


def submit_batch(video_ids: list[str], api_key: str, language: str, timestamps: bool, out_dir: Path) -> dict:
    """Send one batch (up to 100 videos) and remember it on disk until its results are saved.

    The note is written before the request with the Idempotency-Key, and again after it with the batch id.
    If the run stops anywhere after this point, the next run finds the note and collects the same batch
    instead of sending the videos (and paying for them) a second time.
    """
    pending = {"idempotency_key": str(uuid.uuid4()), "videos": video_ids, "language": language, "timestamps": timestamps}
    pending_path(out_dir).write_text(json.dumps(pending), encoding="utf-8")
    batch = send_batch(pending, api_key)
    pending["batch_id"] = batch["batch_id"]
    pending_path(out_dir).write_text(json.dumps(pending), encoding="utf-8")
    return batch


def send_batch(pending: dict, api_key: str) -> dict:
    # Repeating the request with the same key returns the original batch, never a new one.
    return api_request(
        "POST", "/batch", api_key,
        body={"videos": pending["videos"], "language": pending["language"], "timestamps": pending["timestamps"]},
        headers={"Idempotency-Key": pending["idempotency_key"]},
    )


def collect_batch(batch: dict, total: int, api_key: str) -> list[dict]:
    """Wait for a batch to finish and return every result item."""
    batch_id = batch["batch_id"]
    deadline = time.monotonic() + BATCH_TIMEOUT_SECONDS
    while batch.get("pending", 0) > 0 and batch.get("status") not in ("completed", "failed"):
        if time.monotonic() > deadline:
            raise ApiError(0, "BATCH_TIMEOUT", f"batch {batch_id} did not finish in time; run the same command again to collect it (results are kept for 7 days)")
        time.sleep(POLL_SECONDS)
        batch = api_request("GET", "/batch", api_key, params={"id": batch_id, "offset": 0, "limit": 1})
        print(f"  batch {batch_id[:8]}: {batch.get('succeeded', 0)} done, {batch.get('failed', 0)} failed, {batch.get('pending', 0)} pending", file=sys.stderr)

    items: list[dict] = []
    while len(items) < total:
        page = api_request("GET", "/batch", api_key, params={"id": batch_id, "offset": len(items), "limit": RESULT_PAGE_SIZE})
        page_items = page.get("items", [])
        if not page_items:
            break
        items.extend(page_items)
    return items


def save_items(items: list[dict], titles: dict[str, str], out_dir: Path, index, output_format: str) -> tuple[int, int]:
    """Write one file per transcript and one index row per video. Returns (saved, failed)."""
    saved = failed = 0
    for item in items:
        video_id = item.get("video_id", "")
        title = item.get("title") or titles.get(video_id, "")
        url = f"https://www.youtube.com/watch?v={video_id}"
        if item.get("status") == "succeeded":
            item["title"] = title
            filename = safe_filename(title, video_id, output_format)
            (out_dir / filename).write_text(render(item, output_format), encoding="utf-8")
            index.writerow([video_id, title, url, "ok", item.get("language_code", ""), item.get("caption_type", ""), item.get("word_count", ""), filename])
            saved += 1
        else:
            index.writerow([video_id, title, url, "failed", "", "", "", item.get("error_code", "UNKNOWN")])
            failed += 1
    return saved, failed


def open_index(out_dir: Path):
    index_path = out_dir / "index.csv"
    write_header = not index_path.exists()
    index_file = index_path.open("a", newline="", encoding="utf-8")
    index = csv.writer(index_file)
    if write_header:
        index.writerow(["video_id", "title", "url", "status", "language", "caption_type", "words", "file_or_error"])
    return index_file, index


def finish_pending_batch(out_dir: Path, api_key: str, output_format: str) -> None:
    """Collect a batch that an earlier, interrupted run already sent."""
    note = pending_path(out_dir)
    if not note.exists():
        return
    pending = json.loads(note.read_text(encoding="utf-8"))
    print(f"Collecting the batch of {len(pending['videos'])} videos an earlier run already sent ...", file=sys.stderr)
    if pending.get("batch_id"):
        batch = api_request("GET", "/batch", api_key, params={"id": pending["batch_id"], "offset": 0, "limit": 1})
    else:
        batch = send_batch(pending, api_key)
    items = collect_batch(batch, len(pending["videos"]), api_key)
    index_file, index = open_index(out_dir)
    with index_file:
        saved, failed = save_items(items, {}, out_dir, index, output_format)
    note.unlink()
    print(f"  collected: {saved} transcripts saved, {failed} without a transcript.", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="Download every transcript from a YouTube channel or playlist.")
    parser.add_argument("source", help="channel @handle, channel URL, UC... id, or a playlist URL / id")
    parser.add_argument("--out", default="transcripts", help="output folder (default: transcripts)")
    parser.add_argument("--limit", type=int, help="stop after this many videos (newest first by default)")
    parser.add_argument("--language", default="en", help="caption language code (default: en)")
    parser.add_argument("--timestamps", action="store_true", help="write [m:ss] timestamps on every line")
    parser.add_argument("--format", choices=["txt", "md", "json"], default="txt", dest="output_format")
    parser.add_argument("--tab", choices=["videos", "shorts", "streams"], default="videos", help="channel tab (channels only)")
    parser.add_argument("--sort", choices=["latest", "popular", "oldest"], default="latest", help="channel order (channels only)")
    parser.add_argument("--merge", action="store_true", help="also write _all.txt with every transcript in one file")
    parser.add_argument("--dry-run", action="store_true", help="list the videos and the credits needed, download nothing")
    args = parser.parse_args()

    api_key = os.environ.get("GYT_API_KEY", "").strip()
    if not api_key:
        print("Set GYT_API_KEY first. Get a key at https://getyoutubetranscript.com/developers", file=sys.stderr)
        return 2
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be 1 or more")

    out_dir = Path(args.out)
    try:
        if not args.dry_run:
            finish_pending_batch(out_dir, api_key, args.output_format)
        print(f"Listing videos for {args.source} ...", file=sys.stderr)
        videos = list_videos(args.source, api_key, args.limit, args.tab, args.sort)
        have = already_downloaded(out_dir)
        todo = [video for video in videos if video["id"] not in have]
        print(f"Videos found: {len(videos)}. Already in {out_dir}/: {len(videos) - len(todo)}. To fetch: {len(todo)} (1 credit per transcript; videos without captions are not charged).", file=sys.stderr)
        if args.dry_run or not todo:
            for video in todo:
                print(f"{video['id']}\t{video.get('title', '')}")
            return 0

        out_dir.mkdir(parents=True, exist_ok=True)
        titles = {video["id"]: video.get("title", "") for video in videos}
        saved = failed = 0
        index_file, index = open_index(out_dir)
        with index_file:
            for start in range(0, len(todo), BATCH_SIZE):
                chunk = [video["id"] for video in todo[start:start + BATCH_SIZE]]
                batch = submit_batch(chunk, api_key, args.language, args.timestamps, out_dir)
                batch_saved, batch_failed = save_items(collect_batch(batch, len(chunk), api_key), titles, out_dir, index, args.output_format)
                index_file.flush()
                pending_path(out_dir).unlink()
                saved += batch_saved
                failed += batch_failed

        if args.merge:
            parts = [file.read_text(encoding="utf-8") for file in sorted(out_dir.glob(f"*.{args.output_format}")) if VIDEO_ID_IN_NAME.search(file.name)]
            (out_dir / f"_all.{args.output_format}").write_text(("\n\n" + "=" * 80 + "\n\n").join(parts), encoding="utf-8")
        print(f"Transcripts saved to {out_dir}/: {saved}. Videos without a transcript: {failed} (see index.csv).", file=sys.stderr)
        return 0
    except ApiError as error:
        hint = ""
        if error.status == 401:
            hint = " Check GYT_API_KEY."
        elif error.status == 402:
            hint = " Out of credits: files saved so far are kept, run the same command again after topping up (https://getyoutubetranscript.com/pricing)."
        print(f"Error: {str(error).rstrip('.')}.{hint}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped. Files saved so far are kept. Run the same command again: it first collects any batch already sent, so nothing is sent or charged twice.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
