# oTree-Template

A ready-to-run oTree study you copy to start a new experiment. It has four apps
(consent, instructions and quiz, your task, endings), a shared look, recruitment
plumbing for a physical lab and for Prolific, and guards that stop a live study
from breaking quietly. You put your game in `main/` and run it.

## What participants see

<table>
  <tr>
    <td width="50%"><img src="docs/figures/readme/1_welcome_consent.png" alt="Welcome and consent screen, lab variant"><br><b>before</b> app: welcome and consent, lab variant (consent by continuing, no box to tick)</td>
    <td width="50%"><img src="docs/figures/readme/2_instructions.png" alt="Instructions page"><br><b>intro</b> app: an instructions page</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/figures/readme/3_decision.png" alt="Example decision screen"><br><b>main</b> app: an example decision screen</td>
    <td width="50%"><img src="docs/figures/readme/4_results.png" alt="Results screen, lab variant"><br><b>outro</b> app: results screen, lab variant</td>
  </tr>
</table>

## What the experimenter sees

<img src="docs/figures/readme/monitor.png" alt="Experimenter monitor page" width="100%">

**Monitor** page: a lab session in progress, one row per participant. Interactive versions of these screens are on [juliantait.eu/otree-template.html](https://juliantait.eu/otree-template.html).

## What you get

- **Four apps in order**: `before` (welcome, consent, Prolific ID and device check), `intro` (instructions and quiz), `main` (your task), `outro` (endings, demographics, payment).
- **Lab or Prolific from one switch** in `settings.py`, plus a debug mode and a pilot feedback form that are independent of it.
- **Prolific built in**: ID capture, a device check, and five endings that each send people back with their own completion code.
- **A live experimenter dashboard** at `/experimenter_dashboard`, with a Download data button for plain CSV files.
- **Timed rounds with a server-side clock**: each round of the task has a time limit (`round_time_limit_s` in `settings.py`, 120 s; 0 turns it off). The clock starts once the page is on screen, keeps running if the page is reloaded or reopened, and a round whose time ran out is stored as a time-out.
- **Payment done once**: one payment rule in `outro/payment_rule.py` and a Results receipt for participants.
- **Checks before you launch**: a config check, an upgrade check against a copy of the live database, and a test suite that drives real pages.
- **Docker image** that will not wipe your data on restart.

## Quick start

You need Python 3.9 or newer.

```bash
pip install otree==6.0.15
otree devserver
```

Open http://localhost:8000/demo and click through a session. Nothing needs configuring first. Do not run `otree resetdb` before `devserver`.

To turn it into your study:

1. **Copy the template** and start your study's own decision log, `.claude/decisions/study.md`, from `.claude/decisions/_study_stub.md`.
2. **Pick lab or Prolific** in `settings.py` (the `recruitment` profile and the completion codes).
3. **Build your game in `main/`**, replacing the placeholder task. Guide: `.claude/skills/writing-task/SKILL.md`.
4. **Write the instructions and quiz** in `intro/instructions_text.html` and `intro/quiz_items.py`.
5. **Set the payment rule** in `outro/payment_rule.py`.
6. **Check before launch**: `python3 scripts/prelaunch_check.py`, and `scripts/predeploy_check.sh` if the study already has participants.

The full walkthrough is in [`.claude/reference/editing_a_study.md`](.claude/reference/editing_a_study.md).

## Folder layout

| Folder | What is in it |
| --- | --- |
| `before/` `intro/` `main/` `outro/` | the four oTree apps, run in this order |
| `core/` | shared Python modules the apps import (helpers, guards, dashboard, Download data) |
| `scripts/` | launch and deploy checks, data export and formatting, lab start scripts |
| `scripts/tests/` | the test suite: real HTTP flows and measured browser checks |
| `_static/` | shared CSS, JavaScript, images and the page template |
| `_templates/` | pages served outside oTree's page system (the room welcome gate) |
| `docs/` | guides for running a study: hosting, Prolific, Postgres, design principles, and the data codebook |
| `.claude/skills/` | how-to guides for writing the task, instructions, quiz, consent and tests |
| `.claude/reference/` | the detailed reference, by topic (written for AI agents, readable by anyone) |
| `.claude/decisions/` | the decision log, by topic: why things are the way they are |
| `previews/` | instruction previews; double-click `Preview_Instructions.command` there to make them (macOS) |

`settings.py` stays at the root: it holds the session configs, the recruitment profiles and every switch.

## Working with the data

oTree exports wide data: one row per participant, with every round of every app as its own set of columns. `scripts/otree-wide-to-long.R` reshapes that into long data, one row per participant × app × round, with the participant-level fields (treatment, quiz attempts, age, gender, earnings) repeated on every row.

1. Put the wide session CSVs in one folder, and nothing else (every `.csv` there is read and stacked).
2. Run `Rscript scripts/otree-wide-to-long.R path/to/folder/ long.csv`. It needs the R packages `readr` and `dplyr`.
3. The long data is written to `long.csv` (or `otree_long.csv` in the current folder if you leave the name out).

From R, `source("scripts/otree-wide-to-long.R")` and call `load_data("path/to/folder/")` to get a data frame instead. When you add fields to `main/` or change the number of rounds, update the configuration block at the top of the script to match. [`docs/CODEBOOK.md`](docs/CODEBOOK.md) describes every column.

## Where to read next

- **Running a study**: [`docs/README.md`](docs/README.md). What to change, what to check before launch, how participants get paid.
- **Hosting online**: [`docs/hosting_railway.md`](docs/hosting_railway.md) for Railway, [`docs/hosting_local.md`](docs/hosting_local.md) for a machine you control, [`docs/running_on_prolific.md`](docs/running_on_prolific.md) for Prolific, [`docs/postgres_assumptions.md`](docs/postgres_assumptions.md) if you use Postgres.
- **A lab session**: [`.claude/reference/participant_flow.md`](.claude/reference/participant_flow.md) (lab flow) and `scripts/set_up_otree.bat` for the lab PC.
- **Reading your data**: [`docs/CODEBOOK.md`](docs/CODEBOOK.md), the analyst's reference: every column and exit code.
- **Why something is the way it is**: [`.claude/decisions/`](.claude/decisions/README.md).
- **Rules for editing the template**: [`CLAUDE.md`](CLAUDE.md), with the topic index into `.claude/reference/`.

## Working with Claude

This template is set up for Claude Code. Open the project folder in Claude Code and describe what you want in plain words. Claude reads [`CLAUDE.md`](CLAUDE.md) at the start of every session, so it knows the rules, guards and checks, and it follows the pointers there into `.claude/reference/` and `.claude/skills/` when a task needs them.

Useful things to ask:

- **"Build my task in `main/`"**, describing your game. It follows `.claude/skills/writing-task/SKILL.md` and updates the tests that go with it.
- **"Rewrite the instructions and quiz for my game"**. It uses `.claude/skills/writing-instructions/SKILL.md` and `.claude/skills/writing-quiz/SKILL.md`.
- **"Set up hosting for a Prolific study"** or **"prepare the lab session"**. It uses `.claude/skills/hosting-a-prolific-study/SKILL.md` and `docs/hosting_railway.md`, or the lab scripts.
- **"Run the checks and tests before launch"**. It runs `scripts/prelaunch_check.py`, `scripts/predeploy_check.sh` and the suite in `scripts/tests/`.

Check its work in a browser before you launch. The checks catch a lot, not everything.

## Attribution (oTree)

The "powered by oTree" badge is hidden (see `_static/global/css/base.css`). The oTree licence is met by **citing the oTree paper** in any write-up: Chen, D. L., Schonger, M., & Wickens, C. (2016). oTree: An open-source platform for laboratory, online, and field experiments. *Journal of Behavioral and Experimental Finance*, 9, 88–97.
