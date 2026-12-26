import random
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Optional, Tuple, Union

from PIL import Image, ImageDraw, ImageFont

from gp_disguise.config import Config


class MediaHider:
    """Handles hiding data in media files."""

    def __init__(self, config: Config) -> None:
        """Initialize the MediaHider with configuration."""
        self.config = config

    def hide_file(self, input_file: Path, output_file: Optional[Path] = None) -> Path:
        """
        Hide a file in a media container.

        Args:
            input_file: Path to the file to hide
            output_file: Optional output path (auto-generated if None)

        Returns:
            Path to the created media file

        Raises:
            FileNotFoundError: If input file doesn't exist
            subprocess.CalledProcessError: If video generation fails
        """
        if not input_file.exists():
            raise FileNotFoundError(f"Input file not found: {input_file}")

        # Generate output filename if not provided
        if output_file is None:
            suffix = ".mp4" if self.config.is_video else ".bmp"
            output_file = input_file.parent / f"{input_file.name}{suffix}"

        # Ensure output path has correct extension
        if self.config.is_video and not output_file.suffix == ".mp4":
            output_file = output_file.with_suffix(".mp4")
        elif not self.config.is_video and not output_file.suffix == ".bmp":
            output_file = output_file.with_suffix(".bmp")

        # Create media file
        if self.config.is_video:
            self._generate_video(output_file, input_file.name)
        else:
            self._generate_image(output_file, input_file.name)

        # Append hidden data
        self._append_data(output_file, input_file)

        return output_file

    @staticmethod
    def _filename_font(
        filename: str, size: int
    ) -> Union[ImageFont.FreeTypeFont, ImageFont.ImageFont]:
        """Use a Japanese system font for names outside the ASCII range."""
        if filename.isascii():
            return ImageFont.load_default(size=size)

        for font in (
            "meiryo.ttc",
            "YuGothM.ttc",
            "msgothic.ttc",
            "ヒラギノ角ゴシック W3.ttc",
            "NotoSansCJK-Regular.ttc",
            "NotoSansJP-Regular.ttf",
            "NotoSansJP-VF.ttf",
            "ipag.ttf",
        ):
            try:
                return ImageFont.truetype(font, size)
            except OSError:
                continue
        raise OSError("No Japanese font found. Install Noto Sans CJK JP to use --show-filename.")

    def _render_filename(self, filename: str, width: int, height: int) -> Image.Image:
        """Wrap the full name to the frame width and shrink it until it fits."""
        image = Image.new("RGB", (width, height), self._generate_random_color())
        draw = ImageDraw.Draw(image)
        size = max(1, min(width // 14, height // 8))
        while size > 0:
            font = self._filename_font(filename, size)
            lines = [""]
            for char in filename:
                if lines[-1] and font.getlength(lines[-1] + char) > width * 0.9:
                    lines.append("")
                lines[-1] += char

            text = "\n".join(lines)
            stroke = max(1, size // 16)
            left, top, right, bottom = draw.multiline_textbbox(
                (0, 0), text, font=font, align="center", stroke_width=stroke
            )
            if right - left <= width and bottom - top <= height:
                origin = ((width - right - left) // 2, (height - bottom - top) // 2)
                draw.multiline_text(
                    origin,
                    text,
                    font=font,
                    align="center",
                    fill="white",
                    stroke_width=stroke,
                    stroke_fill="black",
                )
                return image
            size = size * 4 // 5

        raise ValueError("Frame too small to display the filename")

    def _generate_image(self, output_path: Path, filename: str) -> None:
        """Generate a BMP image with random color."""
        width = self.config.image_width
        height = self.config.image_height
        if self.config.show_filename:
            self._render_filename(filename, width, height).save(output_path)
            return

        # BMP Header
        file_size = 54 + (width * height * 3)  # header size + pixel data
        bmp_header = b"BM" + struct.pack("<I", file_size) + b"\x00\x00" + b"\x00\x00" + b"\x36\x00\x00\x00"

        # DIB Header
        dib_header = (
            b"\x28\x00\x00\x00"
            + struct.pack("<I", width)
            + struct.pack("<I", height)
            + b"\x01\x00"
            + b"\x18\x00"
            + b"\x00\x00\x00\x00"
            + struct.pack("<I", width * height * 3)
            + b"\x13\x0b\x00\x00"
            + b"\x13\x0b\x00\x00"
            + b"\x00\x00\x00\x00"
            + b"\x00\x00\x00\x00"
        )

        # Pixel Data
        color = self._generate_random_color()
        pixel_data = bytearray()
        for _ in range(height):
            for _ in range(width):
                pixel_data.extend(color)

        # Write to file
        with open(output_path, "wb") as f:
            f.write(bmp_header)
            f.write(dib_header)
            f.write(pixel_data)

    def _generate_video(self, output_path: Path, filename: str) -> None:
        """Generate an MP4 video with random color background."""
        width = self.config.video_width
        height = self.config.video_height
        frame = None
        if self.config.show_filename:
            frame = self._render_filename(filename, width, height).tobytes()
            source = [
                "-f",
                "rawvideo",
                "-pixel_format",
                "rgb24",
                "-video_size",
                f"{width}x{height}",
                "-i",
                "pipe:0",
                "-vf",
                "loop=loop=-1:size=1",
            ]
        else:
            color_hex = self._rgb_to_hex(*self._generate_random_color())
            source = ["-f", "lavfi", "-i", f"color={color_hex}:s={width}x{height}"]

        command = [
            "ffmpeg",
            "-y",  # Overwrite output file without asking
            *source,
            "-t",
            str(self.config.video_duration),  # Duration
            "-pix_fmt",
            "yuv420p",  # Pixel format for web compatibility
            str(output_path),
        ]

        subprocess.run(command, input=frame, check=True, capture_output=True)

    def _append_data(self, media_file: Path, data_file: Path) -> None:
        """Append hidden data to the media file."""
        # Prepare metadata
        filename = data_file.name.encode("utf-8")
        filename_length = struct.pack("I", len(filename))

        # Create temporary file
        temp_file = media_file.with_suffix(media_file.suffix + ".temp")

        with open(media_file, "rb") as mf, open(data_file, "rb") as df, open(temp_file, "wb") as tf:
            # Copy original media
            shutil.copyfileobj(mf, tf, self.config.chunk_size)

            # Write separator and metadata
            tf.write(self.config.separator)
            tf.write(filename_length)
            tf.write(filename)

            # Append data
            shutil.copyfileobj(df, tf, self.config.chunk_size)

        # Replace original with modified
        temp_file.replace(media_file)

    @staticmethod
    def _generate_random_color() -> Tuple[int, int, int]:
        """Generate a random RGB color."""
        return (
            random.randint(0, 255),
            random.randint(0, 255),
            random.randint(0, 255),
        )

    @staticmethod
    def _rgb_to_hex(r: int, g: int, b: int) -> str:
        """Convert RGB color to hexadecimal string."""
        return f"#{r:02x}{g:02x}{b:02x}"
