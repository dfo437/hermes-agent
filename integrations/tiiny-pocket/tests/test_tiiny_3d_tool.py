import base64
import json
import unittest
from urllib.parse import parse_qs, urlsplit
from email.parser import BytesParser
from email.policy import default

from tiiny_ocr_tool.three_d import (
    DEFAULT_3D_MODEL,
    build_3d_cancel_request,
    build_3d_pipeline_plan,
    build_3d_stage_request,
    normalize_local_base_url,
    run_3d_pipeline,
)


class Tiiny3DToolTests(unittest.TestCase):
    def test_default_model_uses_tiiny_catalog_id(self):
        self.assertEqual(DEFAULT_3D_MODEL, "Tencent/Hunyuan3D-2.1")

    def test_rejects_public_api_base_url(self):
        with self.assertRaises(ValueError):
            normalize_local_base_url("https://example.com/v1")

    def test_cancel_request_preserves_model_routing(self):
        request = build_3d_cancel_request(
            "http://192.168.1.50/v1", "test-key", DEFAULT_3D_MODEL, "task-123"
        )
        self.assertEqual(request.method, "POST")
        self.assertEqual(
            request.full_url,
            "http://192.168.1.50/v1/3d/tasks/task-123/cancel?model=Tencent%2FHunyuan3D-2.1",
        )

    def test_stage_request_encodes_model_and_multipart_inputs(self):
        request = build_3d_stage_request(
            "http://192.168.1.50/v1",
            "test-key",
            DEFAULT_3D_MODEL,
            "shape",
            {"output_precision": "draft"},
            {"image": ("source.png", b"image-bytes", "image/png")},
        )
        self.assertEqual(
            request.full_url,
            "http://192.168.1.50/v1/3d/tasks?model=Tencent%2FHunyuan3D-2.1",
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertIn("multipart/form-data; boundary=", request.get_header("Content-type"))
        self.assertIn(b'name="stage"', request.data)
        self.assertIn(b'name="params"', request.data)
        self.assertIn(b'name="image"; filename="source.png"', request.data)
        self.assertIn(b"image-bytes", request.data)

    def test_general_tiiny_tools_plugin_registers_3d_alongside_ocr(self):
        from tiiny_ocr_tool import register

        class Context:
            tools = []

            def get_config(self):
                return {"base_url": "http://127.0.0.1/v1"}

            def register_tool(self, **tool):
                self.tools.append(tool["name"])

        context = Context()
        register(context)
        self.assertEqual(set(context.tools), {"tiiny_ocr_image", "tiiny_make_3d"})

    def test_full_default_pipeline_is_textured_hunyuan_glb(self):
        caps = {
            "data": {
                "model": "hunyuan3d",
                "stages": ["shape", "simplify", "texture", "export"],
                "inputs": {
                    "shape": ["image"],
                    "simplify": ["mesh"],
                    "texture": ["image", "mesh"],
                    "export": ["material_artifact", "mesh_glb"],
                },
                "output_precisions": {"draft": {"octree_resolution": 192}},
                "inference_qualities": ["balance"],
            }
        }
        plan = build_3d_pipeline_plan(texture=True, target_faces=40000, precision="draft", quality="balance")
        self.assertEqual([stage for stage, _ in plan], ["shape", "simplify", "texture", "export"])

        submitted = {}
        calls = []
        stage_payloads = {
            "shape": ("mesh_glb", "shape.glb", "glb", b"shape-glb"),
            "simplify": ("mesh_glb", "simple.glb", "glb", b"simple-glb"),
            "texture": ("material_pbr", "material.bin", "material", b"material-bytes"),
            "export": ("mesh_glb", "final.glb", "glb", b"final-glb"),
        }

        def fake_request(request, timeout):
            parsed = urlsplit(request.full_url)
            query = parse_qs(parsed.query)
            calls.append((request.method, parsed.path, query.get("model", [None])[0]))
            if parsed.path.endswith("/3d/capabilities"):
                return caps
            if request.method == "POST" and parsed.path.endswith("/3d/tasks"):
                body = request.data
                message = BytesParser(policy=default).parsebytes(
                    f"Content-Type: {request.get_header('Content-type')}\r\nMIME-Version: 1.0\r\n\r\n".encode() + body
                )
                stage = next(
                    part.get_content().strip()
                    for part in message.iter_parts()
                    if part.get_param("name", header="content-disposition") == "stage"
                )
                task_id = f"task-{stage}"
                submitted[task_id] = stage
                return {"data": {"task_id": task_id}}
            if request.method == "GET" and "/3d/tasks/" in parsed.path:
                stage = submitted[parsed.path.rsplit("/", 1)[-1]]
                kind, filename, payload_key, raw = stage_payloads[stage]
                output = {
                    "artifact_type": kind,
                    "filename": filename,
                    "mime_type": "model/gltf-binary" if filename.endswith(".glb") else "application/octet-stream",
                    payload_key: base64.b64encode(raw).decode("ascii"),
                    "metadata": {"stage": stage},
                }
                return {"data": {"status": "completed", "result": {"output": output}}}
            raise AssertionError(f"Unexpected request: {request.method} {request.full_url}")

        glb, stages = run_3d_pipeline(
            base_url="http://192.168.1.50/v1",
            api_key="test-key",
            image_bytes=b"source-image",
            image_filename="source.png",
            image_mime="image/png",
            request_func=fake_request,
            sleep_func=lambda _: None,
            poll_interval=0,
        )
        self.assertEqual(glb, b"final-glb")
        self.assertEqual(stages, ["shape", "simplify", "texture", "export"])
        self.assertTrue(all(model == DEFAULT_3D_MODEL for _, _, model in calls))
        self.assertEqual(sum(1 for method, path, _ in calls if method == "POST" and path.endswith("/3d/tasks")), 4)


if __name__ == "__main__":
    unittest.main()
