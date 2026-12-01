# Photographic Christmas

Waveshare uses photographic fir branches, golden lights, velvet, presents and a sleigh from 1 to 26 December. Spaceagon uses matching photographic artwork when its Christmas theme is selected, including automatic seasonal selection. Its independent clock faces retain their own dial designs. Decorative page headings are removed from the Waveshare dashboard; useful dates, appointments and weather remain.

![Synthetic Waveshare dashboard examples](../companion/docs/christmas.png)

## Traditional advent calendar

A snowy village is printed on textured cardboard. Only today's numbered door is shown, large and centred. When the advent page appears, its printed flap pauses briefly, then hinges open over 1.9 seconds. It stays open until the page changes. Each day has its own photographic reveal, including presents, Santa, a sleigh, woodland animals and traditional decorations. The calendar repeats each December; there are no network image requests.

![Host-rendered door animation](../companion/docs/advent-opening.gif)

![Actual Spaceagon renderer in the official simulator; synthetic date and data](../docs/christmas-badge.gif)

## Lights and priorities

Christmas idle lights gently twinkle red, green, gold and blue on Spaceagon and the EEH logo, respecting each saved brightness. The Keebdexpansion keyboard joins the scheme at 100% by default; Mission Control offers a separate Keyboard LEDs slider with device acknowledgements and persistent brightness. The app uses the existing keyboard driver and releases its LED ownership on exit. The monochrome matrix shows a slow garland at its focus brightness. Active team status, own calls, notifications, focus and away mode retain precedence. Existing priority LEDs return to normal brightness when answered.

## Assets and versions

No SD card is required. Spaceagon's 29 optimised PNG assets total about 278 KB; Waveshare stores its larger RGB565 artwork in application flash, leaving pairing and the audio filesystem intact. Fixed manifest names, PNG structure, dimensions, byte lengths and SHA256 are checked. Missing badge assets fall back to the original drawn Christmas theme.

Source artwork and generation prompts: [artwork/christmas](../artwork/christmas/PROMPTS.md). Versions: Spaceagon 0.28.4; Waveshare 0.12.3; broker keyboard control image 0.15.1. All README media uses synthetic data and is not a physical hardware photograph.

## Warm weather and lunar pages

Christmas idle screens use warm ivory and gold, including calendar highlights. Weather and rain have photographic icons; the textured Moon is shaded for the approximate calculated phase, with Santa and his reindeer passing across it. The generated lunar artwork is decorative rather than a geographically exact scientific lunar map. Arecibo and meteor pages are disabled in Waveshare rotation; weather, next-hour rain, Moon, seasonal Advent and calendar remain.

![Moon and sleigh, synthetic host render](../companion/docs/moon-christmas.gif)

## Photo frame, countdown and festive bells

[Upload photographs, centre the Christmas clock, and enjoy the countdown, original daily quotations and festive ringtones](PHOTO-FRAME.md).
