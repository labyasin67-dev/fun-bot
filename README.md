# Fun Bot — Components V2

This is the **Components V2** migration of the Fun Bot. Every user-facing message that used to be a `discord.Embed` is now a **V2 card** (`V2Card` in `utils.py`) rendered as a `LayoutView` with `Container` + `TextDisplay` (+ `Thumbnail` / `MediaGallery` when an image is present).

## What changed

- **No more embeds in sends.** All `channel.send(embed=...)`, `ctx.send(embed=...)`, `interaction.response.send_message(embed=...)`, `followup.send(embed=...)`, `edit(embed=...)`, and `edit_original_response(embed=...)` call sites now send `view=card.to_layout()`. Plain-text sends (`ctx.send("hello")`) now send `view=text_layout("hello")`.
- **`V2Card` (`utils.py`)** is the drop-in replacement for `discord.Embed`. It keeps the old mutation API (`set_footer`, `set_thumbnail`, `set_image`, `set_author`, `add_field`, `set_field_at`, `remove_field`, `copy`) so call sites keep working. Render with `.to_layout()`. `embed(...)` in `utils.py` is an alias that returns a `V2Card`.
- **Views are `LayoutView`.** All `discord.ui.View` subclasses are now `discord.ui.LayoutView`. Buttons / selects live in `ActionRow`s. `disable_all_buttons(view)` in `cogs/components_v2.py` disables every button via `walk_children()`.
- **Never read a card back from a message.** `message.embeds[0]` is gone. `end_game_message(message, result_card, view)` in `cogs/sessions.py` disables the view, edits the message with the (disabled) view only, and posts the result as a separate V2 card. The same pattern is used in `cogs/games.py` timeouts (`RPSView`, `WYRView`, `TODView`) and `cogs/altdetect.py` (review cards are rebuilt from the review result, not copied from a message).
- **Helpers in `cogs/components_v2.py`:** `layout_view()`, `action_row()`, `container_with_text()`, `merge_cards()`, `merge_card_and_view()`, `merge_content_and_card()`, `merge_content_into_layout()`, `iter_buttons()`, `disable_all_buttons()`.
- **`cogs/sessions.py: clean_send_kwargs()`** converts any leftover `embed=` / `embeds=` / `content=` kwargs to a V2 `view=` so `send_dest()` is V2-safe even for callers that still pass an embed.
- **Discord hard limits are unchanged:** title 256, description 4096, field name 256, field value 1024, total 6000 (`cogs/game_ui.py`). V2 `Container` text is built from title + author + description + fields + footer, so the same clamping applies.

## What did NOT change

- All commands, game rules, XP / leveling, moderation, premium, billing, dashboard, and database logic are unchanged. Only presentation (embed -> V2 card) changed.
- `database.py`, `premium.py` (root), `stripe_billing.py`, `site_pages.py`, `dashboard/`, `assets/`, and `data/` are copied unchanged from V1 (they contain no embeds).

## Run

```bash
python -m pip install -r requirements.txt
python main.py
```

Requires `discord.py>=2.6.0` (Components V2: `LayoutView`, `Container`, `TextDisplay`, `ActionRow`, `MediaGallery`, `Thumbnail`, `Section`).

## Tests

```bash
python -m pytest -q
```

`tests/` were migrated to the V2 API: assertions check `card.image.url`, `card.footer.text`, `card.author_name`, and `card.fields[].name/value`, and fake channels capture `view=` (not `embed=`). `test_flag_game.py`, `test_game_ui.py`, and `test_end_game_message.py` run without a real Discord install (they stub `discord`); the other tests need `discord.py`, `aiosqlite`, and `fastapi` installed.

## Deploy

Same as V1: `Dockerfile`, `Procfile`, and `render.yaml` are unchanged.


## Pricing & Stripe (owner)

**Prices — single source of truth is `PLANS` in `premium.py`. Do not hard-code prices elsewhere.**

| Plan | Price | Billing |
| --- | --- | --- |
| Monthly | $10 AUD | Renews every month (7-day free trial available) |
| Yearly | $70 AUD | Renews every year — saves $50/yr vs Monthly (7-day free trial available) |
| Lifetime | $200 AUD | One-time, never renews |

### Connecting the owner's Stripe account (no credentials in the site)

1. Deploy / start the bot, log in to the dashboard as the bot owner, open **Owner Admin (`/admin`) → Stripe · Owner Settings**.
2. In **your own** Stripe Dashboard (`dashboard.stripe.com`) → Developers → API keys → copy your **Secret key** (`sk_live_…`) and paste it into Owner Settings. Do **not** put it in `render.yaml`, a `.env` file in the repo, Discord, or GitHub.
3. In Stripe Dashboard → Developers → Webhooks → Add endpoint → URL `https://<your-dashboard-domain>/stripe/webhook` → events: `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.payment_failed`, `charge.refunded` → copy the **Signing secret** (`whsec_…`) and paste it into Owner Settings.
4. Save → **Test connection** (verifies the key and stores your Stripe account id/email) → **Refresh Stripe prices** → try a checkout on `/pricing`.

**Where the keys live:** only in the bot's database (`owner_settings` table in `bot.db`, on the host's persistent disk — `DATA_DIR`, e.g. `/var/data` on Render). That disk is *not* part of the repo, so keys survive code updates, redeploys, and git pulls. They are never written to the repo, never logged, and never rendered back in full — the admin page only shows `sk_live_…1234`.

**Changing keys:** paste the new key in Owner Settings and save. No code change, no redeploy. The old key is replaced in the DB. **Disconnect:** Owner Admin → Disconnect Stripe deletes all Stripe keys from the DB; new checkouts stop, existing subscriptions keep their Premium until they end.

**Legacy env fallback (deprecated):** if no keys are in the DB yet, `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` env vars are still honoured so an old deploy does not break. Move them into Owner Settings, then delete them from the host's env vars. New deploys should not set them — `render.yaml` no longer declares them.

### Lifetime

Lifetime is a one-time Stripe Checkout (`mode: payment`, not a subscription). On `checkout.session.completed` the server gets `plan=lifetime, status=active, current_period_end=None` (None = never expires). A later `charge.refunded` for that payment revokes it. Monthly / Yearly stay as subscriptions and are managed via the Stripe customer portal from each server's Billing page.

## Twitch alerts (Creator Integration)

Members link their own Twitch channel (username or twitch.tv link) with `/twitch link` or on the dashboard under **Creator Integration → Twitch alerts**. Admins choose the alert channel (default: the server's "creator integration" channel) and the mention (`@everyone`, `@here`, a role or none), and can remove any member's link. Each member can switch the "stream ended" update on their alert on or off (default on).

Set `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET` (a Twitch developer application; the bot uses the client-credentials flow and polls Helix every 60 seconds). Without them the cog loads but sends no alerts. For `@everyone` / `@here` to ping, the bot needs **Mention Everyone** in the alert channel.
