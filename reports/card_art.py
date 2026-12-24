"""Inline vector ornaments for the four offline card styles."""
from __future__ import annotations

import math


def print_plate() -> str:
    """Offset rings, a vermilion sun and a diagonal cut, cropped by the cover."""
    rings = "".join(
        f'<circle cx="305" cy="302" r="{r}" fill="none" stroke="#16191A" stroke-width="{2 if r < 160 else 4}"/>'
        for r in range(54, 289, 9)
    )
    return (
        '<svg aria-hidden="true" viewBox="0 0 460 590" width="460" height="590">'
        '<circle cx="289" cy="197" r="192" fill="#EA4C25"/>'
        '<path d="M80 590L460 210V590Z" fill="#22478B"/>'
        + rings
        + '<path d="M305 302h155v288H17Z" fill="#171818"/>'
        '<circle cx="305" cy="302" r="112" fill="#F6F1E4"/>'
        '<path d="M305 190a112 112 0 0 1 0 224Z" fill="#E94622"/>'
        '<circle cx="305" cy="302" r="38" fill="#171818"/>'
        '<path d="M63 544L305 302H460" stroke="#F7EFDC" stroke-width="2" fill="none"/>'
        '<circle cx="305" cy="302" r="7" fill="#F7EFDC"/></svg>'
    )


def ticket_engraving() -> str:
    """Fine lathework in the two margins of the receipt total."""
    curves = "".join(
        f'<ellipse rx="162" ry="63" transform="rotate({angle})"/>'
        for angle in range(0, 180, 4)
    )
    return (
        '<svg aria-hidden="true" viewBox="0 0 960 380" preserveAspectRatio="none" width="100%" height="100%">'
        '<g fill="none" stroke="#B13929" stroke-width="1.25" opacity=".42">'
        f'<g transform="translate(8 190)">{curves}</g><g transform="translate(952 190)">{curves}</g>'
        '</g></svg>'
    )


def glass_orbit() -> str:
    """Stack translucent elliptical sections along a twisting axis."""
    slices = []
    for i in range(84):
        t = i / 83
        a = -52 + 124 * t
        x, y = 240 + 60 * math.sin(t * math.pi * 2), 144 + 224 * t
        slices.append(
            f'<ellipse transform="translate({x:.1f} {y:.1f}) rotate({a:.1f})" '
            f'rx="196" ry="{76 + 25 * math.sin(t * math.pi):.1f}" fill="url(#orbit-face)" '
            f'stroke="url(#orbit-edge)" stroke-width="{1.6 if i % 4 else 3}"/>'
        )
    return (
        '<svg aria-hidden="true" viewBox="0 0 490 540" width="490" height="540">'
        '<defs><linearGradient id="orbit-face" x2="1" y2="1">'
        '<stop stop-color="#ebfeff" stop-opacity=".13"/><stop offset=".22" stop-color="#4571F8" stop-opacity=".09"/>'
        '<stop offset=".58" stop-color="#553cde" stop-opacity=".06"/>'
        '<stop offset=".8" stop-color="#42C2FE" stop-opacity=".13"/>'
        '<stop offset="1" stop-color="#c4fbff" stop-opacity=".4"/></linearGradient>'
        '<linearGradient id="orbit-edge" x2=".9" y2=".45">'
        '<stop stop-color="#ffffff"/><stop offset=".18" stop-color="#8CB1FF"/>'
        '<stop offset=".46" stop-color="#4F5BE2" stop-opacity=".6"/>'
        '<stop offset=".65" stop-color="#ffffff" stop-opacity=".85"/>'
        '<stop offset="1" stop-color="#19B2CD"/></linearGradient></defs>'
        + "".join(slices) + '</svg>'
    )


def signal_field() -> str:
    """Wireframe illustration for the terminal, separate from the data plots."""
    paths = []
    for i in range(39):
        t = i / 38
        y = 206 + 174 * t
        x = 258 + 72 * math.sin(t * 4)
        h = 170 + 34 * math.sin(t * 5)
        paths.append(
            f'<path d="M0 {y:.1f} C140 {y:.1f} {x-80:.1f} {y-h:.1f} {x:.1f} {y-h:.1f} '
            f'S{x+132:.1f} {y+28:.1f} 534 {y-84:.1f}" stroke="url(#signal)" stroke-width="1.8" fill="none"/>'
        )
    return (
        '<svg aria-hidden="true" viewBox="0 0 534 380" width="534" height="380">'
        '<defs><linearGradient id="signal" x2="1" y2=".16">'
        '<stop stop-color="#4AE7C0" stop-opacity="0"/><stop offset=".32" stop-color="#56F6C9"/>'
        '<stop offset=".68" stop-color="#52CAFF"/><stop offset="1" stop-color="#8399FA" stop-opacity=".45"/>'
        '</linearGradient></defs>' + "".join(paths) + '</svg>'
    )
