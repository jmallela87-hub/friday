# Local speech-to-text: whisper.cpp

Status: the adapter (`friday_engine/adapters/speech_whisper.py`) is built and tested. Transcription of real speech
is NOT verified in this build, because no ggml model file could be downloaded here.

## Build (verified on Linux; macOS steps are the same CMake commands)

```sh
git clone https://github.com/ggml-org/whisper.cpp
cd whisper.cpp
cmake -B build -DWHISPER_BUILD_EXAMPLES=ON
cmake --build build -j --config Release --target whisper-cli
./build/bin/whisper-cli --help        # verified: exits 0 on Linux
```

On an Apple Silicon Mac, CMake enables Metal by default. That is not verified here.

## Model (not downloaded in this build)

```sh
sh models/download-ggml-model.sh base.en    # downloads ggml-base.en.bin from Hugging Face
```

The script is in the cloned repository. It fetches from Hugging Face, which was not reachable from this build.
Use `base.en` first: it is small, English only, and suits a 16 GB Mac. Larger models are slower.

## Configure FRIDAY

Set `FRIDAY_WHISPER_CLI` to the built binary and `FRIDAY_WHISPER_MODEL` to the `.bin` file, or pass both to
`WhisperCppTranscriber(cli_path, model_path)`.

## Contract

- Input: 16 kHz, mono, 16-bit PCM. Other rates raise `ValueError`. Nothing is resampled silently.
- Output: `Transcript(text, confidence)`. `confidence` is the mean token probability over text tokens, excluding
  special tokens. This is an inference from whisper.cpp's per-token `p`, not a calibrated score.
- Low confidence or empty text sets `needs_repeat`, so FRIDAY asks you to repeat instead of acting.
- Cancellation: `cancel()` terminates the running `whisper-cli` process.

## Runtime tests

`FRIDAY_WHISPER_CLI=... pytest tests/test_real_adapters.py` runs `--help` (verified). Transcription needs
`FRIDAY_WHISPER_MODEL` as well; without it that test is skipped and reported as skipped.
