import base64
import json
import tempfile
import unittest
from pathlib import Path

from tiiny_native_api import build_request


class TiinyOcrRequestTests(unittest.TestCase):
    def test_builds_native_ocr_request_for_pp_ocrv6_medium(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "sample.png"
            image.write_bytes(b"png-placeholder")

            request = build_request(
                "http://192.168.1.50/v1",
                "test-key",
                "ocr",
                None,
                None,
                image_path=str(image),
            )

            self.assertEqual(
                request.full_url,
                "http://192.168.1.50/v1/ocr?model=PaddlePaddle%2FPP-OCRv6-Medium",
            )
            payload = json.loads(request.data.decode("utf-8"))
            self.assertEqual(payload["response_format"], "json")
            self.assertEqual(
                payload["input"],
                "data:image/png;base64," + base64.b64encode(b"png-placeholder").decode("ascii"),
            )
            self.assertEqual(request.get_header("Authorization"), "Bearer test-key")


if __name__ == "__main__":
    unittest.main()
