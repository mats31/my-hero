# Type a hero, play it

**Play it:** https://my-hero-olive.vercel.app · **How it was made:** https://my-hero-olive.vercel.app/making-of.html

A pipeline that turns one typed sentence into a playable 2D hero: a clay-puppet sprite that walks and runs in four directions in a small three.js town. A local language model writes a hero sheet from the sentence. FLUX 3 Image Klein, with a style LoRA, draws three reference stills in ComfyUI. FLUX 3.1 Video animates them, timed by a grey mannequin clip. Python cuts the clips into looping sprite atlases and checks them. The site ships four heroes made this way. Nothing is generated on the site itself.

## The pipeline

| Step | Files | What it produces |
|---|---|---|
| 1. Sentence to hero sheet (the agent) | `pipeline/hero.py` (`guard`, `write_bible`), `pipeline/llm.py`, `pipeline/prompts/agent_guard.txt`, `agent_archetype.txt`, `agent_bible.txt` | `bible.json`: name, class, kind, build, head, top, bottom, feet, prop, sign, four stats. A sentence that names an existing work is reduced to its archetype first. Colours are dealt by the code. |
| 2. Reference stills | `pipeline/hero.py` (`make_hero`, `check_still`), `pipeline/comfy.py`, `workflows/klein_t2i_api.json`, `workflows/klein_edit_api.json`, `pipeline/prompts/agent_qc.txt` | `front.png` from text, `side.png` and `back.png` edited from the front still, all with the LoRA. Each still is measured and asked closed questions, up to three attempts per view. |
| 3. Mannequin timing clips | `pipeline/blockout3d.py` (walk, 24-frame cycle), `pipeline/blockout_run.py` (run, 16-frame cycle), both built on `pipeline/blockout.py` | `walk_{side,front,back}.mp4` and `run_{side,front,back}.mp4`: a grey mannequin moving in place, 5 s, 960 x 960, 24 fps, one shared clock for the three views. |
| 4. Animation clips | `pipeline/j2_video.py`, `pipeline/bfl.py` | One 5 s clip per view and motion from FLUX 3.1 Video (fast mode, `hd`, 1:1). References: the still of that view, a second still, and the mannequin clip as motion reference. Every call is written to `ledger/bfl_spend.jsonl`. |
| 5. Sprite atlas | `pipeline/sprites.py` (called by `j2_video.build_atlas`) | Cut-out on the green backdrop, loop cut on the mannequin's period, drift removal, crop, packing. One PNG and one JSON per clip: frames, anchor on the feet, ground speed. |
| 6. Quality control | `pipeline/qc.py` | `qc.json`: loop seam, wrap step, drift, size swing, foot slip, colour distance to the still, and closed questions on three frames per direction. A fault shared by the still is reported as upstream and not re-rolled. Walk clips only. |
| 7. World export | `pipeline/make.py` (`export`), `pipeline/j3_world.py`, `pipeline/headsize.py` | Full-size walk atlases and a hero card in `runs/viewer/heroes/<slug>/` (not in git). Then the town's pieces and the heroes repacked as WebP at 320 px cells, with a standing pose and the run sheets, in `web/public/world/` with `world.json`. |
| 8. The three.js world | `web/index.html`, `web/src/world/` (`main.js`, `layout.js`, `shaders.js`, `post.js`, `audio.js`) | A town at dusk made of 29 upright cut-out pieces. Keyboard and touch controls, four heroes to swap between, nine lanterns to light. From 1 December to 6 January a Christmas tree stands next to the fountain and lights up with the last lantern, and snow lies in drifts on the square, drawn by the ground's shader; whoever walks on it leaves footprints that close up after a while (`?xmas=1` or `?xmas=0` forces the season). |

`pipeline/make.py` chains steps 1, 2, 4, 5, 6 and the first half of 7 for the walk clips. Run clips and the world export are separate commands.

The mannequin is the mechanism that makes the loops work. A video model left alone walks at its own pace, so the cycle length changes from clip to clip. With a template that repeats exactly every 24 frames as a motion reference, the generated walk repeats every 24 frames too. All views share one clock, so the sprite can turn mid-stride.

## Repository map

| Path | Content |
|---|---|
| `pipeline/make.py` | One command from a sentence to checked walk atlases. |
| `pipeline/hero.py`, `llm.py`, `comfy.py` | The agent, the local model interface, the ComfyUI client. |
| `pipeline/bfl.py`, `j2_video.py` | FLUX 3.1 Video client with ledger and ceiling; clip prompts and atlas build per hero and view. |
| `pipeline/sprites.py`, `qc.py`, `headsize.py`, `preview.py`, `j2_board.py` | Sprite extraction, quality control, head-size ruler between walk and run, preview clips. |
| `pipeline/blockout.py`, `blockout3d.py`, `blockout_run.py` | The mannequin templates. |
| `pipeline/j3_world.py` | Town pieces (generate, cut out, export) and hero export for the world. |
| `pipeline/j1_dataset.py`, `j1_train.py`, `runpod.py`, `j1_lora_test.py` | LoRA dataset builder, remote training driver, rented-GPU client with spend guard, checkpoint test. |
| `pipeline/j0_video.py`, `j1_styles.py`, `j1_video.py`, `pixelate.py` | Earlier experiments kept for the record: three ways to steer the video model, four style tracks, a pixel-art pass. `j1_styles.py` is still imported by the dataset builder. |
| `pipeline/prompts/` | The agent's instructions (`agent_*.txt`) and the two system prompts of Klein's prompt upsampler. |
| `workflows/` | Two ComfyUI workflows in API format: text to image and edit from references. With their notice and a copy of the FLUX Kommunity License. |
| `workflows/lora/` | AI Toolkit config (`clay_lora.yaml`) and the two scripts that run on the rented machine. |
| `ledger/` | Spend ledgers and ceilings for the BFL API and the GPU rental. |
| `web/` | Vite + three.js site: the town (`index.html`) and the making-of (`making-of.html`). `public/world/` holds the assets the town loads, `public/making-of/` the making-of's pictures. `viewer.html` and `film/cards.html` are development tools. `tests/` holds headless-browser scripts: the checks, the stills, the film. |
| `pipeline/j4_makingof.py`, `j4_film.py` | Build the making-of's pictures and assemble the short film, from files already in `runs/`. Nothing is generated. |
| `LICENSE`, `workflows/NOTICE.md` | MIT for the code; the notice and licence copy for the files adapted from BFL's workflows. |

The prefixes `j0` to `j4` are the milestones of the build, in order. Not in the repository: `runs/` (all generated media and logs), `vendor/` (the ComfyUI checkout), model weights, the trained LoRA, `.env`.

## Reproduce it

To run the site only, Node and pnpm are enough: skip to "The site". The rest is needed to make new heroes.

### Prerequisites

- Hardware used: RTX 3080 Ti with 12 GB of VRAM (about 8.8 GB free at idle), 31 GB of RAM, WSL2 with Ubuntu 20.04. ComfyUI, PyTorch and the weights take 33 GB on disk.
- Python 3.12 through `uv`. Node 22 and pnpm 10.
- ComfyUI in `vendor/ComfyUI` with its own virtual environment (version used: 0.48, PyTorch 2.14 for CUDA 13.0). No custom node was installed. Follow ComfyUI's own instructions to install it.
- The Klein weights, in ComfyUI's model folders. The file names are those the workflows load:

| File | Folder under `vendor/ComfyUI/models/` | Size | Role |
|---|---|---|---|
| `flux3-image-klein-int8-convrot.safetensors` | `diffusion_models/` | 5.8 GB | Klein, distilled, int8 |
| `qwen3vl_4b_int8_convrot.safetensors` | `text_encoders/` | 4.9 GB | Klein's text encoder |
| `qwen3.5_9b_flux3_prompt_upsampler_w4a8.safetensors` | `text_encoders/` | 6.7 GB | Prompt upsampler, also the agent's language model |
| `flux2-vae.safetensors` | `vae/` | 0.3 GB | Autoencoder |
| `clay_000002000.safetensors` | `loras/` | about 160 MB | The style LoRA (not distributed, see below) |

The Klein repositories on Hugging Face are gated (`black-forest-labs/flux-3-image-klein`, `-base`, `-comfy`): accept their licence first. The model card's download command fetches the `int8` upsampler (9.8 GB); the workflows use the `w4a8` file.

- Keys in `.env` (copy `.env.example`): `BFL_API_KEY` for the clips, `HF_TOKEN` for the gated weights and the training run, `RUNPOD_API_KEY` for the rented GPU. The agent needs no key: it runs on the local upsampler model.

### Commands

Run the Python commands from the repository root, inside the environment (`source .venv/bin/activate`, or prefix them with `uv run`).

```bash
# 1. Python environment
uv sync

# 2. ComfyUI (the pipeline expects http://127.0.0.1:8188, set in pipeline/comfy.py)
cd vendor/ComfyUI && .venv/bin/python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch

# 3. Mannequin templates, once (local, free). j2_video.py reads these two folders.
python -m pipeline.blockout3d runs/j0/blockout3d
python -m pipeline.blockout_run runs/j3/run_template

# 4. One hero. First the free part only, to look at the stills.
python -m pipeline.make "a shy lighthouse keeper who talks to seagulls" --slug keeper --stills-only
#    Then the same command without the flag: three paid walk clips, atlases, quality control, export.
python -m pipeline.make "a shy lighthouse keeper who talks to seagulls" --slug keeper

# 5. Run clips, one paid call per view (not part of make.py)
python -m pipeline.j2_video keeper side --motion run
python -m pipeline.j2_video keeper front --motion run
python -m pipeline.j2_video keeper back --motion run
```

Everything about a hero lands in `runs/j2/heroes/<slug>/`: the sheet, the stills, every attempt, every question put to the model, the clips, the atlases, `qc.json`, `make.json`.

- `--stills-only` stops before any paid call. `--no-reroll` forbids the automatic second clip. `python -m pipeline.j2_video <slug> <view> --dry` prints the prompt and the expected cost and sends nothing.
- A step whose output is on disk is not redone, and a clip already paid for is never asked for again: if only its atlas is missing, the atlas is rebuilt. Re-running `make` on a finished hero repeats quality control and export. If quality control then fails, a re-roll is paid for unless `--no-reroll` is given.
- `make.py` does not pay for clips when a still failed its checks three times, and exports nothing when quality control fails.

### Paid steps and ceilings

- Each clip is one call to FLUX 3.1 Video: 5 s, fast mode, `hd`, with references. List price 55 credits (1 credit = 0.01 $). This project's clips with references cost 27.5 credits each under a launch promotion that ends on 2026-12-23; `pipeline/bfl.py` then expects 41.25 until 2027-01-06 and 55 after.
- One hero: three walk clips, 82.5 credits at the promotional rate. Three run clips: 82.5 more. A re-roll: 27.5 per direction.
- `ledger/budget.json` holds `cap_credits`, a cumulative ceiling. Before sending anything, `bfl.generate_video` adds the expected cost to the total of `ledger/bfl_spend.jsonl` and refuses if the sum passes the ceiling. The ledger in this repository is the author's: 1125 spent under a ceiling of 1180. Start from an empty `bfl_spend.jsonl` and your own ceiling.
- The stills, the agent, the atlases and quality control run locally and cost nothing.

### The world

```bash
python -m pipeline.j3_world generate   # 24 kinds of piece, two seeds each, Klein without the LoRA
python -m pipeline.j3_world ground     # the cobblestone texture
python -m pipeline.j3_world sheet      # contact sheet of the cut-outs
python -m pipeline.j3_world export     # pieces and heroes -> web/public/world/ and world.json
```

`export` is fitted to the four published heroes. `ROSTER` in `pipeline/j3_world.py` lists their slugs, and `CHOSEN` lists the seed picked by eye for each piece. It reads `runs/j2/heroes/<slug>/` and `runs/viewer/heroes/<slug>/`, so the four heroes must have been made first under those slugs. The page is fitted to them too: spawn points and colours in `web/src/world/layout.js`, one action per hero in `web/src/world/main.js`. A new hero needs an entry in each.

### The site

```bash
cd web
pnpm install
pnpm dev          # the world at http://localhost:5173/
pnpm build        # the world and the making-of page, in web/dist/
```

The published assets in `web/public/world/` are all the world page needs. In development, `/viewer.html?hero=<slug>` shows one hero's full-size atlases; the dev server serves them from `runs/viewer/heroes/`, so it works only for heroes made locally. Two addresses are filled in at build time (`web/vite.config.js`): `SITE_URL` for the link previews (on Vercel the project's own address is used when it is not set) and `REPO_URL` for the making-of's link to the repository, which is this one unless you set it (a fork should): `SITE_URL=https://... REPO_URL=https://... pnpm build`.

Tests drive a headless browser against the dev server on `127.0.0.1:5173`:

```bash
pnpm exec vite --host 127.0.0.1 --port 5173 --strictPort    # terminal 1
CHROME=/path/to/chrome-headless-shell node tests/world.mjs  # terminal 2: 21 checks, screenshots in runs/j3/shots/
```

`playwright-core` does not download a browser. Without `CHROME`, the scripts look for one fixed headless-shell build under `~/.cache/ms-playwright/`; `WORLD_URL` changes the address.

The short film is made the same way, one frame at a time: `node tests/film.mjs` films seven scenes of the site and the pipeline cards (`web/film/cards.html`) into `runs/j4/film/` and renders the page's own sound offline; `python -m pipeline.j4_film` assembles `runs/j4/film.mp4` (1920 x 1080, 44 s). `FILM_FORMAT=tall node tests/film.mjs` then `python -m pipeline.j4_film tall` make the upright cut, `runs/j4/film_tall.mp4` (1080 x 1920, 28 s): the same scenes in the page's upright layout, without the cards. The cards read source clips from `runs/`, so the film can only be rebuilt on a machine that ran the pipeline. `node tests/film_walkthrough.mjs [phone]` films a longer scripted walk into `runs/j3/film/`. `python -m pipeline.j4_makingof` rebuilds the making-of's pictures from `runs/`.

### The LoRA

The style LoRA was trained with AI Toolkit on the Klein base checkpoint and is used on the distilled one.

- Dataset: `python -m pipeline.j1_dataset generate`, then `clean`, then `sheet`. Twelve heroes, three views each, drawn by Klein from text, sorted by eye (the `REJECT` table in the script), cut out and put back on one flat green at one scale. 82 images generated, 47 kept, one caption each. Output: `runs/j1/dataset/train/`.
- Config: `workflows/lora/clay_lora.yaml`. Rank 32, learning rate 1e-4 with 200 warmup steps, 4000 steps, a checkpoint and five control images every 250 steps.
- Machine: one rented RTX 4090 (24 GB). `pipeline/runpod.py` creates the Pod with an automatic stop time and checks the worst case against `ledger/gpu_budget.json` first. It needs an SSH key pair at `.secrets/runpod_ed25519`.
- Scripts: `workflows/lora/remote_setup.sh` installs AI Toolkit on the machine. `python -m pipeline.j1_train start` copies `workflows/lora/` there and starts `remote_train.sh`, which reads the Hugging Face token from standard input. `python -m pipeline.j1_train watch` copies samples and checkpoints to `runs/j1/lora/output/` during the run.
- Not scripted: creating the Pod (`runpod.create` is a function, with no command), running `remote_setup.sh`, and copying the dataset to `/workspace/train`.
- The run: 4000 steps in 2 h 05 at 1.88 s per step. Checkpoint 2000 was chosen with `python -m pipeline.j1_lora_test` and linked into ComfyUI as `models/loras/clay_000002000.safetensors`, the name `pipeline/hero.py` loads.

The LoRA weights are not distributed. Train your own, or run without. `pipeline/hero.py` has no switch for that: the `LORA` constant must be edited, and its prompts are the LoRA's caption wording. What was measured without the LoRA, with a long style sentence and the prompt upsampler instead: a green gradient backdrop with a cast shadow, framing that changes per image, a hero that often differs between its three views, and an edit that failed to turn the front view for 9 heroes of 12 (8 of 8 turned with the LoRA).

## What it costs

| Item | Figure |
|---|---|
| BFL credits spent | 1125 credits, 11.25 $, all on FLUX 3.1 Video at the promotional rate |
| Clips generated | 41, all delivered, none moderated |
| Clips used on the site | 24: twelve walks and twelve runs, four heroes in three views |
| Clips not used | 17: 11 experiments (steering tests, style tracks), 4 superseded by a new sheet or still, 1 automatic re-roll on a false alarm, 1 run replaced by a retry |
| One hero, walk only | 82.5 credits, 0.83 $ |
| One hero, walk and run | 165 credits, 1.65 $ |
| GPU rental for the LoRA | 3.81 $ computed from the hourly rate: 4 h 13 on one RTX 4090 at 0.89 $/h plus disk, under a 15 $ ceiling. About 0.90 $ of it is install time lost to mistakes. |
| Images and the agent | Local, no charge: about 7 s per LoRA still, 3 s per question to the model |
| Time for one hero | 2 to 3 min of stills and checks, about 1 min for three clips, about 2.5 min of quality control |

The world's assets in `web/public/world/` weigh 6.4 MB: 29 pieces, the ground, 24 hero sheets.

## Known limits

- Back views are where the video model fails. One walk clip of six and two run clips of four put the object in the wrong hand. Two were repaired by mirroring the clip, which moves small details to the other side; one needed a retry.
- Human profiles show both bead eyes. The edit that turns the front still carries the second eye over. The eye-count check does not catch it.
- No attack animation and no idle clip. The standing pose is the cut-out still. The action is a hop and an effect on the set.
- Nothing is generated live on the site. The sentence field opens a list of four sentences; typing does nothing.
- The world is fitted by hand to four heroes.
- The local 9B model writes plain hero sheets and needs narrow questions and many checks. Its name guard caught every real name in a test of 11 sentences and flagged two plain sentences by mistake. It only knows the names the model knows.
- `qc.py` and `make.py` cover walk clips only. Run clips were judged by measurements and by eye.
- Several quality-control limits have no failing example behind them (spike cleaner, backdrop spill). The automatic re-roll ran once, on a false alarm, and cost 27.5 credits.
- The trigger word of the LoRA is not a switch. The look attached to "a figure on a plain green background". The training set contains a few defective images, and its proportions vary.
- Nothing was checked on a real phone. Every check ran in a headless browser that draws on the processor: real frame rate, motion in real time and sound beyond its start are unmeasured.
- The lantern game lasts about one minute.

## Licences and credits

**Code.** The code written for this project (`pipeline/`, `web/src/`, `web/tests/`, the pages, the training scripts) is under the MIT licence: see `LICENSE`.

**Files adapted from BFL's materials.** The two ComfyUI workflows and the two upsampler system prompts come from the official Klein workflows. They stay under the FLUX Kommunity License: `workflows/NOTICE.md` lists them, says how they were modified and carries the attribution notice; `workflows/FLUX_KOMMUNITY_LICENSE.md` is a copy of the licence.

**Models.** No weights are in this repository.

- FLUX 3 Image Klein runs locally under the FLUX Kommunity License v1.0: free for non-commercial use, and commercial use of the pictures is open to a "Qualifying User" (under 5 M$ of yearly revenue) who filters or reviews what they distribute. BFL claims no ownership of the outputs. Every picture here was looked at before it was published.
- The style LoRA is a derivative of Klein under that licence. It is not distributed.
- FLUX 3.1 Video is called through the BFL API, under the API's terms of service.
- The local language model is the prompt upsampler that ships with Klein.

**Pictures and films.** Everything under `web/public/` was generated with those models for this project, then cut out, sorted and assembled by the pipeline. All of it is AI-generated: no hand-drawn art, no picture taken from another artist, and the LoRA's training set is made of this project's own sorted generations. The clips come from the API with Content Credentials (C2PA) in the file; the processing into sprite sheets does not keep that metadata, which is why the making-of says plainly what was generated and serves one clip untouched (`web/public/making-of/original_clip.mp4`). The four heroes and the town are original: no existing character, name or world. You may look at and share these pictures with credit; they are not covered by the MIT licence.

**Other.** three.js (MIT) draws the town. ComfyUI (GPL-3.0) and AI Toolkit (MIT) are used as installed programs and are not included. The sound is synthesised in the page: no sound file.

This project is independent. It is not affiliated with or endorsed by Black Forest Labs.
