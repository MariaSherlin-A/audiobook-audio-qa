# Audiobook Audio QA Checker

Scans narrated audio for three common production defects: **long silences**, **clipping**
and **sudden volume jumps**. Each candidate goes into a timestamped Excel issue log for a human
to confirm by listening. A Streamlit app shows each flag on the waveform and plays it back.

**Live demo:** [https://audiobook-audio-app-jk6ofnuxtjsmtcgc4z2vqe.streamlit.app/](https://audiobook-audio-app-jk6ofnuxtjsmtcgc4z2vqe.streamlit.app/) (Streamlit Community Cloud; pick a sample excerpt or upload a chapter)

**Held-out result:** on 12 new chapters (250 min, 12 readers not used during development), with
thresholds frozen before scanning, **32 of 36 flags were confirmed by ear: 88.9% precision**
(95% interval 74.7-95.6%).

![App overview: waveform with flagged regions, issue table and Excel download](docs/app_overview.png)

## Why audio QA matters for audiobooks

A listener hears every second of an audiobook, usually on headphones. A 6-second dropout sounds
like the player froze. A clipped word crackles. A re-recorded line at a different gain makes
people reach for the volume control. Publishers check for these before release, and catalogues
are too large for someone to listen to end to end. Automated checks narrow the work down to a
short list of timestamps, and a human makes the final call on each one, because some of what a
detector flags (a dramatic pause, a shouted line) is intentional.

This project does that first pass and measures how often the flags are right.

## What it does

```
python -m aqa scan data/audio --out reports/issue_log.xlsx
```

```
dalyrimple_goes_wrong_fitzgerald_wsc_64kb.mp3            40.1 min  Silence: 2  Clipping: 1  Volume jump: 3
lost_sanjak_saki_db_64kb.mp3                             17.5 min  Silence: 0  Clipping: 0  Volume jump: 4
...
8 files, 137.1 min, 24 defect flags: Clipping 1, Volume jump 23
Report-only (Info sheet): Silence 6
```

The Excel log has three sheets, styled like a QA tracker (frozen header, filters, severity colours):

| Sheet | Contents |
|---|---|
| **Issues** | One row per flag: ID, file, title, type, start/end (`hh:mm:ss.mmm`), duration, severity, measured value, detail, plus a **verdict (Real/False)** column with a drop-down for the reviewer |
| **Info** | Long silences, listed for awareness but not counted as defects (see below) |
| **Summary** | Flags by type and file, defects per hour, and every threshold with its reason |
| **Precision** | Live formulas: flags, reviewed, Real, False, precision and review coverage per type and overall |

Two helper commands support the listening review:

```
python -m aqa clips reports/issue_log.xlsx data/audio --out reports/clips   # one WAV per flag, 2 s padding
python -m aqa precision reports/issue_log.xlsx                              # precision from the verdicts
```

## How each detector works

All thresholds live in [`config.yaml`](config.yaml), each with a written reason, and appear in the
Summary sheet of every log. Audio is analysed at its native sample rate.

### Long silence
* RMS level in **50 ms frames**; a frame is silent below **-45 dBFS**. Narration sits around
  -30 to -18 dBFS and home-studio room tone around -65 to -50 dBFS, so -45 sits between them.
* A run of silent frames of **3 s or more** is flagged. Sentence pauses are 0.3-1 s and paragraph
  breaks 1.5-2.5 s; 3 s reads as dead air.
* Silence before the first word and after the last word is **ignored**, because publishing specs ask
  for that padding.
* Severity: 3-5 s Low, 5-8 s Medium, 8 s or more High.
* **Report-only.** Silences go to the Info sheet and are not counted as defects
  (`silence.report_only` in `config.yaml`). The listening review showed why: 5 of 6 silence flags were
  deliberate pauses, and duration did not separate them. The one real gap was *less* unusual for its
  reader (1.4x their 95th-percentile pause) than the deliberate ones (1.8-2.9x), so a
  reader-relative threshold would have dropped the real one first.

### Clipping
* Looks for **runs of 3 or more consecutive samples with |x| >= 0.99**. A single sample at the
  ceiling can be a clean peak; three in a row is a flattened wave top.
* Checked on **every channel**. Averaging stereo to mono would hide a clipped channel: on one
  chapter here, a 1.08 peak in one channel dropped to 0.95 in the mono mix.
* Runs within 250 ms are merged into one event. Severity: under 20 clipped samples Low, 20+
  Medium, 100+ High.

### Sudden volume jump
* RMS level of each **400 ms window**, compared with the **median level of the voiced windows in
  the previous 3.2 s** (the reader's current speaking level).
* Flagged when a window is **more than 10 dB** above or below that level **and the change holds for
  at least 2 windows** (800 ms). Only windows louder than -40 dBFS count, so a word starting after a
  pause is not a "jump from silence".
* Severity: 10-13 dB Low, 13-16 dB Medium, 16 dB or more High.

**Why not just compare each window with the one before it?** That was the first version. On these
chapters, neighbouring 400 ms windows of normal speech differ by about 5-6 dB (standard deviation),
because one window holds a stressed vowel and the next a soft consonant. A 10 dB threshold on raw
neighbour differences produced about 1,100 flags across the 8 chapters, almost all normal speech.
Comparing with the reader's recent level and requiring the change to last brought that down to 23.
With an 8 dB threshold it would be 74.

## Results

Data: 8 public-domain LibriVox chapters, 8 different readers, 137 minutes, from three multi-reader
collections (Short Story Collection Vol. 003, 004 and 050), so recording setups and levels vary. Full list in
[`data/sources.csv`](data/sources.csv).

| Chapter | Reader | Minutes | Silence | Clipping | Volume jump |
|---|---|---:|---:|---:|---:|
| Dalyrimple Goes Wrong (F. Scott Fitzgerald) | William Coon | 40.1 | 2 | 1 | 3 |
| The Trimmed Lamp (O. Henry) | thestorygirl | 30.0 | 2 | 0 | 10 |
| The Lost Sanjak (Saki) | David Barnes | 17.5 | 0 | 0 | 4 |
| A Dark Brown Dog (Stephen Crane) | michaelrpiazza | 15.0 | 1 | 0 | 1 |
| The Occasional Garden (Saki) | Bob Neufeld | 11.1 | 0 | 0 | 0 |
| A Burgling Incident (Arthur Morrison) | Algy Pug | 10.7 | 0 | 0 | 1 |
| The Story of Muhammad Din (Rudyard Kipling) | NoelBadrian | 8.2 | 0 | 0 | 1 |
| The Pearl of Toledo (Prosper Mérimée) | loubet | 4.6 | 1 | 0 | 3 |
| **Total** | | **137.1** | **6** | **1** | **23** |

**Clipping is rare in this material.** Of 40 chapters checked in Vol. 001-003 (peak level only),
four reach 0 dBFS, and only one has a run of 3 or more samples at |x| >= 0.99: a single 3-sample
event in *Dalyrimple Goes Wrong*. In the Vol. 050 chapters, peaks stay below -3 dBFS.

### Precision from listening review

All 30 flags were reviewed on headphones (no sampling) and marked Real or False in the issue log.
The reviewed log is [`reports/issue_log.xlsx`](reports/issue_log.xlsx), and its Precision sheet
recalculates from the verdict column. It was produced before silence became report-only, so its
Issues sheet still includes the six silence flags.

| Type | Flags | Real | False | Precision |
|---|---:|---:|---:|---:|
| Silence | 6 | 1 | 5 | 16.7% |
| Clipping | 1 | 1 | 0 | 100% (one event, too few to generalise) |
| Volume jump | 23 | 17 | 6 | 73.9% |
| **Overall** | **30** | **19** | **11** | **63.3%** |

What the review showed:

* **Severity ranks volume jumps well.** All 9 Medium and High volume jumps (13 dB or more) were
  real; Low ones (10-13 dB) were real 8 times out of 14 (57%). A reviewer short on time can start
  with Medium and High.
* **Long silence is the weakest detector (1 of 6).** Every flagged gap is between 3.0 and 5.1 s,
  and in narration most of those are deliberate pauses. A fixed duration threshold cannot tell a
  scene break from dead air; it needs the context the listener has.
* **Upward and downward jumps** were real at similar rates (10 of 14 up, 7 of 9 down).

### After the review: silence made report-only

The review showed silence was the main source of false flags, so it was moved to report-only.
Computed from the same verdicts:

| Setup | Defect flags | Real | Precision | Real issues no longer counted |
|---|---:|---:|---:|---:|
| As reviewed (all three detectors) | 30 | 19 | 63.3% | 0 |
| Silence report-only | 24 | 18 | **75.0%** | 1 (still listed on the Info sheet) |

The 75.0% was **tuned on the same 30 reviewed flags**, so it is an optimistic estimate, not a
held-out result. Raising the volume-jump threshold was also considered and rejected: at 12.5 dB
precision rises only to 68.8% while 8 of the 19 real issues are lost.

### Held-out validation

To check the tuned setup honestly, it was run on chapters it had never seen:

* **Chosen before scanning, by a fixed rule:** three new chapters first, then every remaining
  Vol. 004 chapter (catalogue order) whose reader was not already used, one per reader, excluding
  any chapter scanned during development. The list was committed before the scan
  ([`data/validation_sources.csv`](data/validation_sources.csv)).
* **Thresholds frozen:** `config.yaml` and the detector code were not changed after the scan.
* **Every flag reviewed** on headphones and marked Real or False:
  [`reports/validation_log.xlsx`](reports/validation_log.xlsx).

12 chapters, 12 readers, 250.4 minutes produced 36 defect flags (all volume jumps; no clipping) and
7 silences on the Info sheet.

| Severity | Flags | Real | Precision |
|---|---:|---:|---:|
| High | 4 | 4 | 100% |
| Medium | 11 | 9 | 81.8% |
| Low | 21 | 19 | 90.5% |
| **All** | **36** | **32** | **88.9%** |

* The 95% Wilson interval for 32 of 36 is **74.7-95.6%**, so the true rate is likely well above the
  63.3% first-pass figure but the sample is still small.
* Downward jumps were real 17 times out of 21, upward ones 15 out of 15.
* No clipping occurred in the held-out chapters, so this measures the volume-jump detector only.
* The same person reviewed both sets, so the verdicts share one listener's judgement.

| Stage | Defect flags | Precision |
|---|---:|---:|
| First pass, all three detectors | 30 | 63.3% |
| Silence report-only, same flags (tuned) | 24 | 75.0% |
| **Held-out, 12 new chapters** | **36** | **88.9%** |

## Screenshots

| Listening to each flag | A clipping event on the waveform |
|---|---|
| ![Per-flag audio players](docs/app_listen.png) | ![Clipping flag shaded in red](docs/app_clipping.png) |

## How to run

Python 3.11 or newer.

```bash
pip install -r requirements-dev.txt
python scripts/fetch_audio.py            # downloads the 8 chapters in data/sources.csv into data/audio/
python -m aqa scan data/audio --out reports/issue_log.xlsx
python -m pytest                         # synthetic-signal tests
streamlit run streamlit_app.py           # the app; also works with your own files via upload
```

The tests write synthetic WAVs (narration-like shaped noise at about -30 dBFS) and check each
detector against a known defect: a 4 s gap, a clipped burst, a +12 dB step, clipping in only one
stereo channel, head/tail padding that must not be flagged, and a clean control that must
produce no flags.

## Project layout

```
aqa/                 detectors, Excel report, CLI (python -m aqa)
config.yaml          thresholds, each with a reason
streamlit_app.py     the app
tests/               synthetic-signal tests
scripts/             fetch the chapters, cut the demo excerpts
samples/             short public-domain excerpts for the app (with ATTRIBUTION.md)
data/sources.csv     title, author, reader, URL and duration of every chapter
reports/             the reviewed issue log
docs/                screenshots
```

## Limitations

* **Intentional pauses look like dead air.** A dramatic pause or a scene break over 3 s is flagged
  the same as a dropout. In the review, 5 of the 6 silence flags were not defects. That is why every
  flag gets a human verdict.
* **Emphasis looks like a volume jump.** A shouted line, a whisper, or a character voice can move
  the level by more than 10 dB on purpose.
* **Borderline jumps depend on window alignment.** Volume is measured in fixed 400 ms windows. A
  step of 10-11 dB can be flagged or missed depending on where the window grid falls; the demo
  excerpts start on multiples of 0.4 s so they match the full-chapter scan.
* **Clipping after the fact.** If a recording clipped and was then turned down, its flat tops sit
  below 0.99 and are not caught. MP3 encoding also rounds off flat tops, so 3-sample runs are a
  conservative test on compressed audio.
* **Fixed silence gate.** -45 dBFS works for these chapters. A recording with loud hiss (room tone
  above -45 dBFS) would hide its silences.
* **Not covered:** noise floor, mouth clicks, plosives, background noise, overall loudness against
  a target (for example ACX: -23 to -18 dB RMS, peaks under -3 dB), or wrong and missing words.

## Attribution

All audio comes from [LibriVox](https://librivox.org), whose recordings are in the public domain.
Chapter details (title, author, reader, source URL) are in [`data/sources.csv`](data/sources.csv),
and the demo excerpts are credited in [`samples/ATTRIBUTION.md`](samples/ATTRIBUTION.md). Full
chapters are not stored in this repository.
