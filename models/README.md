# Serving model assets

Only the five files pinned in [the service manifest](../shaper/data/service.lock.json)
are loaded. Their combined size is 2,784,411,326 bytes. Existing directory names
are retained so deployments and copied assets keep their paths.

- **Qwen3-0.6B Q8_0:** interpreter only, pinned `Qwen/Qwen3-0.6B-GGUF` revision
  `23749fefcc72300e3a2ad315e1317431b06b590a`; Apache-2.0 as recorded in the source
  lock. [Licence text](../licenses/Apache-2.0.txt).
- **DreamShaper-8-LCM:** the unchanged source checkpoint used by native inference.
  [Upstream model card](dreamshaper-source/README.md), declaring CreativeML OpenRAIL-M.
- **Tiny image decoder:** FP16 conversion of the complete decoder from
  `IDKiro/sdxs-512-dreamshaper` at `76f720262bb051da75666b22c902a78c8e16c763`.
  [Source model card](dreamshaper-fp8-v2/DECODER-SOURCE-MODEL-CARD.md), declaring OpenRAIL++.
  The directory's old FP8 name does not change the decoder's FP16 storage.
- **CLIP tokenizer export:** counts complete prompts without truncation. Retained
  [source model card](sd-turbo-native-tokenizer/SOURCE-MODEL-CARD.md) and
  [source licence](sd-turbo-native-tokenizer/SOURCE-LICENSE.md) accompany the export.
  Its four source files and checksum record are under `assets/sources/clip-tokenizer`.
- **U²-Net small:** the pinned `u2netp.onnx` foreground export from
  [rembg's release](https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx).
  Its exact checksum and release URL are in the manifest; the
  [foreground model card](foreground/README.md) records the export source and
  upstream project licence.

`python scripts/download_models.py --verify-only` checks all files. Without that
flag it downloads missing checkpoints and reproduces the tokenizer and decoder
using the optional preparation dependencies. Inference never performs downloads.
