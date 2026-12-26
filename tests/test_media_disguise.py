import hashlib
import subprocess
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from gp_disguise import MediaHider, MediaExtractor, Config
from gp_disguise.cli import main


class TestMediaDisguise(unittest.TestCase):
    """Test hiding and extracting data."""

    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.test_dir = Path(self.temp_dir.name)

    def tearDown(self):
        """Clean up test fixtures."""
        self.temp_dir.cleanup()

    def test_hide_and_extract_image(self):
        """Test hiding data in BMP image and extracting it."""
        # Create test file
        test_file = self.test_dir / "test_data.txt"
        test_content = b"This is secret test data!\nLine 2\nLine 3"
        test_file.write_bytes(test_content)

        # Hide in image
        config = Config(is_video=False)
        hider = MediaHider(config)
        media_file = hider.hide_file(test_file, self.test_dir / "output.bmp")

        # Verify media file exists
        self.assertTrue(media_file.exists())
        self.assertEqual(media_file.suffix, ".bmp")

        # Extract data
        extractor = MediaExtractor(config)
        extracted_file = extractor.extract_file(media_file, self.test_dir)

        # Verify extracted content
        self.assertTrue(extracted_file.exists())
        extracted_content = extracted_file.read_bytes()
        self.assertEqual(extracted_content, test_content)

    def test_hide_and_extract_video(self):
        """Test hiding data in MP4 video and extracting it."""
        # Create test file
        test_file = self.test_dir / "secret.json"
        test_content = b'{"key": "value", "number": 42}'
        test_file.write_bytes(test_content)

        # Hide in video
        config = Config(is_video=True)
        hider = MediaHider(config)
        media_file = hider.hide_file(test_file, self.test_dir / "output.mp4")

        # Verify media file exists
        self.assertTrue(media_file.exists())
        self.assertEqual(media_file.suffix, ".mp4")

        # Extract data
        extractor = MediaExtractor(config)
        extracted_file = extractor.extract_file(media_file, self.test_dir)

        # Verify extracted content
        self.assertTrue(extracted_file.exists())
        extracted_content = extracted_file.read_bytes()
        self.assertEqual(extracted_content, test_content)

    def test_filename_hidden_by_default(self):
        self._check_filename("private.bin", show_filename=False)

    def test_show_long_filename(self):
        self._check_filename("long-name_" * 16 + "100%[final].bin", show_filename=True)

    def test_show_japanese_filename(self):
        name = "日本語の長いファイル名" * 6 + " 最終版.bin"
        try:
            MediaHider._filename_font(name, 20)
        except OSError as error:
            self.skipTest(str(error))
        self._check_filename(name, show_filename=True)

    def _check_filename(self, name, show_filename):
        original = self.test_dir / name
        original.write_bytes(bytes(range(256)) * 4097)
        expected_hash = hashlib.sha256(original.read_bytes()).digest()

        for media_type, suffix in (("image", ".bmp"), ("video", ".mp4")):
            with self.subTest(media_type=media_type):
                media = self.test_dir / f"output{suffix}"
                command = ["gpd", "hide", "-t", media_type, "-o", str(media)]
                if show_filename:
                    command.append("--show-filename")
                command.append(str(original))
                with patch("sys.argv", command), patch("sys.stdout", new=StringIO()):
                    self.assertEqual(main(), 0)

                # A visible label has both white text and a black outline.
                decode = ["ffmpeg", "-v", "error", "-i", str(media)]
                pixels = subprocess.check_output(
                    decode + ["-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
                )
                contrast = max(pixels) - min(pixels)
                if show_filename:
                    self.assertGreater(contrast, 128)
                else:
                    self.assertLess(contrast, 5)

                restored = MediaExtractor(Config()).extract_file(media, self.test_dir / media_type)
                self.assertEqual(restored.name, name + ".restored")
                self.assertEqual(hashlib.sha256(restored.read_bytes()).digest(), expected_hash)

    def test_custom_separator(self):
        """Test using custom separator."""
        # Create test file
        test_file = self.test_dir / "data.bin"
        test_content = b"\x00\x01\x02\x03\x04\x05"
        test_file.write_bytes(test_content)

        # Hide with custom separator
        config = Config(is_video=False, separator=b"CUSTOM_MARKER_123")
        hider = MediaHider(config)
        media_file = hider.hide_file(test_file)

        # Extract with same separator
        extractor = MediaExtractor(config)
        extracted_file = extractor.extract_file(media_file, self.test_dir)

        # Verify content
        self.assertEqual(extracted_file.read_bytes(), test_content)

    def test_file_not_found(self):
        """Test error handling for missing files."""
        config = Config()
        hider = MediaHider(config)

        with self.assertRaises(FileNotFoundError):
            hider.hide_file(Path("nonexistent.txt"))

        extractor = MediaExtractor(config)
        with self.assertRaises(FileNotFoundError):
            extractor.extract_file(Path("nonexistent.bmp"))

    def test_no_hidden_data(self):
        """Test extracting from file without hidden data."""
        # Create regular BMP without hidden data
        clean_bmp = self.test_dir / "clean.bmp"
        clean_bmp.write_bytes(b"BM" + b"\x00" * 100)

        config = Config()
        extractor = MediaExtractor(config)

        with self.assertRaises(ValueError) as ctx:
            extractor.extract_file(clean_bmp)

        self.assertIn("No hidden data found", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
