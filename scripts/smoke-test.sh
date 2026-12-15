#!/usr/bin/env bash
# CI smoke test: the image starts Python and imports the bot (no Discord login, no token needed).
set -euo pipefail
docker run --rm --entrypoint python "$IMAGE" -c "import bot.__main__, bot.config, bot.picker; print('import ok')"
