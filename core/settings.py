"""Small immutable settings object; no UI or platform dependencies."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Settings:
    # None means save beside the input. Explicit out_dir overrides this.
    output_dir: Path | None = None
    image_quality: int = 90
    pdf_dpi: int = 144
    max_input_bytes: int = 200 * 1024 * 1024
    max_image_pixels: int = 50_000_000
    max_pdf_pages: int = 200
    # Additional limit for rasterizing an entire PDF.
    max_total_pdf_pixels: int = 200_000_000

    def __post_init__(self) -> None:
        if not 1 <= self.image_quality <= 100:
            raise ValueError("Image quality must be between 1 and 100.")
        if not 36 <= self.pdf_dpi <= 300:
            raise ValueError("PDF render DPI must be between 36 and 300.")
        if min(self.max_input_bytes, self.max_image_pixels, self.max_pdf_pages,
               self.max_total_pdf_pixels) < 1:
            raise ValueError("Safety limits must be positive.")
