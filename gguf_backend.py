"""VisionPsy2 GGUF backend via llama.cpp llama-mtmd-cli (official QVAC path).

Model: qvac/VisionPsy2-850M-GGUF
  VisionPsy2-850M-q4_k_m-imat.gguf (464 MB) + mmproj-VisionPsy2-850M-q8.gguf (114 MB)
Command shape follows the official HF/GitHub llama.cpp example:
  llama-mtmd-cli -m <lm> --mmproj <mmproj> --image <img> -p <prompt>
    -n 512 -c 8192 --temp 0 --jinja -ngl 0
    --image-min-tokens 64 --image-max-tokens 4096
--jinja is required so the embedded Qwen3.5 template is used (non-thinking).
Paths via env: SNAPLEDGER_LLAMA_CLI, SNAPLEDGER_MODEL, SNAPLEDGER_MMPROJ,
or defaults under ../models and ../llama relative to this repo.
"""
import json
import os
import subprocess
from pathlib import Path

from extract import PROMPT, normalize

HERE = Path(__file__).parent


def _find(env, *candidates):
    if os.environ.get(env):
        return os.environ[env]
    for c in candidates:
        hits = sorted(HERE.glob(c))
        if hits:
            return str(hits[0])
    return None


def gguf_paths():
    cli = _find("SNAPLEDGER_LLAMA_CLI", "../llama/*/llama-mtmd-cli", "llama/*/llama-mtmd-cli")
    model = _find("SNAPLEDGER_MODEL", "../models/VisionPsy2-850M-q4_k_m-imat.gguf",
                  "models/VisionPsy2-850M-q4_k_m-imat.gguf")
    mmproj = _find("SNAPLEDGER_MMPROJ", "../models/mmproj-VisionPsy2-850M-q8.gguf",
                   "models/mmproj-VisionPsy2-850M-q8.gguf")
    return cli, model, mmproj


def extract_gguf(image_path: str, timeout: int = 900) -> dict:
    cli, model, mmproj = gguf_paths()
    missing = [n for n, p in (("llama-mtmd-cli", cli), ("model gguf", model),
                              ("mmproj gguf", mmproj)) if not p or not Path(p).exists()]
    if missing:
        raise FileNotFoundError(
            f"GGUF backend missing: {', '.join(missing)}. See README 'Real model (GGUF)'.")
    cmd = [cli, "-m", model, "--mmproj", mmproj, "--image", str(image_path),
           "-p", PROMPT, "-n", "512", "-c", "8192", "--temp", "0", "--jinja",
           "-ngl", "0", "--image-min-tokens", "64", "--image-max-tokens", "4096"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    raw = proc.stdout.strip()
    if proc.returncode != 0 or "{" not in raw:
        raise RuntimeError(f"llama-mtmd-cli rc={proc.returncode}\nstdout:{raw[:2000]}\n"
                           f"stderr:{proc.stderr[-2000:]}")
    data = normalize(json.loads(raw[raw.index("{"):raw.rindex("}") + 1]))
    data["backend"] = "VisionPsy2-850M GGUF q4_k_m-imat via llama.cpp (llama-mtmd-cli)"
    data["raw_model_answer"] = raw
    data["model_files"] = {"lm": Path(model).name, "mmproj": Path(mmproj).name}
    return data
