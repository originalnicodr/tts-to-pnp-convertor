import json
from pathlib import Path

from tts.binary_converter import decode_binary_save, is_binary_save


def load_save(path):
    """Load a TTS save file and return it as a Python dict.

    Supported formats:
    - Plain JSON (UTF-8, with or without BOM)
    - TTS binary WorkshopUpload format
    """
    data = Path(path).read_bytes()

    # TTS binary WorkshopUpload format
    if is_binary_save(data):
        return decode_binary_save(data)

    # Plain JSON (strip optional UTF-8 BOM)
    return json.loads(data.decode("utf-8-sig"))
