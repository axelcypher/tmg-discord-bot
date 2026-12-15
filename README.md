# tmg-discord-bot

Discord bot of the Mighty Gaming server. Standalone: it does not talk to the game servers.

## Features

- **Role picker:** `/rollenwahl` (needs *Manage Roles*) posts a panel with one button per role in the current
  channel. A click gives the role, a second click takes it away; the answer is only visible to the clicker.
  Buttons carry the role id, so every panel keeps working after a restart and the bot keeps no state.
  First use: the Minecraft role, which unlocks the Minecraft channel.

## Configuration

| Variable | Meaning |
|---|---|
| `DISCORD_TOKEN` | bot token (secret, from Vault `apps/server/tmg-discord-bot/app`, key `DISCORD_TOKEN`) |
| `PICKER_ROLES` | comma separated role names (exact) or role ids offered in the picker, at most 25, in button order, e.g. `Minecraft` |

`/rollenwahl` is a global command, so no server id is needed; the bot is meant for one server.

## Discord setup (once)

1. Developer Portal: new application, tab *Bot*: reset token, put it into Vault. No privileged intents needed.
2. Invite: `https://discord.com/oauth2/authorize?client_id=<APPLICATION_ID>&scope=bot+applications.commands&permissions=268454912`
   (View Channels, Send Messages, Embed Links, Manage Roles).
3. Server settings, *Roles*: drag the bot's role above every role of the picker, otherwise Discord refuses.
4. The Minecraft channel: `@everyone` without *View Channel*, the Minecraft role with it.
5. In the channel for the panel: `/rollenwahl`.

Adding a role later: add it to `PICKER_ROLES` (deploy repo), then post the panel again and delete the old one.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/python -m pytest -q
```

## Release and deploy

CI from `axelcypher/ci-workflows` (`container.yml`): feature PRs go to `dev` (image `:dev`), `main` only gets PRs
from `dev`. A merge to `main` with a raised `VERSION` is the release (image `X.Y.Z`, tag `vX.Y.Z`, GitHub release)
and opens the deploy PR in `axelcypher/gitops-gameserver` (`apps/docker/tmg-discord-bot/prod.env`). There it runs
as a Docker stack via Komodo on vm-docker-02.
