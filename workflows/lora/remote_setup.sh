#!/usr/bin/env bash
# Runs on the rented machine. Installs AI Toolkit's libraries into the image's own
# Python, which already ships PyTorch 2.13.0 (the version AI Toolkit is tested with).
# Safe to run twice.
#
# Two things learnt the slow way on 2026-12-14:
# - an installer pointed at a virtual environment does not see the image's PyTorch and
#   downloads several GB again; installing into the image's Python avoids that;
# - one dependency is pinned as a git commit, which makes the installer download the
#   project's whole history; the archive of that same commit is a few MB.
set -euo pipefail
cd /workspace
[ -d ai-toolkit/.git ] || git clone --depth 1 https://github.com/ostris/ai-toolkit.git
cd ai-toolkit
git log -1 --format='ai-toolkit commit %H %cd'
python3 -m pip install -q uv
python3 - <<'PY' > /tmp/constraints.txt
import torch, torchvision, torchaudio
for m in (torch, torchvision, torchaudio): print(m.__name__ + "==" + m.__version__.split("+")[0])
PY
sed -E 's#^git\+https://github.com/([^/]+/[^/.]+)(\.git)?@([0-9a-f]+)#\1 @ https://github.com/\1/archive/\3.tar.gz#; s#^[^ /]+/([^ /]+) @ #\1 @ #' requirements_base.txt > /tmp/req_all.txt
grep -v '^-r' requirements.txt >> /tmp/req_all.txt
UV_CACHE_DIR=/workspace/.uv-cache python3 -m uv pip install --system --break-system-packages -c /tmp/constraints.txt -r /tmp/req_all.txt
python3 -c "import torch, diffusers; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0))"
echo SETUP_DONE
