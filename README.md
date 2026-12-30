# YouTube Channel Transcript Downloader

Download the transcript of **every video on a YouTube channel or in a playlist**: one text file per video plus an `index.csv`. One Python file, no dependencies to install.

```bash
pip install youtube-channel-transcripts
export GYT_API_KEY=sk_live_...     # get a key at https://getyoutubetranscript.com/developers
yt-channel-transcripts @veritasium --limit 50
```

Or skip the install and use the single file:

```bash
curl -O https://raw.githubusercontent.com/tubeagentkit/youtube-channel-transcript-downloader/main/yt_channel_transcripts.py
python3 yt_channel_transcripts.py @veritasium --limit 50
```

The examples below use `python3 yt_channel_transcripts.py`; after `pip install`, `yt-channel-transcripts` takes the same arguments.

It runs on the [GetYouTubeTranscript API](https://getyoutubetranscript.com/youtube-transcript-api), so it works the same from a laptop, a server or a CI job. Needs Python 3.9 or newer.

## Ways to get every transcript from a YouTube channel

| Method | Videos per run | What you get | Good to know |
| --- | --- | --- | --- |
| This script | The whole channel or playlist | One `.txt`, `.md` or `.json` file per video, plus `index.csv` | Needs an API key and credits. Works from servers and scheduled jobs |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp#subtitle-options) | The whole channel or playlist | One `.srt` or `.vtt` file per video | Free, runs on your computer. YouTube can block long runs and cloud servers |
| [Channel transcript tool](https://getyoutubetranscript.com/youtube-channel-transcripts) in the browser | 10, or 100 signed in to an account | One `.txt` file with every transcript | Nothing to install |
| [YouTube Data API](https://developers.google.com/youtube/v3/docs/captions/download) | Your own videos | Caption files | Google requires permission to edit the video's captions, so it does not work for other people's channels |

## What you get

```
transcripts/
  Are Rogue Waves Real [WbM7GP7QoEM].txt
  Randomness is a lie. Let me explain [uXuQF_PPg5U].txt
  Stealth is so much weirder than I thought [A_5xGnBny0k].txt
  index.csv
```

Each file starts with the title, the video link, the channel and the caption language, then the transcript. `index.csv` has one row per video: `video_id, title, url, status, language, caption_type, words, file_or_error`. A video with no captions gets a row with its error code and no file.

## How to download all transcripts from a YouTube channel

```bash
python3 yt_channel_transcripts.py @veritasium                              # every upload, newest first
python3 yt_channel_transcripts.py https://www.youtube.com/@veritasium --limit 100
python3 yt_channel_transcripts.py UCHnyfMqiRRG1u-2MsSQLbXA --sort oldest   # channel id works too
python3 yt_channel_transcripts.py @veritasium --tab shorts                 # Shorts, or --tab streams for live streams
```

Only need one Short? Paste its link into the [YouTube Shorts transcript tool](https://getyoutubetranscript.com/youtube-shorts-transcript) in your browser.

## How to download all transcripts from a YouTube playlist

```bash
python3 yt_channel_transcripts.py "https://www.youtube.com/playlist?list=PLkahZjV5wKe8w9GC_n2yyhx6Wj-NKzzeE"
```

A watch link that carries `&list=...` works as well.

## Options

| Option | What it does |
| --- | --- |
| `--out DIR` | Output folder. Default `transcripts`. |
| `--limit N` | Stop after N videos. |
| `--language es` | Caption language code. Default `en`. `index.csv` records the language each video came back in. |
| `--timestamps` | Put `[m:ss]` at the start of every line. |
| `--format txt\|md\|json` | Plain text (default), Markdown, or the full API result per video. |
| `--merge` | Also write `_all.txt` with every transcript in one file, for NotebookLM, ChatGPT, Claude or a RAG index. |
| `--tab videos\|shorts\|streams` | Which channel tab to read. Default `videos`. |
| `--sort latest\|popular\|oldest` | Channel order. Default `latest`. |
| `--dry-run` | List the videos and how many transcripts would be fetched. Downloads nothing. |

## Run it again to pick up new videos

The video id is in every file name. A second run lists the channel again, skips every video already in the folder, and fetches only the new ones.

If a run stops halfway (`Ctrl+C`, a network failure, a closed laptop), run the same command again. Each batch is noted in `.pending-batch.json` in the output folder before it is sent, so the next run collects that batch first and does not send, or pay for, the same videos twice.

## What it costs

Listing costs 1 credit per page of videos (about 30 videos a page for a channel, 100 for a playlist). Each transcript costs 1 credit. Videos without captions are not charged. `--dry-run` shows how many transcripts would be fetched and uses only the listing credits. Plans and current prices are on the [pricing page](https://getyoutubetranscript.com/pricing).

## How it works

1. `GET /channel/videos` (or `GET /playlist`) page by page until the list ends.
2. `POST /batch` with up to 100 video ids at a time. The API fetches them in the background.
3. `GET /batch?id=...` until the batch finishes, then the results are written to disk.

Rate limits and server errors are retried with a growing wait. Every batch is sent with an `Idempotency-Key` that is saved with the batch note, so a repeated request returns the original batch. The endpoints are documented in the [API docs](https://getyoutubetranscript.com/docs).

## Other ways to do this

- **yt-dlp** is free and can save subtitles for a whole channel from your own computer:
  `yt-dlp --skip-download --write-subs --write-auto-subs --sub-langs "en-orig,en" -i --convert-subs srt "https://www.youtube.com/@channel/videos"`.
  You get subtitle files with timing markup to clean up, and YouTube tends to block it on cloud servers and on long runs. For a few dozen videos on a home connection it is a good choice. [Measured results, including runs from a cloud server](https://github.com/tubeagentkit/youtube-transcript-benchmark).
- **youtube-transcript-api** (Python) fetches one video at a time once you already have the video ids, with the same blocking on cloud IPs.
- **No code:** the [channel transcript tool](https://getyoutubetranscript.com/youtube-channel-transcripts) works in the browser, up to 10 videos at a time, or 100 signed in to an account.

This script is for the cases those do not cover well: whole channels, servers and scheduled jobs, and repeat runs that only fetch what is new.

## FAQ

**Does it need a Google or YouTube Data API key?** No. It needs a GetYouTubeTranscript API key only.

**How many videos will have no captions?** Expect some gaps: of 15,862 different videos GetYouTubeTranscript fetched live from 15 to 28 December 2026, about 15% had no captions. Your channel may have more or fewer.

**What about videos with no captions?** They are listed in `index.csv` with the reason (for example `TRANSCRIPT_DISABLED`) and are not charged.

**Can I get one big file for an AI tool?** Yes, add `--merge`.

**Can I get JSON?** `--format json` writes the full result per video, including `segments` when `--timestamps` is set.

## Related

- [youtube-transcript-api-python](https://github.com/tubeagentkit/youtube-transcript-api-python) and [youtube-transcript-api-node](https://github.com/tubeagentkit/youtube-transcript-api-node): SDKs for the same API.
- [youtube-transcript-cli](https://github.com/tubeagentkit/youtube-transcript-cli): `gyt`, a command line for single videos, search and playlists.
- [awesome-youtube-transcripts](https://github.com/tubeagentkit/awesome-youtube-transcripts): libraries, APIs and apps for YouTube transcripts.

## License

MIT.
