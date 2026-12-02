# Project Rainbow

*Keeping spirits high and nozzles clear.*

Inkjet printers that sit unused get blocked nozzles and lose their ink priming. Project Rainbow is a Home Assistant integration that prints one cheerful poster a week, by default on Monday morning. Each poster has a different, slightly ridiculous motivational message, a rainbow and some lollipops, and every ink channel gets a little exercise.

<img src="docs/example-poster.jpg" alt="Example poster: Happy Monday!, a rainbow over a smiling sun, a motivational message and a row of lollipops" width="360">

- Works with any **driverless network printer** (IPP Everywhere or AirPrint). No drivers, no vendor software, no computer left on.
- The poster includes **solid areas of cyan, magenta, yellow and black**, but uses only a few percent ink coverage per channel on one sheet of A4 or Letter.
- **A new message every week**, from 130 hand-written ones (over two years before a repeat). Optionally, alternate weeks with a generator of absurd corporate positivity. Reprinting in the same week gives the same poster.
- **Plain pages when you need them**: a regular test page, and purge pages that run solid blocks of all four inks, or of just one, to clear a stubborn channel.
- **Preview on your dashboard** with an image entity, so checking the poster uses no paper.
- **Never retries.** If a print fails you get a notification and a problem sensor, never a stack of duplicate posters.

## Requirements

- Home Assistant 2025.2 or newer.
- A network printer that accepts at least one of `image/jpeg`, `image/pwg-raster` or `application/pdf` over IPP. Most printers sold since about 2015 do. To check yours before installing, see [Trying it without Home Assistant](#trying-it-without-home-assistant).

## Installation

### HACS

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/phooper-ic/ha-project-rainbow`, type **Integration**.
2. Find **Project Rainbow** in HACS, download it, and restart Home Assistant.
3. Settings → Devices & services. Your printer is usually discovered automatically. If not, choose **Add integration → Project Rainbow** and enter its address (for example `printer.local` or `ipp://192.0.2.5/ipp/print`).

### Manual

Copy `custom_components/project_rainbow` into your Home Assistant `config/custom_components/` folder and restart.

## What you get

Each printer becomes a device with these entities:

| Entity | What it does |
|---|---|
| **Print now** (button) | Prints the selected page type once (this week's poster by default) |
| **Purge: all colours / cyan / magenta / yellow / black** (buttons, Diagnostic) | Maintenance only: prints one purge page. Uses a lot of ink; never scheduled |
| **Test job (no paper)** (button) | Asks the printer to validate the job (IPP Validate-Job) without printing |
| **Weekly print** (switch) | Turns the schedule on or off |
| **Print day** (select) | Monday by default, of course |
| **Page type** (select) | What *Print now* and the schedule print: *Poster* or *Test page* |
| **Print time** (time) | 08:00 by default |
| **Poster preview** (image) | The selected page as it would print now, for dashboards |
| **Last print** (sensor) | When the printer last accepted a poster. Attributes: `message`, `page`, `job_id` |
| **Print problem** (binary sensor) | On when the last attempt failed. Attribute: `error` |

The schedule entities keep their values across restarts. Change them from any dashboard.

### Options

Settings → Devices & services → Project Rainbow → **Configure**:

- **Print quality**: draft, normal (default) or high.
- **Messages**: *Curated only* (default) or *Curated + generated*, which alternates weeks with procedurally generated nonsense.
- **Show a notification when a print fails**: on by default.
- **Name for the greeting**: "Happy Monday, *name*!" instead of "Happy Monday!".
- **Document format**: leave on *auto* unless your printer mishandles the format it chose.

### Action: `project_rainbow.print`

```yaml
action: project_rainbow.print
data:
  page: test_page                                                # optional; default: the Page type select
  message: "You are the sprinkles on the cupcake of this week."  # optional, poster only
  dry_run: false                                                 # optional; true = Validate-Job only
  # config_entry_id: ...                                         # only if you have several printers
```

The action returns `job_id`, `message`, `page` and `dry_run`. Page types: `poster`, `test_page`, `purge_all`, `purge_cyan`, `purge_magenta`, `purge_yellow`, `purge_black`.

### Event: `project_rainbow_print_result`

This fires after every attempt with `success`, `dry_run`, `trigger` (`manual` or `schedule`), `page`, `message`, `job_id` and `error`. For example, to get failures on your phone as well:

```yaml
triggers:
  - trigger: event
    event_type: project_rainbow_print_result
    event_data:
      success: false
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: Project Rainbow
      message: "{{ trigger.event.data.error }}"
```

## Test and purge pages

- **Test page**: solid C, M, Y, K, R, G and B patches, tint ramps for each ink, grey and hue gradients, a nozzle-check style pattern, 1 and 2 pixel lines and text from 6 to 20 pt. It uses about as much ink as the poster.
- **Purge: all colours**: a full-width solid band of each ink, about 15% coverage per ink.
- **Purge: cyan / magenta / yellow / black**: five solid bands of one ink, about 55% coverage. These use a lot of ink, so they are manual only: press the purge buttons (or use the action) when a channel is streaky. The schedule never prints them. The black page is sent in monochrome mode, so the printer uses black ink only.

## How it works

1. **Rendering**: Pillow draws the poster at 300 dpi, using the bundled Fredoka font. No internet access is needed.
2. **Encoding**: Project Rainbow picks the first format the printer accepts, in this order: JPEG, PWG raster, PDF.
3. **Sending**: one IPP Print-Job with `print-quality` normal, `media` set to the printer's default paper, colour, one-sided, `print-scaling=fit`.

**About colour.** Driverless printers accept RGB (sRGB), not CMYK, so the printer does its own ink separation. The poster uses pure sRGB cyan, magenta, yellow and black, plus red, green and blue, which most printers reproduce with solid single inks or pairs. That's enough to keep every channel flowing, but exact ink use depends on the printer's colour management.

**About duplicates.** At most one scheduled print per day. Prints missed while Home Assistant was down are not caught up, and failed prints are never retried. If the printer accepts the document but doesn't reply in time, the failure message says it *may* have printed.

## Trying it without Home Assistant

You need Python 3.10+ and Pillow (`pip install pillow`):

```bash
python scripts/rainbow.py render --out poster.jpg --stats         # preview this week's poster
python scripts/rainbow.py attrs ipp://printer.local/ipp/print     # what does the printer support?
python scripts/rainbow.py check ipp://printer.local/ipp/print poster.jpg   # Validate-Job, no paper
python scripts/rainbow.py print ipp://printer.local/ipp/print poster.jpg   # one real page
```

`render` also takes `--type` (`test_page`, `purge_all`, `purge_cyan`, ...), `--date`, `--page letter`, `--name`, `--message` and `--generated`. Use a `.pwg` or `.pdf` output file name for those formats. Print the black purge page with `--mono`.

## Tested printers

| Printer | Format used | Notes |
|---|---|---|
| HP Smart Tank 7300 series | `image/jpeg` | No PDF support; PWG raster also accepted |

Tried another printer? Please open an issue or pull request to add it.

## Contributing

New messages are very welcome: add them to [`messages.txt`](custom_components/project_rainbow/messages.txt), one per line, under about 100 characters, cheerful and family-friendly. Run the tests with `pip install -r requirements_test.txt && pytest`.

## Licence

MIT. The bundled [Fredoka](https://github.com/hafontia/Fredoka-One) font is under the SIL Open Font License 1.1 (see `fonts/OFL.txt`).
