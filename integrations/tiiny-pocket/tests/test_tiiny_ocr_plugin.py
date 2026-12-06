import base64
import json
import tempfile
import unittest
from pathlib import Path

from tiiny_ocr_tool import build_ocr_request, extract_ocr_text


class TiinyOcrToolTests(unittest.TestCase):
    def test_builds_local_pp_ocrv6_medium_request(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "receipt.png"
            image.write_bytes(b"png-placeholder")

            request = build_ocr_request(
                "http://192.168.1.50/v1",
                "test-key",
                str(image),
            )

            self.assertEqual(
                request.full_url,
                "http://192.168.1.50/v1/ocr?model=PaddlePaddle%2FPP-OCRv6-Medium",
            )
            body = json.loads(request.data.decode("utf-8"))
            self.assertEqual(body["response_format"], "json")
            self.assertEqual(
                body["input"],
                "data:image/png;base64," + base64.b64encode(b"png-placeholder").decode("ascii"),
            )
            self.assertEqual(request.get_header("Authorization"), "Bearer test-key")

    def test_rejects_public_endpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "receipt.png"
            image.write_bytes(b"png-placeholder")
            with self.assertRaises(ValueError):
                build_ocr_request("https://example.com/v1", "test-key", str(image))

    def test_extracts_text_from_tiiny_response(self):
        self.assertEqual(extract_ocr_text({"data": [{"text": "Amount: 12.50"}]}), "Amount: 12.50")


if __name__ == "__main__":
    unittest.main()
