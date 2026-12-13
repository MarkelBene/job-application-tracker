# Job Application Tracker

[![tests](https://github.com/MarkelBene/job-application-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/MarkelBene/job-application-tracker/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**This tool reads your inbox and keeps a tracker spreadsheet up to date for you.**
**Hope it helps you organizing better your job hunt :)**


![The tracker spreadsheet, made from fictional demo data](docs/screenshot.png)
<sub>Made with `job-tracker demo`: all companies are fictional.</sub>

---

## The problem

When applying for jobs, I often find myself loosing track of where have I applied, when, which companies rejected me etc. So, this spreadsheet fixes that by updating it through reading your inbox.

It banks on application processes leaving common patterns such as *"we received your application"*, *"complete your online test by Friday"*, *"we won't be moving forward"*. 

## Who it's for

Students and graduates applying to many internships and graduate programmes at once, mostly through company career portals (Workday, Greenhouse, Ashby...), who want an overview **without maintaining it**.

I built it for my own search, after a few months of applications had buried the answers in my inbox.

## What you get

One spreadsheet, rebuilt every time you run the tool:

- **A dashboard on top:** how many applications are at each stage, how many you sent each week (coloured by where they stand now), your response rate, how many have gone quiet, and how long a rejection usually takes.
- **One row per application:** company, role, status, dates, days since you last heard, the next step and its deadline.
- **Status only moves forward** (applied → assessment → interview → offer, or rejected). A late "thanks for applying" never undoes an interview.
- **It stays current by itself:** "days since last contact", the counts and the highlights are Excel formulas, so the file is still right when you open it next week.
- **Re-runs are cheap:** only new emails are processed. Running it twice changes nothing.

## How it works

```mermaid
flowchart LR
    A[Gmail<br/>read-only] -->|fetch| B[All emails]
    B -->|filter<br/>rules, free| C[Job emails]
    C -->|extract<br/>LLM| D[One record<br/>per email]
    D -->|match + merge| E[(SQLite<br/>one row per<br/>application)]
    E -->|export| F[Spreadsheet<br/>.xlsx]
```

| Step | What happens | Why this way |
|---|---|---|
| **Fetch** | Downloads emails since a date with the Gmail API (read-only access). | Resumable: an interrupted download continues where it stopped. |
| **Filter** | Cheap rules keep job emails: sender is a recruiting system, recruiter words, application keywords in 7 languages; job alerts are excluded. | Runs before the paid LLM step. Tuned to **miss nothing**: a missed email is lost forever, a false alarm only costs one LLM call. |
| **Extract** | An LLM reads each job email and returns structured data: type (confirmation, assessment, interview, offer, rejection, other), company, role, job ID, next step, deadline. The answer is validated against a strict schema. | The LLM only does what rules can't: reading free text. Dates, senders and threads come from Gmail, never from the LLM: every extra field it fills is another chance to be wrong. |
| **Match** | Decides which application an email belongs to: same Gmail thread → same job ID → same company and role (compared loosely: case, plurals, "(m/f/d)", "Blue Fox" = "Blue Fox Media House"). | A confirmation after a rejection starts a **new** row: you applied again. Different job IDs never merge, even if the titles are similar. |
| **Merge** | Updates the application: status only moves forward, missing details are filled in, the newest email sets the next step. Your own reply ("I've submitted the form") clears the next step. | Each rule is a small pure function with unit tests. |
| **Export** | Writes a formatted Excel file with charts, in one of three colour themes. | An `.xlsx` opens anywhere: Excel, Google Sheets, LibreOffice, Numbers. |

Everything is stored in a local SQLite file, which remembers which emails were already processed.

## Try it in 30 seconds (no Gmail nor API key)

```bash
git clone https://github.com/MarkelBene/job-application-tracker.git
cd job-application-tracker
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .
job-tracker demo                   # writes data/demo.xlsx from made-up applications
```

## Set it up with your own inbox

You need **Python 3.10+**, a **Gmail** account, and an **LLM**: an Anthropic API key, any OpenAI-compatible API, or a free local model with Ollama.

### 1. Install

Steps as in *Try it* above (clone, virtual environment, `pip install -e .`), then:

```bash
cp .env.example .env               # Windows: copy .env.example .env
```

### 2. Let the tool read your Gmail (once, about 10 minutes)

Google only lets apps read Gmail through a "client" you create in Google Cloud. It's free, and the client only ever gets **read-only** access to **your own** account.

1. Go to the [Google Cloud console](https://console.cloud.google.com/) and create a project (any name).
2. Open **APIs & Services → Library**, search for **Gmail API** and click **Enable**.
3. Open **Google Auth Platform** (called *OAuth consent screen* in older versions of the console) and fill in the basics: an app name, choose **External**, and your email. Then add **your own Gmail address as a test user**.
4. Open **Clients** (or **Credentials**) → **Create client** → application type **Desktop app**. Download the JSON file, rename it to `credentials.json` and put it in the project folder.
5. Run:
   ```bash
   job-tracker peek
   ```
   A browser opens. Log in, and when Google says the app isn't verified, click **Continue**: it's your own app. The tool saves a `token.json` so you don't log in again. `peek` then lists your 20 most recent emails, which shows that the connection works.

`credentials.json`, `token.json` and `.env` are in `.gitignore`: they never leave your computer.

### 3. Choose the LLM

Edit `.env`:

```bash
# Claude (default): get a key at https://platform.claude.com
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your-key-here

# Or fully local and free, with Ollama (nothing leaves your machine):
# LLM_PROVIDER=openai_compatible
# LLM_MODEL=<a model you pulled, e.g. a small instruct model>
# LLM_BASE_URL=http://localhost:11434/v1
```

Also set:

```bash
SINCE_DATE=2026-09-01              # read emails from this date on
MY_EMAIL=you@gmail.com             # so your own replies are recognised
```

### 4. Run it

```bash
job-tracker run
```

That fetches, filters, extracts, builds and exports. Open **`data/applications.xlsx`**. Run the same command whenever you want an update: only new emails are processed.

<details>
<summary>The individual steps, if you want to run them one by one</summary>

| Command | Reads | Writes |
|---|---|---|
| `job-tracker fetch` | Gmail | `data/emails.jsonl` |
| `job-tracker filter` | `data/emails.jsonl` | `data/job_emails.jsonl` |
| `job-tracker extract` | `data/job_emails.jsonl` | `data/extractions.jsonl` |
| `job-tracker build` | the two files above | `data/tracker.db` |
| `job-tracker export --theme lavender` | `data/tracker.db` | `data/applications.xlsx` |

`build --fresh` rebuilds the database from scratch, e.g. after changing a matching rule. Themes: `lavender` (default), `blush`, `navy`.
</details>

<details>
<summary>Troubleshooting</summary>

- **`invalid_grant` or a login error after about a week:** Google expires logins of apps in *testing* mode after 7 days. Delete `token.json` and run `job-tracker peek` to log in again.
- **"Can't write data/applications.xlsx":** the file is open in Excel. Close it and run again.
- **Some emails were skipped during `extract`:** run it again; it only retries the missing ones.
</details>

## Privacy

- Gmail access is **read-only**, and only to your own account.
- Your emails, the database and the spreadsheet stay in the `data/` folder on your computer, which is excluded from git.
- The only thing that leaves your computer is the text of **job-related** emails, sent to the LLM you choose so it can read them. With Ollama, nothing leaves your machine at all.

## How well it works

Measured on my own inbox, which I labelled by hand, and on a public test set of made-up emails. My inbox stays private, and one inbox is a small sample: treat these numbers as a sanity check, not a benchmark.

| Step | Measured on | Result |
|---|---|---|
| Filter | my real emails, hand-labelled | **~97% recall** (job emails kept), **~94% precision**. The false alarms are university admissions emails, left in on purpose: the LLM step is told to mark them as not job-related. |
| Extract: email type | my real job emails | **~98%** correct. The few misses are one company's "track your application" emails. |
| Extract: all fields | 22 made-up test emails covering every case (`tests/fixtures`) | **100%** on every field with Claude Haiku. Run it yourself: `job-tracker evaluate`. |
| Match + merge | my real job emails | Every multi-email case I checked by hand was grouped right: one company's five emails became one row, a re-application became two rows, a thread mixing two roles was split. Known miss: a company written with digits in one email and in words in another (think "7Seas" vs "Seven Seas") stays as two rows. |

To avoid overfitting, I didn't tune the prompt on my real emails. Labels were only corrected when the email itself proved them wrong.

**Tests:** 213 unit and integration tests run on every push (GitHub Actions, Python 3.10 and 3.13).

## Decisions and lessons

- **Real data finds what unit tests don't.** After every change I rebuilt from my real inbox and compared the result with the previous build. That caught two bugs that all tests passed: an unrelated confirmation joining an older application through a weak "same company" match, and a deadline being copied from one task to the next.
- **Prefer a rule you can explain to a threshold you tuned.** To keep a deadline through reminders, I first compared the wording of tasks. That needed a threshold tuned on two examples, so I replaced it with a rule about time: *a reminder arrives before its deadline*.
- **The inbox doesn't see everything.** A test you complete on a website sends no email. The tool handles what it can (your replies clear a task, passed deadlines are greyed), and the rest is on the list below.

## Possible Future Steps

1. **"Probably ghosted" status:** after N days of silence (based on your own median reply time), mark an application as likely closed, so the pipeline reflects reality.
2. **A manual "done" mark** for things that happen outside email, kept across rebuilds.
3. **Runs on a schedule, output to Google Sheets,** so the tracker is on your phone without opening a terminal.
4. **Interview invites → calendar events.**
5. **Outlook / IMAP support,** and company aliases for names that rules can't match.

## Project structure

```
src/job_application_tracker/
├── cli.py            # the job-tracker command
├── config.py         # settings from .env
├── gmail_client.py   # fetch (read-only Gmail API, rate-limit retries)
├── parsing.py        # email bodies from MIME parts
├── filters.py        # rule-based job-email filter
├── llm.py            # LLM backends: Anthropic, any OpenAI-compatible API, Ollama
├── extraction.py     # prompt + validated structured output
├── models.py         # data model: EmailExtraction, Application, Status
├── matching.py       # which application does an email belong to?
├── merging.py        # how an email changes an application
├── storage.py        # SQLite
├── pipeline.py       # match → merge → save, for every new email
├── export.py         # the spreadsheet: dashboard, charts, themes
├── evaluation.py     # accuracy scoring
└── demo.py           # made-up data for `job-tracker demo`
tests/                # pytest, one file per module + fixtures
```

## Development

```bash
pip install -e ".[dev]"
pytest                 # 213 tests, no Gmail or API key needed
ruff check . && ruff format --check .
```

## License

MIT. See [LICENSE](LICENSE).
