"""Minimal client for a local ComfyUI server, driven by API-format workflows.

A workflow in "API format" is a flat JSON object: one entry per node, each with a
`class_type` and its `inputs`. An input is either a literal value or a link written
as `[source_node_id, output_index]`. This is the format ComfyUI executes; the
graph you see in the browser is a richer file that the UI converts to this.
Driving ComfyUI from a script means: load that JSON, change a few inputs, POST it
to `/prompt`, wait for the job in `/history`, then download the outputs.
"""

from __future__ import annotations

import copy
import json
import math
import time
import uuid
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / "workflows"
PROMPTS = Path(__file__).resolve().parent / "prompts"


class ComfyError(RuntimeError):
    pass


class Comfy:
    def __init__(self, base_url: str = "http://127.0.0.1:8188") -> None:
        self.base = base_url.rstrip("/")
        self.client_id = uuid.uuid4().hex

    def alive(self) -> bool:
        try:
            return requests.get(f"{self.base}/system_stats", timeout=3).ok
        except requests.RequestException:
            return False

    def vram_free_gib(self) -> float:
        stats = requests.get(f"{self.base}/system_stats", timeout=5).json()
        return stats["devices"][0]["vram_free"] / 2**30

    def upload_image(self, path: Path) -> str:
        """Copy a local image into ComfyUI's input folder; returns the name LoadImage expects."""
        with open(path, "rb") as fh:
            resp = requests.post(
                f"{self.base}/upload/image",
                files={"image": (path.name, fh, "image/png")},
                data={"overwrite": "true"},
                timeout=60,
            )
        resp.raise_for_status()
        return resp.json()["name"]

    def run(self, workflow: dict, timeout_s: float = 1800.0) -> dict:
        """Queue a workflow and block until it finishes. Returns the history entry."""
        resp = requests.post(
            f"{self.base}/prompt",
            json={"prompt": workflow, "client_id": self.client_id},
            timeout=30,
        )
        if not resp.ok:
            raise ComfyError(f"ComfyUI rejected the workflow: {resp.text[:2000]}")
        prompt_id = resp.json()["prompt_id"]

        deadline = time.time() + timeout_s
        while time.time() < deadline:
            time.sleep(1.0)
            hist = requests.get(f"{self.base}/history/{prompt_id}", timeout=30).json()
            entry = hist.get(prompt_id)
            if not entry:
                continue
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                raise ComfyError(json.dumps(status.get("messages", []))[:4000])
            if status.get("completed"):
                return entry
        raise ComfyError(f"Timed out after {timeout_s:.0f} s waiting for {prompt_id}")

    def fetch_image(self, ref: dict, dest: Path) -> Path:
        resp = requests.get(
            f"{self.base}/view",
            params={
                "filename": ref["filename"],
                "subfolder": ref.get("subfolder", ""),
                "type": ref.get("type", "output"),
            },
            timeout=120,
        )
        resp.raise_for_status()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(resp.content)
        return dest


def load_workflow(name: str) -> dict:
    return json.loads((WORKFLOWS / name).read_text())


def klein_t2i(
    comfy: Comfy,
    prompt: str,
    dest: Path,
    *,
    width: int = 1024,
    height: int = 1024,
    seed: int = 0,
    upsample: bool = True,
    steps: int = 16,
    lora: str | None = None,
    lora_strength: float = 1.0,
) -> dict:
    """Text to image with FLUX 3 Image Klein (distilled, int8) on the local GPU.

    `lora` is a file name inside ComfyUI's `models/loras/`. It is applied to the
    image model only (the LoRA was trained on the image model, not on the text
    encoder), between the model loader and the sampling settings.

    Klein is trained on long scene captions, so a short prompt is first rewritten
    by the prompt upsampler (a separate language model). With `upsample=False`
    the prompt goes to the image model as written: only do that when `prompt`
    already is a full caption.
    """
    wf = copy.deepcopy(load_workflow("klein_t2i_api.json"))
    if upsample:
        g = math.gcd(width, height)
        wf["upsampler"]["inputs"]["prompt"] = (
            f"TARGET CANVAS: {width // g}:{height // g}\n{prompt}"
        )
        wf["upsampler"]["inputs"]["system_prompt"] = (
            PROMPTS / "klein_upsampler_system_t2i.txt"
        ).read_text()
        wf["upsampler"]["inputs"]["sampling_mode.seed"] = seed
    else:
        for node in ("upsampler_loader", "upsampler", "caption_out"):
            del wf[node]
        wf["positive"]["inputs"]["text"] = prompt
    for node in ("sampling", "latent"):
        wf[node]["inputs"]["width"] = width
        wf[node]["inputs"]["height"] = height
    wf["sampler"]["inputs"]["seed"] = seed
    wf["sampler"]["inputs"]["steps"] = steps
    wf["save"]["inputs"]["filename_prefix"] = dest.stem
    if lora:
        wf["lora"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["unet", 0],
                "lora_name": lora,
                "strength_model": lora_strength,
            },
        }
        wf["sampling"]["inputs"]["model"] = ["lora", 0]

    t0 = time.time()
    entry = comfy.run(wf)
    seconds = time.time() - t0

    outputs = entry["outputs"]
    comfy.fetch_image(outputs["save"]["images"][0], dest)
    caption = prompt
    if upsample:
        text = outputs.get("caption_out", {}).get("text")
        caption = text[0] if isinstance(text, list) and text else caption
    meta = {
        "prompt": prompt,
        "caption": caption,
        "width": width,
        "height": height,
        "seed": seed,
        "steps": steps,
        "upsample": upsample,
        "lora": lora,
        "lora_strength": lora_strength if lora else None,
        "seconds": round(seconds, 1),
        "file": str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest),
    }
    dest.with_suffix(".json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return meta


def klein_edit(
    comfy: Comfy,
    prompt: str,
    references: list[Path],
    dest: Path,
    *,
    width: int = 1024,
    height: int = 1024,
    seed: int = 0,
    upsample: bool = True,
    steps: int = 16,
    lora: str | None = None,
    lora_strength: float = 1.0,
) -> dict:
    """Edit or recompose from up to 10 reference images with Klein (distilled, int8).

    The references are not pasted into the result. Each one is encoded by the
    autoencoder and handed to the model as extra context next to the text, so the
    model can copy identity, costume and style while drawing a new image.
    The upsampler sees the same images, which is how a one-line request becomes a
    caption that names what to keep from each reference.
    """
    if not 1 <= len(references) <= 10:
        raise ValueError("Klein takes 1 to 10 reference images")
    wf = copy.deepcopy(load_workflow("klein_edit_api.json"))
    for i, ref in enumerate(references):
        name = comfy.upload_image(ref)
        wf[f"ref_{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        wf["ref_batch"]["inputs"][f"images.image{i}"] = [f"ref_{i}", 0]
        wf["references"]["inputs"][f"images.image{i}"] = [f"ref_{i}", 0]
    if upsample:
        wf["request"]["inputs"]["values.a"] = prompt
        wf["upsampler"]["inputs"]["system_prompt"] = (
            PROMPTS / "klein_upsampler_system_edit.txt"
        ).read_text()
        wf["upsampler"]["inputs"]["sampling_mode.seed"] = seed
    else:
        for node in ("upsampler_loader", "upsampler", "caption_out", "request", "ref_batch"):
            del wf[node]
        wf["positive"]["inputs"]["text"] = prompt
    for node in ("sampling", "latent"):
        wf[node]["inputs"]["width"] = width
        wf[node]["inputs"]["height"] = height
    wf["sampler"]["inputs"]["seed"] = seed
    wf["sampler"]["inputs"]["steps"] = steps
    wf["save"]["inputs"]["filename_prefix"] = dest.stem
    if lora:
        wf["lora"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["unet", 0],
                "lora_name": lora,
                "strength_model": lora_strength,
            },
        }
        wf["sampling"]["inputs"]["model"] = ["lora", 0]

    t0 = time.time()
    entry = comfy.run(wf)
    seconds = time.time() - t0

    outputs = entry["outputs"]
    comfy.fetch_image(outputs["save"]["images"][0], dest)
    caption = prompt
    if upsample:
        text = outputs.get("caption_out", {}).get("text")
        caption = text[0] if isinstance(text, list) and text else caption
    meta = {
        "prompt": prompt,
        "caption": caption,
        "references": [str(r) for r in references],
        "width": width,
        "height": height,
        "seed": seed,
        "steps": steps,
        "upsample": upsample,
        "lora": lora,
        "lora_strength": lora_strength if lora else None,
        "seconds": round(seconds, 1),
    }
    dest.with_suffix(".json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return meta
