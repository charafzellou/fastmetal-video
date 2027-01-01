# Third-party code and models

The code in this repository is licensed under the [GNU AGPL 3.0 or later](LICENSE), except for the FastVideo patch
described below. It contains no model weights. `setup.sh` downloads
the following from their original sources.

| What | Used for | License |
|---|---|---|
| [Wan2.2-TI2V-5B-Turbo](https://github.com/quanhaol/Wan2.2-TI2V-5B-Turbo) | Video model | **CC BY-NC-SA 4.0, non-commercial** |
| [FastMetal-5B-QAD](https://huggingface.co/FastVideo/FastMetal-5B-QAD) | Text encoder, tokenizer, VAE | Apache 2.0 |
| [lightx2v/Autoencoders](https://huggingface.co/lightx2v/Autoencoders) (`taew2_2`) | Fast decoder | Apache 2.0 |
| [RIFE 4.25 for MLX](https://huggingface.co/mlx-community/RIFE-4.25) | Frame interpolation | MIT |
| [FastVideo](https://github.com/hao-ai-lab/FastVideo) | MLX runtime | Apache 2.0 |

The license of the Turbo weights is stated in its GitHub repository; its Hugging Face page does not show one. Setup
converts those weights to 8-bit MLX on your Mac. The converted copy is under the same license: if you share it, credit
the authors, keep the license, and do not use it commercially.

`patches/fastvideo.patch` contains modified and new files for FastVideo, under FastVideo's
[Apache 2.0](LICENSES/Apache-2.0.txt) license.

`examples/fox.jpg` and `examples/demo.webp` were generated with Wan2.2-TI2V-5B-Turbo. No photograph is included.

Python packages are listed in `requirements.txt` and keep their own licenses.
