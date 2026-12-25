# Mirai Cool (experimental)
A standalone, opt-in pacing build of upstream Uzu 0.7.16, for Apple Silicon/macOS 27.
It does not modify your existing Mirai installation, model weights, or Pi settings.
Download the `mirai-cool-darwin-arm64` GitHub Actions artifact and extract the ZIP.
Verify and unpack the tarball:

```sh
shasum -a 256 -c mirai-cool-darwin-arm64.tar.gz.sha256
tar -xzf mirai-cool-darwin-arm64.tar.gz
./mirai-cool server --help
```

Stop an existing Mirai server on port 8001 before starting this one (or choose another port).
For the same Pi model and endpoint:

```sh
./mirai-cool server --model trymirai/Qwen4-35B-A3B-S --port 8001 \
  --max-decode-tps 60 --max-gpu-duty-cycle 35
```

- `--max-decode-tps` limits average decode output based on accepted tokens per speculative batch.
- `--max-gpu-duty-cycle` is a conservative active-phase time budget, not a hardware utilization or wattage limit. It adds actual idle periods after completed prefill chunks and decode passes. CPU and SSD wait time are also charged to this budget. Actual GPU activity and temperature depend on workload, other apps and context length.
- Both are optional. Omitting them preserves upstream behavior; 100% duty disables duty pacing.
- Speculation, KV/SSD embeddings, model cache and prefix-cache logic remain enabled. Pacing deliberately stops submitting decode work ahead of completed batches. It can reduce prefill performance significantly at low duty settings.
- The CLI is ad-hoc signed and not Apple-notarized. Verify the commit and checksum; macOS may require approval through System Settings → Privacy & Security to run the downloaded binary.

Measure on the actual Mac with the same prompts, cache state and Tern browser closed:
```sh
sudo powermetrics --samplers gpu_power -i 1000
```
Compare throughput, GPU power and temperature for unrestricted and paced runs; test fresh long prompts separately from decode. 60 tok/s is a ceiling, not a guaranteed minimum. CI checks the executable and pacing math, but cannot establish M5 Pro power or temperature.
