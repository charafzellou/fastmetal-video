// Written by tools/site_bench.py
window.BENCH = {
  "date": "2027-01-01",
  "machine": {
    "chip": "Apple M5 Pro",
    "memory_gb": 64
  },
  "prompt": "The fox turns its head to the side, then looks back at the camera, its ears twitching. Static camera, realistic video.",
  "seed": 1234,
  "runs": 3,
  "results": [
    {
      "key": "fast",
      "label": "fast",
      "runs": [
        10.3,
        10.2,
        10.6
      ],
      "median": 10.3,
      "width": 544,
      "height": 960,
      "denoise_s": 8.472,
      "decode_s": 0.518,
      "rife_s": 1.263,
      "peak_gib": 6.012,
      "movement_mean": 2.03,
      "movement_top": 2.66,
      "psnr0": 35.2,
      "prompt_encode_s": 0.003,
      "image_encode_s": 0.011,
      "wall_total_s": 10.426,
      "generated_frames": 61,
      "target_frames": 121
    },
    {
      "key": "balanced",
      "label": "balanced",
      "runs": [
        15.6,
        16.3,
        15.4
      ],
      "median": 15.6,
      "width": 544,
      "height": 960,
      "denoise_s": 13.321,
      "decode_s": 0.474,
      "rife_s": 1.248,
      "peak_gib": 6.012,
      "movement_mean": 2.12,
      "movement_top": 3.04,
      "psnr0": 35.2,
      "prompt_encode_s": 0.003,
      "image_encode_s": 0.012,
      "wall_total_s": 15.202,
      "generated_frames": 61,
      "target_frames": 121
    },
    {
      "key": "full",
      "label": "full",
      "runs": [
        22.3,
        22.5,
        21.7
      ],
      "median": 22.3,
      "width": 704,
      "height": 1280,
      "denoise_s": 18.228,
      "decode_s": 0.78,
      "rife_s": 2.282,
      "peak_gib": 6.401,
      "movement_mean": 0.69,
      "movement_top": 2.22,
      "psnr0": 37.5,
      "prompt_encode_s": 0.003,
      "image_encode_s": 0.009,
      "wall_total_s": 21.458,
      "generated_frames": 61,
      "target_frames": 121
    },
    {
      "key": "best",
      "label": "best",
      "runs": [
        109.8,
        114.4,
        120.7
      ],
      "median": 114.4,
      "width": 704,
      "height": 1280,
      "denoise_s": 118.832,
      "decode_s": 1.303,
      "rife_s": 0.171,
      "peak_gib": 6.968,
      "movement_mean": 1.86,
      "movement_top": 5.5,
      "psnr0": 38.1,
      "prompt_encode_s": 0.003,
      "image_encode_s": 0.01,
      "wall_total_s": 120.511,
      "generated_frames": 121,
      "target_frames": 121
    },
    {
      "key": "rife4",
      "label": "fast rife4",
      "runs": [
        7.3,
        6.4,
        7.0
      ],
      "median": 7.0,
      "width": 544,
      "height": 960,
      "denoise_s": 4.422,
      "decode_s": 0.297,
      "rife_s": 1.928,
      "peak_gib": 5.727,
      "movement_mean": 0.31,
      "movement_top": 0.52,
      "psnr0": 35.2,
      "prompt_encode_s": 0.003,
      "image_encode_s": 0.011,
      "wall_total_s": 6.809,
      "generated_frames": 33,
      "target_frames": 121
    },
    {
      "key": "48fps",
      "label": "fast 48fps",
      "runs": [
        14.2,
        12.6,
        15.7
      ],
      "median": 14.2,
      "width": 544,
      "height": 960,
      "denoise_s": 7.901,
      "decode_s": 0.49,
      "rife_s": 6.121,
      "peak_gib": 6.012,
      "movement_mean": 2.02,
      "movement_top": 2.66,
      "psnr0": 35.3,
      "prompt_encode_s": 0.003,
      "image_encode_s": 0.012,
      "wall_total_s": 14.683,
      "generated_frames": 61,
      "target_frames": 121
    },
    {
      "key": "30s",
      "label": "fast 30s",
      "runs": [
        91.2,
        74.7,
        74.9
      ],
      "median": 74.9,
      "width": 544,
      "height": 960,
      "denoise_s": 55.792,
      "decode_s": 2.594,
      "rife_s": null,
      "peak_gib": 11.501,
      "movement_mean": 1.82,
      "movement_top": 3.9,
      "psnr0": 35.2,
      "prompt_encode_s": 0.003,
      "image_encode_s": 0.057,
      "wall_total_s": 74.723,
      "generated_frames": 361,
      "target_frames": 721
    }
  ]
};
