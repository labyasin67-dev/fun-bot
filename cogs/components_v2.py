"""Components V2 shared helpers for views, modals, and message edits.

Every cog should import from here instead of re-implementing V2 plumbing:

* :func:`disable_all_buttons` — walk a ``LayoutView`` and disable buttons.
  ``view.children`` on a ``LayoutView`` is ``[Container, ActionRow, ...]``,
  so iterating it directly never finds the buttons. Use ``walk_children``.
* :func:`action_row` — build an ``ActionRow`` from buttons / selects.
* :func:`label` — build a ``discord.ui.Label`` wrapping a ``TextInput``
  (or ``Select``) for V2 modals. ``TextInput(label=...)`` is deprecated
  in discord.py 2.6; the label now lives on the ``Label``.
* :func:`modal_value` — read a V2 modal field: ``Label.component.value``
  on 2.6+, ``TextInput.value`` on older stubs.
* :func:`edit_v2` / :func:`send_v2` — helpers for the two shapes that
  recur everywhere: editing a V2 message to a new card + view, and
  sending a card + optional button row as one LayoutView.
"""

from __future__ import annotations

from typing import Any

import discord


def _is_disablable(child: Any) -> bool:
    """A control that can be disabled: a real Button, or a duck-typed
    stand-in exposing a ``disabled`` flag (tests). Layout-only components
    (TextDisplay, Container, ...) have no ``disabled`` attribute, so they
    are skipped. Selects also qualify: at game end they must stop too."""
    return isinstance(child, discord.ui.Button) or hasattr(child, "disabled")


def iter_buttons(view: Any):
    """Yield every disablable control in a LayoutView (nested ActionRows included)."""
    walk = getattr(view, "walk_children", None)
    if callable(walk):
        for child in walk():
            if _is_disablable(child):
                yield child
        return
    # Fallback for stubs / old Views: children may be buttons directly.
    for child in getattr(view, "children", []) or []:
        if _is_disablable(child):
            yield child
        for sub in getattr(child, "children", []) or []:
            if _is_disablable(sub):
                yield sub


def disable_all_buttons(view: Any) -> None:
    """Disable every control in a LayoutView (for timeouts / final states)."""
    for button in iter_buttons(view):
        try:
            button.disabled = True
        except Exception:
            pass


def action_row(*items: Any) -> Any:
    """Build ``discord.ui.ActionRow`` holding buttons or a single select."""
    ui = discord.ui
    if hasattr(ui, "ActionRow"):
        return ui.ActionRow(*items)
    # Stub fallback: a tiny container with .children
    row = type("ActionRow", (), {})()
    row.children = list(items)
    return row


def layout_view(*items: Any, timeout: float | None = None) -> Any:
    """Build a ``LayoutView`` holding the given top-level items."""
    ui = discord.ui
    if hasattr(ui, "LayoutView"):
        view = ui.LayoutView(timeout=timeout)
        for item in items:
            view.add_item(item)
        return view
    view = type("LayoutView", (), {})()
    view.children = list(items)
    return view


def container_with_text(text: str, *, color: int | None = None) -> Any:
    """A single ``Container`` holding one ``TextDisplay``."""
    ui = discord.ui
    if hasattr(ui, "Container") and hasattr(ui, "TextDisplay"):
        try:
            if color is not None:
                return ui.Container(ui.TextDisplay(text), accent_colour=color)
            return ui.Container(ui.TextDisplay(text))
        except TypeError:
            if color is not None:
                return ui.Container(ui.TextDisplay(text), accent_color=color)
            return ui.Container(ui.TextDisplay(text))
    return type("Container", (), {"children": [text]})()


def label(text: str, component: Any, *, description: str | None = None) -> Any:
    """Wrap a modal component in a V2 ``Label``.

    On discord.py 2.6+ this is ``Label(text=..., component=...)``.
    On stubs without ``Label``, return the component itself (the old
    ``TextInput(label=...)`` path keeps working there).
    """
    Label = getattr(discord.ui, "Label", None)
    if Label is None:
        return component
    try:
        if description is not None:
            return Label(text=text, description=description, component=component)
        return Label(text=text, component=component)
    except TypeError:
        return Label(text=text, component=component)


def modal_value(field: Any) -> str:
    """Read a V2 modal field: ``Label.component.value`` or ``TextInput.value``."""
    component = getattr(field, "component", None)
    if component is not None:
        return str(getattr(component, "value", "") or "")
    return str(getattr(field, "value", "") or "")


def set_modal_default(field: Any, value: str) -> None:
    """Set the default / pre-fill for a V2 modal field."""
    component = getattr(field, "component", None)
    target = component if component is not None else field
    try:
        target.default = value
    except Exception:
        try:
            target.value = value
        except Exception:
            pass


def merge_card_and_view(card: Any, view: Any | None) -> Any:
    """Merge a ``V2Card`` and a button ``LayoutView`` into one ``LayoutView``.

    Old code did ``send(embed=card, view=view)`` — forbidden in V2.
    The card's ``Container`` goes first, then the view's ``ActionRow``s.
    If ``view`` is ``None``, just return ``card.to_layout()``.
    """
    if view is None:
        return card.to_layout() if hasattr(card, "to_layout") else card
    # If view already is a LayoutView with its own Container, prefer it.
    # Otherwise, take its ActionRows and append them after the card.
    card_layout = card.to_layout() if hasattr(card, "to_layout") else card
    # Collect ActionRows from the button view.
    rows: list[Any] = []
    for child in getattr(view, "children", []) or []:
        if child.__class__.__name__ == "ActionRow":
            rows.append(child)
        elif isinstance(child, discord.ui.Button) or "Select" in child.__class__.__name__:
            # Bare button/select (old View) — wrap it.
            rows.append(action_row(child))
    # If the view has no ActionRows but has walk_children buttons, group them.
    if not rows:
        buttons = list(iter_buttons(view))
        if buttons:
            # Group 5 per row (Discord limit).
            for i in range(0, len(buttons), 5):
                rows.append(action_row(*buttons[i : i + 5]))
    for row in rows:
        try:
            card_layout.add_item(row)
        except Exception:
            pass
    return card_layout


async def edit_v2(message: Any, card: Any | None = None, view: Any | None = None, **kwargs: Any) -> None:
    """Edit a message to a new V2 layout.

    ``edit_v2(msg, card)`` -> ``msg.edit(view=card.to_layout())``.
    ``edit_v2(msg, card, view)`` -> merged Container + ActionRows.
    """
    # content= (e.g. a ping) used to be silently dropped: message.edit
    # got no content kwarg because every branch passed only view=.
    content = kwargs.pop("content", None)
    if card is not None and view is not None:
        new_view = merge_card_and_view(card, view)
        if content:
            new_view = merge_content_into_layout(content, new_view)
        await message.edit(view=new_view, **kwargs)
    elif card is not None:
        layout = card.to_layout() if hasattr(card, "to_layout") else card
        if content:
            layout = merge_content_into_layout(content, layout)
        await message.edit(view=layout, **kwargs)
    elif view is not None:
        if content:
            view = merge_content_into_layout(content, view)
        await message.edit(view=view, **kwargs)
    else:
        if content is not None:
            kwargs["content"] = content
        await message.edit(**kwargs)


def text_display(text: str) -> Any:
    """Build a ``TextDisplay`` (or a stub with ``.content``)."""
    TextDisplay = getattr(discord.ui, "TextDisplay", None)
    if TextDisplay is None:
        obj = type("TextDisplay", (), {})()
        obj.content = text
        return obj
    return TextDisplay(text)


def separator(*, visible: bool = True, spacing: Any = None) -> Any:
    """Build a ``Separator`` (or a stub)."""
    Sep = getattr(discord.ui, "Separator", None)
    if Sep is None:
        return None
    try:
        if spacing is not None:
            return Sep(visible=visible, spacing=spacing)
        return Sep(visible=visible)
    except TypeError:
        return Sep()


def merge_cards(cards):
    """Merge a list of V2Cards into one V2Card (for old embeds=[...] sends)."""
    if not cards:
        from utils import V2Card as _VC
        return _VC()
    base = cards[0].copy() if hasattr(cards[0], "copy") else cards[0]
    for extra_card in cards[1:]:
        if getattr(extra_card, "title", None):
            base.add_field(name=extra_card.title, value=extra_card.description or "", inline=False)
        elif getattr(extra_card, "description", None):
            base.add_field(name="\u200b", value=extra_card.description, inline=False)
        for f in getattr(extra_card, "fields", []) or []:
            base.add_field(name=f.name, value=f.value, inline=getattr(f, "inline", False))
    return base


def merge_content_and_card(content, card):
    """Fold plain content (e.g. a ping) into a card, return its LayoutView."""
    if card is None:
        from utils import text_layout as _tl
        return _tl(str(content or ""))
    c = card.copy() if hasattr(card, "copy") else card
    prefix = str(content) if content is not None else ""
    if prefix:
        c.description = f"{prefix}\n{c.description}" if c.description else prefix
    return c.to_layout() if hasattr(c, "to_layout") else c


def merge_content_into_layout(content, layout_view):
    """Prepend content as a TextDisplay Container to an existing LayoutView."""
    if not content:
        return layout_view
    try:
        from utils import text_layout as _tl
        # Build a new LayoutView: content container + existing items
        import discord as _d
        LayoutView = getattr(_d.ui, "LayoutView", None)
        if LayoutView is None:
            return layout_view
        new_view = LayoutView(timeout=getattr(layout_view, "timeout", None))
        # Add content container first
        content_view = _tl(str(content))
        for item in getattr(content_view, "children", []) or []:
            try:
                new_view.add_item(item)
            except Exception:
                pass
        for item in getattr(layout_view, "children", []) or []:
            try:
                new_view.add_item(item)
            except Exception:
                pass
        # Preserve timeout / custom attrs
        for k, v in getattr(layout_view, "__dict__", {}).items():
            if k not in new_view.__dict__:
                try:
                    setattr(new_view, k, v)
                except Exception:
                    pass
        return new_view
    except Exception:
        return layout_view
