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


if __name__ == "__main__":
    unittest.main()
