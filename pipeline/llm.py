"""The language model behind the pipeline agent (steps 1 and 6 of the pipeline).

The agent is a Python program that must run without a person or a chat session
behind it, so it talks to a model through this one small interface:

    model.ask(system, prompt, image=None) -> str

`LocalModel` is the model that ships with the FLUX 3 Klein workflow: the Qwen
language model ComfyUI already loads to rewrite prompts. It reads text and
images, runs on the local GPU and costs nothing. It is a small model: the agent
is written to ask it short, closed questions and to check every answer.

Another backend (a hosted model reached with an API key) only has to offer the
same `ask` method.
"""

from __future__ import annotations

import time
from pathlib import Path

from pipeline.comfy import Comfy

MODELS = {
    # name -> file in ComfyUI's models/text_encoders/
    "qwen9b": "qwen3.5_9b_flux3_prompt_upsampler_w4a8.safetensors",
    # The 4B model that serves as Klein's text encoder was tried too: as a generator it
    # returns an empty string for every question.
}


class LocalModel:
    def __init__(self, name: str = "qwen9b", comfy: Comfy | None = None) -> None:
        self.name = name
        self.file = MODELS[name]
        self.comfy = comfy or Comfy()
        self.calls: list[dict] = []  # every exchange, for the run log

    def ask(
        self,
        system: str,
        prompt: str,
        image: Path | None = None,
        *,
        max_length: int = 400,
        seed: int = 0,
        temperature: float = 0.2,
    ) -> str:
        workflow = {
            "loader": {
                "class_type": "CLIPLoader",
                "inputs": {"clip_name": self.file, "type": "flux3", "device": "default"},
            },
            "generate": {
                "class_type": "TextGenerate",
                "inputs": {
                    "clip": ["loader", 0],
                    "prompt": prompt,
                    "system_prompt": system,
                    "max_length": max_length,
                    "sampling_mode": "on",
                    "sampling_mode.temperature": temperature,
                    # top_k 1 always takes the most likely word: same question, same answer.
                    "sampling_mode.top_k": 1 if seed == 0 else 40,
                    "sampling_mode.top_p": 0.95,
                    "sampling_mode.min_p": 0.0,
                    "sampling_mode.repetition_penalty": 1.0,
                    "sampling_mode.seed": seed,
                    "sampling_mode.presence_penalty": 0.0,
                    "thinking": False,
                    "use_default_template": True,
                    "mtp": "off",
                },
            },
            "out": {"class_type": "PreviewAny", "inputs": {"source": ["generate", 0]}},
        }
        if image is not None:
            uploaded = self.comfy.upload_image(Path(image))
            workflow["image"] = {"class_type": "LoadImage", "inputs": {"image": uploaded}}
            workflow["generate"]["inputs"]["image"] = ["image", 0]
        started = time.time()
        entry = self.comfy.run(workflow)
        text = entry["outputs"]["out"]["text"]
        answer = (text[0] if isinstance(text, list) else text).strip()
        self.calls.append(
            {
                "model": self.name,
                "system": system,
                "prompt": prompt,
                "image": str(image) if image else None,
                "seed": seed,
                "answer": answer,
                "seconds": round(time.time() - started, 1),
            }
        )
        return answer
