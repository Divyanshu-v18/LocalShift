import platform
from io import BytesIO
from pathlib import Path
import pytest
from PIL import Image, ImageDraw, ImageFont

@pytest.mark.skipif(platform.system()!='Darwin',reason='Apple Vision requires macOS')
def test_apple_vision_recognizes_local_image():
    from localshift_py.platform.macos import MacPlatform
    # The OCR method uses only Vision and requires no monitor/tray instance.
    image=Image.new('RGB',(1000,240),'white')
    font_path=Path('/System/Library/Fonts/Supplemental/Arial.ttf')
    font=ImageFont.truetype(str(font_path),70) if font_path.is_file() else ImageFont.load_default(size=70)
    ImageDraw.Draw(image).text((35,65),'LOCAL SHIFT 123',font=font,fill='black')
    with BytesIO() as data:
        image.save(data,format='PNG'); result=MacPlatform.recognize_text(None,data.getvalue())
    assert 'LOCAL SHIFT 123' in ' '.join(result.upper().split())
