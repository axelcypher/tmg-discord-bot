# tmg-discord-bot

Discord bot of the Mighty Gaming server. Standalone: it does not talk to the game servers.

## Features

- **Reaction roles:** the bot keeps one message in a fixed channel (`ROLE_CHANNEL`) with one emoji per role
  and adds the reactions itself. Reacting gives the role, removing the reaction takes it away. No command needed:
  at start the bot finds its own message (embed title "Rollen wählen"), posts it if missing and updates it when
  the configuration changed. Reactions added while the bot was offline are caught up at start.
  At start the bot logs all roles of the server with their ids.

## Configuration

| Variable | Meaning |
|---|---|
| `DISCORD_TOKEN` | bot token (secret, from Vault `apps/server/tmg-discord-bot/app`, key `DISCORD_TOKEN`) |
| `ROLE_CHANNEL` | name or id of the channel with the role message, e.g. `rollen` |
| `PICKER_ROLES` | `emoji=role[+role…]` pairs, comma separated, role as name (case-insensitive) or id, at most 20, e.g. `✅=Spieler+verified`; the first role is shown, further ones are given and taken along as markers |
| `ROLE_HINT` | optional line under the role list, e.g. what to do next |

## Discord setup (once)

1. Developer Portal: new application, tab *Bot*: reset token, put it into Vault. No privileged intents needed.
2. Invite: `https://discord.com/oauth2/authorize?client_id=<APPLICATION_ID>&scope=bot&permissions=268520512`
   (View Channels, Send Messages, Embed Links, Add Reactions, Read Message History, Manage Roles).
3. Server settings, *Roles*: drag the bot's role above every role it hands out, otherwise Discord refuses.
4. The role channel: everyone may read and react, only the bot may write. The Minecraft channel: `@everyone`
   without *View Channel*, the Minecraft role with it.

Adding a role: add a pair to `PICKER_ROLES` (deploy repo) and redeploy; the bot edits its message and adds the emoji.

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
