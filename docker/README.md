# Docker Helpers

Use the root-level `README.md` as the main entry point.

The recommended reproduction path is:

```bash
docker pull --platform linux/arm64 ghcr.io/yuanjianggit/skillprobe:v1.0.1-arm64
```

The published image contains the target workspaces required by the packaged native-skill experiments.

You can also build a source-code image from this package:

```bash
docker build -t skillcheck:source .
```

The source-built image includes the target workspaces under `experiments/targets/`.
