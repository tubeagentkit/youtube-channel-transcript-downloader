"""Offline tests: no network, no API key."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yt_channel_transcripts as tool


class PlaylistDetection(unittest.TestCase):
    def test_playlist_url(self):
        self.assertEqual(tool.playlist_id_from("https://www.youtube.com/playlist?list=PLabcdefghij123"), "PLabcdefghij123")

    def test_watch_url_with_list(self):
        self.assertEqual(tool.playlist_id_from("https://www.youtube.com/watch?v=jNQXAC9IVRw&list=PLabcdefghij123"), "PLabcdefghij123")

    def test_bare_playlist_id(self):
        self.assertEqual(tool.playlist_id_from("PLabcdefghij123"), "PLabcdefghij123")

    def test_channel_inputs_are_not_playlists(self):
        for source in ("@veritasium", "https://www.youtube.com/@veritasium", "UCHnyfMqiRRG1u-2MsSQLbXA", "PLanet"):
            self.assertIsNone(tool.playlist_id_from(source), source)


class Filenames(unittest.TestCase):
    def test_unsafe_characters_removed(self):
        name = tool.safe_filename('What is 1/2? <A "test">: part|one*', "jNQXAC9IVRw", "txt")
        self.assertEqual(name, "What is 1 2 A test part one [jNQXAC9IVRw].txt")

    def test_empty_title(self):
        self.assertEqual(tool.safe_filename("", "jNQXAC9IVRw", "md"), "untitled [jNQXAC9IVRw].md")

    def test_long_title_is_cut(self):
        self.assertLessEqual(len(tool.safe_filename("x" * 500, "jNQXAC9IVRw", "txt")), 140)

    def test_long_title_fits_the_255_byte_limit_of_linux(self):
        # YouTube titles have at most 100 characters, which is up to 400 bytes in UTF-8.
        for title in ("यूट्यूब ट्रांसक्रिप्ट " * 10, "日本語の字幕を保存する方法" * 10, "🎬" * 100):
            name = tool.safe_filename(title[:100], "dQw4w9WgXcQ", "json")
            self.assertLessEqual(len(name.encode("utf-8")), 255)
            self.assertTrue(name.endswith(" [dQw4w9WgXcQ].json"))
            self.assertTrue(name.startswith(title[:10]))

    def test_saved_file_is_recognised_for_resume(self):
        name = tool.safe_filename("Stealth [part 2]", "-UrdExQW0cs", "json")
        self.assertEqual(tool.VIDEO_ID_IN_NAME.search(name).group(1), "-UrdExQW0cs")
        self.assertIsNone(tool.VIDEO_ID_IN_NAME.search("_all.txt"))
        self.assertIsNone(tool.VIDEO_ID_IN_NAME.search("index.csv"))


class Rendering(unittest.TestCase):
    ITEM = {"video_id": "jNQXAC9IVRw", "title": "Me at the zoo", "author_name": "jawed", "language_code": "en", "transcript": "All right, so here we are"}

    def test_clock(self):
        self.assertEqual(tool.clock(5.9), "0:05")
        self.assertEqual(tool.clock(75), "1:15")
        self.assertEqual(tool.clock(3725), "1:02:05")

    def test_plain_text(self):
        text = tool.render(self.ITEM, "txt")
        self.assertTrue(text.startswith("Me at the zoo\nhttps://www.youtube.com/watch?v=jNQXAC9IVRw\n"))
        self.assertIn("All right, so here we are", text)

    def test_timestamps_used_when_segments_present(self):
        item = dict(self.ITEM, segments=[{"start": 1.2, "duration": 3, "text": "All right"}, {"start": 65, "duration": 2, "text": "trunks"}])
        self.assertIn("[0:01] All right\n[1:05] trunks", tool.render(item, "md"))


class PendingBatch(unittest.TestCase):
    """An interrupted run must collect the batch it already sent, not send the videos again."""

    def setUp(self):
        import tempfile
        self.out_dir = Path(tempfile.mkdtemp())
        self.calls = []
        self.original = tool.api_request

        def fake_api_request(method, path, api_key, params=None, body=None, headers=None):
            self.calls.append((method, path, (headers or {}).get("Idempotency-Key")))
            if method == "POST":
                return {"batch_id": "batch-1", "status": "queued", "pending": 1}
            return {"batch_id": "batch-1", "status": "completed", "pending": 0, "items": [
                {"position": 0, "status": "succeeded", "video_id": "jNQXAC9IVRw", "title": "Me at the zoo", "transcript": "hello", "language_code": "en"},
            ]}

        tool.api_request = fake_api_request

    def tearDown(self):
        tool.api_request = self.original

    def test_note_is_written_before_and_after_sending(self):
        tool.submit_batch(["jNQXAC9IVRw"], "key", "en", False, self.out_dir)
        note = __import__("json").loads(tool.pending_path(self.out_dir).read_text())
        self.assertEqual(note["batch_id"], "batch-1")
        self.assertEqual(self.calls[0][2], note["idempotency_key"])

    def test_next_run_collects_without_a_new_post(self):
        tool.submit_batch(["jNQXAC9IVRw"], "key", "en", False, self.out_dir)
        self.calls.clear()
        tool.finish_pending_batch(self.out_dir, "key", "txt")
        self.assertEqual([call[0] for call in self.calls if call[0] == "POST"], [])
        self.assertFalse(tool.pending_path(self.out_dir).exists())
        self.assertEqual(tool.already_downloaded(self.out_dir), {"jNQXAC9IVRw"})

    def test_lost_reply_repeats_the_same_key(self):
        tool.submit_batch(["jNQXAC9IVRw"], "key", "en", False, self.out_dir)
        note = __import__("json").loads(tool.pending_path(self.out_dir).read_text())
        first_key = note.pop("batch_id") and note["idempotency_key"]
        tool.pending_path(self.out_dir).write_text(__import__("json").dumps(note))
        self.calls.clear()
        tool.finish_pending_batch(self.out_dir, "key", "txt")
        self.assertEqual([call[2] for call in self.calls if call[0] == "POST"], [first_key])


if __name__ == "__main__":
    unittest.main()
