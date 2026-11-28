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
python tests/run_stub_tests.py   # no dependencies needed: stubs discord.py / aiosqlite / fastapi / aiohttp
python -m pytest -q              # with dependencies installed (discord.py, aiosqlite, fastapi, ...)
```

`tests/` were migrated to the V2 API: assertions check `card.image.url`, `card.footer.text`, `card.author_name`, and `card.fields[].name/value`, and fake channels capture `view=` (not `embed=`). `test_flag_game.py`, `test_game_ui.py`, and `test_end_game_message.py` run without a real Discord install (they stub `discord`); the other tests run under `tests/run_stub_tests.py`, which stubs `discord.py`, `aiosqlite`, `fastapi`, and `aiohttp`, so no dependencies need installing.

## Deploy

Same as V1: `Dockerfile`, `Procfile`, and `render.yaml` are unchanged.
