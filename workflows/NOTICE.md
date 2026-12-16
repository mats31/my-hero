# Notice for the files derived from the FLUX model's materials

Some files in this repository are adapted from materials that Black Forest Labs publishes with
FLUX 3 Image Klein. They are covered by the FLUX Kommunity License, not by the licence of the
rest of this repository. A copy of that licence is in `FLUX_KOMMUNITY_LICENSE.md`, next to this file.

> This FLUX Model is licensed by Black Forest Labs Inc. under the FLUX Kommunity License.
> Copyright Black Forest Labs Inc. IN NO EVENT SHALL BLACK FOREST LABS INC. BE LIABLE FOR ANY
> CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE,
> ARISING FROM, OUT OF OR IN CONNECTION WITH USE OF THIS MODEL.

## Files concerned, and how they were modified

| File | Origin | Modification |
|---|---|---|
| `workflows/klein_t2i_api.json` | BFL's official ComfyUI text-to-image workflow for Klein | Rewritten by hand from the interface format to the API format; node ids renamed; file names set to the int8 and w4a8 weights (the LoRA loader is not in the file: `pipeline/comfy.py` adds it at run time) |
| `workflows/klein_edit_api.json` | BFL's official ComfyUI edit workflow for Klein | Same rewriting; reference-image inputs wired for one or two images |
| `pipeline/prompts/klein_upsampler_system_t2i.txt`, `pipeline/prompts/klein_upsampler_system_edit.txt` | The system prompts of the prompt upsampler in those workflows | Copied as text files so the Python client can send them |

No model weights are in this repository: neither Klein's, nor the style LoRA trained on it (a
LoRA is a derivative of the model under that licence, and it is not distributed here).

This project is not affiliated with, sponsored by or endorsed by Black Forest Labs. "FLUX" is
used only to name the models the pipeline calls.
