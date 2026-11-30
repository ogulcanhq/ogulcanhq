# Maintaining the profile README

This repository holds the GitHub profile README and everything needed to rebuild its images.
All asset paths are relative, and fonts and icons are stored here, so nothing depends on
another repository or an external service.

```
README.md              The profile. Card and stack blocks are generated; the rest is hand-written
assets/hero/           Hero, light and dark
assets/cards/          Each card's header image (icon + name), light and dark
assets/icons/          Official app icons, copied from each project's AppIcon.icns
assets/spacer.svg      Transparent 1x1 image that makes tables full width
scripts/content.json   Single source for the hero, every card and the stack
scripts/generate.py    Builds the images and rewrites the generated README blocks
scripts/fonts/         Geist and Geist Mono (SIL OFL 1.1, see OFL.txt)
```

## Regenerating

```sh
pip install fonttools        # only dependency
python3 scripts/generate.py
```

The README never needs a build to render. Run the script after editing `content.json`.
It rewrites the images and the README blocks between `<!-- generated:… -->` and
`<!-- /generated:… -->`; everything outside those markers (hero markup, About, Connect) is
hand-written and left alone. The hero's `alt` text is hand-written too: update it when the hero copy changes.
Output is deterministic, and the script stops with a message if any image text gets too wide.

## Adding an open-source project

Append to `sections.open-source` in `scripts/content.json`, then run the script:

```json
{
  "id": "example",
  "name": "Example",
  "url": "https://github.com/ogulcanhq/example",
  "description": "One sentence. It is native text, so length only affects wrapping.",
  "meta": ["Swift", "SwiftUI", "MIT"],
  "icon": {"type": "png", "file": "assets/icons/example.png"}
}
```

For the icon, export the 256 px image from the app's icon set
(`iconutil -c iconset AppIcon.icns`, then use `icon_128x128@2x.png`).
Without an official icon, use `{"type": "monogram", "letter": "E"}`.
List order in `content.json` is display order.

## Adding an independent product

Append to `sections.building`. Leave out `url` (no link arrow is drawn) until there is a public
page, and set `"status": "In Development"` (or another short status) for the accent dot label.

## Editing the technical stack

Edit `stack` in `content.json`: each group has a `label` and `items`. Groups and items appear
in the order listed. Multi-word items are written with non-breaking spaces, so a chip never
splits across two lines.

## Changing colours or sizes

Theme colours are in `THEMES` at the top of `scripts/generate.py`; both themes are always
generated together, so they cannot drift apart. Keep the accent for small details only.

## How the layout works (GitHub constraints)

- **Cards are tables.** GitHub strips CSS, so a table is the only bordered box available.
  Each card is its own `<tbody>`, so GitHub's zebra striping never applies.
- **Full-width tables.** GitHub sizes a table to its content. The transparent spacer
  (`width="2000"`, floated right, 1 px tall) makes the content wider than any README column,
  and GitHub's `max-width: 100%` then sets every table exactly to the column width. The spacer
  sits inside a bare `<picture>` so GitHub does not turn it into a link.
- **Header images never scale.** Each header must fit 265 px, the narrowest table cell on a
  375 px phone (the README column is 293 px there). The script enforces this.
- **Descriptions and metadata are real text**, so they stay 16 px and 12 px at every width
  and remain searchable and selectable.
- **The hero is 460 px wide** and has no frame. On a 375 px phone it shrinks to 0.64x, which keeps
  the tagline at about 12 px. If you lengthen hero copy, the script rejects anything wider
  than 460 px.
- **Theme switching** uses `<picture>` with exactly `media="(prefers-color-scheme: dark)"`.
  GitHub rewrites that attribute to follow each viewer's GitHub theme and replaces the whole
  value, so never combine it with width queries.
