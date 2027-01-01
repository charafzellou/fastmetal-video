# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Convert quanhaol/Wan2.2-TI2V-5B-Turbo (model.pt) to an int8 FastMetal checkpoint. Run by setup.sh.

Every source tensor must be mapped and every target filled, otherwise this fails:
a silently skipped weight shows up only as noise in the video. Deletes the 20 GB source when done.
"""
import json
import re
from pathlib import Path

import torch
from safetensors.torch import save_file

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "models/Wan2.2-TI2V-5B-Turbo/model.pt"
BASE = ROOT / "models/FastMetal-5B-QAD"
OUT = ROOT / "models/Turbo-5B-mlx-int8"
TMP = ROOT / ".cache/turbo_diffusers.safetensors"

TOP = {
    "patch_embedding": "patch_embedding",
    "text_embedding.0": "condition_embedder.text_embedder.linear_1",
    "text_embedding.2": "condition_embedder.text_embedder.linear_2",
    "time_embedding.0": "condition_embedder.time_embedder.linear_1",
    "time_embedding.2": "condition_embedder.time_embedder.linear_2",
    "time_projection.1": "condition_embedder.time_proj",
    "head.head": "proj_out",
}
BLOCK = {"norm3": "norm2", "ffn.0": "ffn.net.0.proj", "ffn.2": "ffn.net.2"}
for ours, theirs in (("attn1", "self_attn"), ("attn2", "cross_attn")):
    BLOCK |= {f"{theirs}.{a}": f"{ours}.{b}" for a, b in
              (("q", "to_q"), ("k", "to_k"), ("v", "to_v"), ("o", "to_out.0"), ("norm_q", "norm_q"), ("norm_k", "norm_k"))}


def rename(key):
    key = key.removeprefix("model.").replace("_fsdp_wrapped_module.", "")
    if key == "head.modulation":
        return "scale_shift_table"
    if m := re.fullmatch(r"blocks\.(\d+)\.modulation", key):
        return f"blocks.{m[1]}.scale_shift_table"
    if m := re.fullmatch(r"blocks\.(\d+)\.(.+)\.(weight|bias)", key):
        return f"blocks.{m[1]}.{BLOCK[m[2]]}.{m[3]}"
    stem, leaf = key.rsplit(".", 1)
    return f"{TOP[stem]}.{leaf}"


def convert():
    from fastvideo.mlx_runtime.checkpoint import save_mlx_dit_checkpoint
    from fastvideo.mlx_runtime.fastwan import mlx_dit_from_diffusers_safetensors

    state = torch.load(SRC, map_location="cpu", mmap=True, weights_only=True)
    out = {rename(k): v.half().contiguous() for k, v in state.items()}
    if not len(out) == len(state) == 825:
        raise SystemExit(f"Expected 825 tensors, found {len(state)} that map to {len(out)}")
    if not all(torch.isfinite(v).all() for v in out.values()):
        raise SystemExit("The source has values that are not finite; download it again")
    reference = json.loads((BASE / "mlx_dit.json").read_text())
    config = TMP.with_suffix(".json")
    try:
        save_file(out, str(TMP))
        config.write_text(json.dumps(reference["config"]))
        staged = OUT.with_name(f".{OUT.name}.new")
        save_mlx_dit_checkpoint(mlx_dit_from_diffusers_safetensors(TMP, config, quantization="int8"), staged)
    finally:
        TMP.unlink(missing_ok=True)
        config.unlink(missing_ok=True)
    made = json.loads((staged / "mlx_dit.json").read_text())
    if made != reference:
        raise SystemExit("The converted model does not have the same layout as FastMetal-5B-QAD")
    staged.rename(OUT)
    print(f"Converted {len(out)} tensors")


def main():
    if not (OUT / "mlx_dit.safetensors").is_file():
        convert()
    for shared in ("text_encoder", "tokenizer", "vae"):
        link = OUT / shared
        if not link.exists():
            link.unlink(missing_ok=True)  # a dangling link, for example after moving the folder
            link.symlink_to(Path("..") / BASE.name / shared)
    SRC.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
