import sys
import unittest
import tempfile
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "kaggle")
)

import kernel


class TestAudioValidation(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_supported_audio_extension(self):
        audio = self.folder / "sample.m4a"
        audio.write_bytes(b"test data")

        self.assertTrue(kernel.valid_audio_file(audio))

    def test_missing_audio_file(self):
        audio = self.folder / "missing.m4a"

        self.assertFalse(kernel.valid_audio_file(audio))

    def test_empty_audio_file(self):
        audio = self.folder / "empty.m4a"
        audio.touch()

        self.assertFalse(kernel.valid_audio_file(audio))

    def test_unsupported_extension(self):
        audio = self.folder / "sample.txt"
        audio.write_text("test data")

        self.assertFalse(kernel.valid_audio_file(audio))

    def test_directory_is_not_audio(self):
        folder = self.folder / "sample.mp3"
        folder.mkdir()

        self.assertFalse(kernel.valid_audio_file(folder))


class TestYouTubeValidation(unittest.TestCase):

    def test_valid_youtube_url(self):
        self.assertTrue(
            kernel.valid_youtube_url(
                "https://www.youtube.com/watch?v=jNQXAC9IVRw"
            )
        )

    def test_valid_short_url(self):
        self.assertTrue(
            kernel.valid_youtube_url(
                "https://youtu.be/jNQXAC9IVRw"
            )
        )

    def test_invalid_url(self):
        self.assertFalse(
            kernel.valid_youtube_url(
                "https://example.com/video"
            )
        )

    def test_empty_url(self):
        self.assertFalse(
            kernel.valid_youtube_url("")
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)