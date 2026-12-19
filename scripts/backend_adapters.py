"""Adapters for compatible gateways and trusted local image-to-GLB workers."""
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import urllib.request
from uuid import uuid4

from codex_backend import CodexBackend, read_object


def required_env(name):
    if not os.environ.get(name):
        raise ValueError(f"Missing backend environment variable: {name}")
    return os.environ[name]


class Gateway:
    def __init__(self, root, name, spec, timeout):
        self.root, self.name, self.spec, self.timeout = Path(root), name, spec, timeout

    def post(self, path, payload):
        url = required_env(self.spec["base_url_env"]).rstrip("/") + path
        headers = {"Content-Type": "application/json"}
        if self.spec.get("api_key_env"):
            headers["Authorization"] = "Bearer " + required_env(self.spec["api_key_env"])
        data = json.dumps(dict(payload, model=self.spec["model"])).encode()
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers),
                                    timeout=self.timeout) as response:
            return json.load(response)

    def job(self, prompt):
        job = self.root / uuid4().hex
        job.mkdir(parents=True)
        (job / "prompt.txt").write_text(prompt, encoding="utf-8")
        (job / "invocation.json").write_text(json.dumps({
            "provider": self.name, "model": self.spec["model"], "kind": self.spec["kind"]
        }), encoding="utf-8")
        return job

    def chat(self, payload):
        if payload.get("stream"):
            raise ValueError("Streaming is not supported")
        job = self.job(json.dumps(payload["messages"], ensure_ascii=False))
        result = self.post("/chat/completions", payload)
        message = result["choices"][0]["message"]
        message["content"] = json.dumps(read_object(message["content"]), ensure_ascii=False)
        (job / "response.json").write_text(message["content"], encoding="utf-8")
        return result

    def generate_image(self, prompt, destination, references=()):
        from PIL import Image
        if references:
            raise ValueError(f"{self.name} is text-to-image only. Cannot use --style-reference.")
        destination = Path(destination).resolve()
        if destination.exists():
            raise FileExistsError(f"Refusing to overwrite reference image: {destination}")
        job = self.job(prompt)
        result = self.post("/images/generations", {"prompt": prompt, "n": 1})
        encoded = result["data"][0].get("b64_json")
        if not encoded:
            raise ValueError(f"{self.name} must return data[0].b64_json")
        with Image.open(BytesIO(base64.b64decode(encoded, validate=True))) as image:
            image.load()
            if min(image.size) < 256:
                raise ValueError("Reference image is too small")
            image.save(job / "reference.png", format="PNG")
        data = (job / "reference.png").read_bytes()
        if len(data) <= 1024:
            raise ValueError("Reference PNG fails mesh size preflight")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as output:
            output.write(data)
        return {"provider": self.name, "model": self.spec["model"], "path": str(destination),
                "job": str(job), "prompt": prompt, "scene_references": []}


def make_backend(router, route, root, timeout, executable="codex", model=None):
    name = route["provider"]
    spec = router.providers[name]
    if spec["kind"] in ("codex", "codex_native_image"):
        return CodexBackend(root, executable, spec.get("model", model), timeout)
    return Gateway(root, name, spec, timeout)


def command_mesh(spec, root, asset, image):
    job = Path(root).resolve() / uuid4().hex
    job.mkdir(parents=True)
    output = job / "result.glb"
    request = {"asset": asset, "image": str(image.resolve()), "output": str(output)}
    with (job / "worker.log").open("w") as log:
        subprocess.run(spec["command"], input=json.dumps(request), text=True, check=True,
                       timeout=spec.get("timeout", 1800), stdout=log, stderr=subprocess.STDOUT)
    if not output.is_file() or output.stat().st_size <= 1024:
        raise ValueError(f"Missing or undersized GLB: {output}")
    with output.open("rb") as stream:
        if stream.read(4) != b"glTF":
            raise ValueError(f"Invalid GLB header: {output}")
    return output
