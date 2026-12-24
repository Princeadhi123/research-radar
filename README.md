# Research Radar

A self-hosted website that reads the week's new AI papers for you. Every week it picks the **top 3 in general AI** and the **top 3 in AI for education**, explains them in plain words, tests what they claim with small programs, and tries the questions they leave open. It does all of this by itself.

### [Explore the results (interactive)](https://princeadhi123.github.io/research-radar/) · [Open the live site](https://195.148.75.113/)

The live site needs a password. The interactive page is open to everyone.

> **Read this first:** an AI picks the papers, writes the tests and explains the results. The tests are small and mostly simulated, so "supported" is not proof and "not supported" does not mean a paper is wrong. Read a paper before you cite it.

**Contents:** [What it does](#what-it-does-every-week) · [Results](#results) · [Screenshots](#screenshots) · [Features](#features) · [Quick start](#quick-start) · [Sources](#where-the-papers-come-from) · [How papers are picked](#how-papers-are-picked) · [Checks](#what-keeps-it-honest) · [Settings](#settings) · [Server](#run-it-on-a-server) · [Results page](#refresh-the-results-page) · [Tests](#tests)

## What it does every week

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/steps-dark.svg">
  <img src="docs/steps-light.svg" alt="The five steps of a week: find, read, test, look for gaps, try">
</picture>

- **It starts by itself** every Tuesday at 05:00 UTC, for the week from Monday to Sunday before. arXiv shows weekend papers on Tuesday morning at the earliest
- **Two AI models do the work:** Claude Sonnet 5.5 judges, reads and looks for gaps. Claude Opus 5.5 writes the programs. Both run on Snowflake Cortex and can be changed in the settings
- **You only open the site.** Papers appear first, and the rest fills in as the work gets done

## Results

<a href="https://princeadhi123.github.io/research-radar/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/results-dark.svg">
    <img src="docs/results-light.svg" alt="The 11 claims tested in week 51 of 2026: 3 supported, 7 partly supported, 1 not supported">
  </picture>
</a>

Week 51 of 2026, papers from 14 to 20 December. 9,137 papers came in, 30 were finalists and 6 were picked:

| | Supported | Partly supported | Not supported | Could not tell |
|---|---|---|---|---|
| General AI, top 3 | 3 | | | |
| AI in education, top 3 | | 3 | | |
| Five more papers | | 4 | 1 | |
| **All 11 papers** | **3** | **7** | **1** | |
| Eight new studies | 4 | 3 | | 1 |

- **Supported** means that our test agrees with the whole claim. **Partly supported** means that some parts came out and others did not. The page shows which ones.
- **The five more papers** were picked first. They lost their place when more sources were searched, but keep their results.
- **The new studies** are first small tries at questions that the top 6 leave open. Each has its code, its result and a paper draft.

## Screenshots

| This week | One paper |
|---|---|
| ![The six top papers of the week with their results](docs/week.jpg) | ![A paper explained in plain words](docs/paper.jpg) |

| Gaps to publish | How it runs |
|---|---|
| ![Open questions, each with a study plan and a first result](docs/gaps.jpg) | ![Every paper of the week as a small square, with the six picks circled](docs/how-it-runs.jpg) |

## Features

- **Thirteen sources** searched in full, with copies of one paper merged
- **A jury that looks at every title**, and compares the finalists on their full text
- **Plain words first**, with charts of each paper's own numbers and the expert details one click away
- **Real tests:** a program with a pass rule set before its result, run several times in a sealed container
- **Gaps to publish:** open questions with a study plan, a first small study and a paper draft
- **How it runs:** a page that shows every step and every part of the machine
- **Light and dark mode**, on computers and phones
- **Looks after itself on a server:** weekly runs, nightly backups, security updates and a certificate that renews itself. After an outage it tries again, and the front page says when something is wrong

## Quick start

You need Python 3.12 or newer, and Docker for the tests that the AI writes.

```bash
git clone https://github.com/Princeadhi123/research-radar.git
cd research-radar
pip install -r requirements.txt
python -m radar.cli serve
```

Then open **http://localhost:8765**. The site is empty until the first week has run. To see finished results now, open the [interactive page](https://princeadhi123.github.io/research-radar/).

### Run your first week

1. Copy `.env.example` to `.env` and fill in `SNOWFLAKE_ACCOUNT_URL` and `SNOWFLAKE_TOKEN`. The comments in the file say where to find both.
2. Build the sealed container. This downloads Python and its science libraries, about 2 GB.

   ```bash
   docker build -t radar-sandbox -f deploy/sandbox.Dockerfile deploy
   ```

3. Run the last complete week, from finding papers to paper drafts:

   ```bash
   python -m radar.cli run
   ```

**The AI is billed to your Snowflake account.** `run` ends with the number of tokens it used. Picking the papers alone took 2.3 million input tokens in week 51.

Without Snowflake, papers are still found and simple word rules pick them, but the writing steps wait. `RADAR_LLM_PROVIDER=claude-cli` uses the `claude` command on your computer instead, which counts against your Claude plan.

### Commands

| Command | What it does |
|---|---|
| `python -m radar.cli run` | Does a whole week |
| `python -m radar.cli status` | Shows what is done, what waits, and why |
| `python -m radar.cli retry` | Tries failed jobs again |
| `python -m radar.cli repick --week 2026-W51` | Searches and picks a week again. Papers that lose their place keep their page |
| `python -m radar.cli explain` | Writes the explanation for results that have none |
| `python -m radar.cli export` | Writes the whole site to `dist/` as plain files for any static host |
| `python -m radar.cli page` | Refreshes the public results page in `docs/` |

A person or a Claude session can also do a week by hand: `python -m radar.cli discover`, fill `content/<week>/` as [docs/WORKER_BRIEF.md](docs/WORKER_BRIEF.md) says, then `python -m radar.cli import <week> --author "..."`. The five extra papers and one of the top 6 of week 51 were made this way. They pass the same checks.

## Where the papers come from

| Source | What it adds |
|---|---|
| arXiv | Every new AI preprint, and education papers from all its fields |
| OpenAlex | A very wide index. Half of its papers are in no other source here |
| Crossref | Journals and conferences of nearly every publisher, SSRN, EdArXiv, PsyArXiv, Research Square |
| Europe PMC | PubMed, medRxiv, bioRxiv |
| ERIC | The education research database of the US government |
| DOAJ, HAL, Zenodo | Open-access journals, the French archive, open uploads |
| OpenAIRE, DataCite | University archives across Europe; reports, theses and preprints of institutes |
| ACL Anthology | Conferences on language technology |
| Hugging Face, Hacker News | What people vote for and discuss |

- **A source that is down** is left out for that week, and the site says so. Only arXiv is a must: if it is down, or sends only part of its list, the search is tried again later.
- **OpenAlex** lets each internet address read 1,000 pages a day, and a week takes about 350. On a shared network that can run out. A free key in `OPENALEX_API_KEY` gives ten times as much.
- **Not included:** Semantic Scholar (needs a key they hand out on request), CORE (cannot search by date), DBLP (blocks programs), OpenReview (closed to programs without an account), Google Scholar, Scopus and Web of Science (no free way in for programs).

## How papers are picked

1. The AI looks at **every title** twice, in different company, and keeps the promising ones. The most voted, the most discussed and the best by word rules join them.
2. It grades their abstracts, and the best 36 three times:

   | Matters to many people | Evidence | Can be rebuilt on one computer | Says something new |
   |---|---|---|---|
   | 35 points | 30 | 20 | 15 |

3. The best fourteen **whose full text can be read** are compared with each other five times, in different orders. The average place decides.

Votes and journal names earn no points, so a paper that nobody has noticed can win. Papers behind a paywall can be listed but not picked, because nobody here can check them. A paper that was picked in one week is not picked again in another. The choice is one model's judgement, not a fact. The site shows what the jury said about each pick, and what held the runners-up back.

## What keeps it honest

- **Numbers are looked up in the paper.** A chart or key number that is not there is not shown, and a sentence gets a warning.
- **The pass rule comes before the result,** and the site shows whatever came out, with the code.
- **One run can be a fluke.** Every test runs again with three other random starts, and five more if the results differ. The result that most runs reach is shown. In week 51 this corrected one result. The papers tested by hand that week ran 3 to 11 times.
- **Every explanation is checked** sentence by sentence against the program and its numbers. This changed 17 of 21 texts in week 51, and one of them had been plainly wrong.
- **Every gap is searched twice** for studies that already have the answer. The second search corrected 4 of the first 12.
- **Numbers and references in a draft** must come from the study or a real search. Any that do not are listed at the top.

These checks catch most invented numbers, not all. In our trial, a chart with three made-up values got through about 1 time in 200, and a single made-up decimal about 1 time in 7. No check here can catch a wrong interpretation.

## Settings

All settings are in `.env`, which git ignores. [.env.example](.env.example) explains each one. The main options:

| Setting | Default | Meaning |
|---|---|---|
| `SNOWFLAKE_ACCOUNT_URL`, `SNOWFLAKE_TOKEN` | empty | The Snowflake account that runs the AI |
| `SNOWFLAKE_MODEL` | `claude-sonnet-5-5` | Judges, reads and looks for gaps |
| `SNOWFLAKE_CODE_MODEL` | `claude-opus-5-5` | Writes the programs and explains their results |
| `RADAR_SCHEDULE_UTC` | `TUE 05:00` | When the weekly run starts |
| `OPENALEX_API_KEY` | empty | A free key for more OpenAlex pages a day |
| `RADAR_TOP_N` | `3` | How many papers to pick in each field |
| `RADAR_DATABASE_URL` | empty | Postgres for many workers. Empty means a local file |

If your account may not use Snowflake's REST address for models, Research Radar notices and asks the same models through SQL (`AI_COMPLETE`).

## Run it on a server

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/server-dark.svg">
  <img src="docs/server-light.svg" alt="The parts on the server: front door, website, clock, readers, memory and job list, backup, builders and sealed box. Outside: you, 13 sources and the AI models">
</picture>

You need an Ubuntu 24.04 machine with 4 cores, 8 GB of memory and a public address, and the key file you log in with. Open only ports 22, 80 and 443. On your own computer, in Git Bash and from the project folder:

```bash
python -m radar.cli password            # choose the password of the site; only a scrambled copy is saved
bash deploy/send.sh ADDRESS KEYFILE     # sends the program, your settings and the finished weeks, and starts everything
```

The second line also updates the server later. It keeps the passwords, the certificate and the data. Do not run the week on your own computer as well, or Snowflake is paid twice.

### A trusted certificate

The first certificate is made on the server itself, so browsers show a warning. Run this once on the server to get a trusted one from Let's Encrypt, also for a plain IP address. It renews itself.

```bash
bash deploy/certificate.sh ADDRESS
```

With it you accept their [terms](https://letsencrypt.org/repository/), and the address of your server appears in a public list of certificates. Port 80 must stay open to everyone.

### Security

- **Generated code** runs only in a container with no network, no access to your files, no privileges, and limits on memory and time. Without that container it does not run at all.
- **Text from papers** is treated as untrusted. The model that reads it has no tools, and its answer has to fit a fixed shape. Downloaded files are opened in a separate process that has limits and no keys.
- **Links from a catalogue** may only lead to the public internet, never into your own network.
- **Passwords:** ten wrong ones block an address for 15 minutes. A new password signs everyone out.
- **The website and the clock have no Snowflake key,** and the key is only ever sent to an address that ends in snowflakecomputing.com.
- **Updates:** Ubuntu's security updates every day, with a restart at 02:30 UTC when one is needed, and the container images every Sunday. Library versions stay as written in `deploy/constraints.txt`.
- **On your own computer** the site has no password and answers only that computer. Starting a run over the web is off until you set `RADAR_ADMIN_TOKEN`.

### Look after it

- `cd ~/research-radar && sudo docker compose run --rm web status` shows what is done, and `sudo docker compose logs readers builders` what happened.
- A backup goes to `~/backups` every night and stays for 14 days. `deploy/backup.sh` says how to put one back. Copy one elsewhere now and then: if the server is lost, these are too.
- A failed job is tried four times within about two hours. After that the other papers go on without it. A failed search, for papers or for gaps, gets one more try a day, for four days. A new study stops after three programs that do not work.
- If the AI account refuses, for example because its credit has ended, the jobs wait and the front page says so. They go on by themselves when it works again.

## Refresh the results page

The [interactive page](https://princeadhi123.github.io/research-radar/) is made from finished weeks and does not change by itself. To add the weeks of a server, on your own computer:

```bash
ssh -i KEYFILE ubuntu@ADDRESS "cd research-radar && sudo docker compose run --rm -T web results" > data/results.json
python -m radar.cli page --from data/results.json
```

It is served from the `gh-pages` branch. After committing the changes in `docs/`, publish them with `git subtree push --prefix docs origin gh-pages`.

## Tests

```bash
pip install pytest
python -m pytest -q          # the live container tests are skipped without Docker
python -m radar.bench        # how the job list behaves with more workers
python tests/load.py         # how many readers one server can take
```

[docs/SCALE.md](docs/SCALE.md) has the measurements: how the site serves millions of readers, and what unlimited workers would change.

## Project structure

```
radar/
  cli.py                 Every command
  sources/               Asking the sources, merging copies, reading full texts
  jury.py, ranking.py    Picking the top 3
  pipeline.py            The five steps of a week
  prompts.py             What the AI is asked
  llm/client.py          Snowflake Cortex and the other model options
  sandbox.py             Running generated code safely
  contracts.py           The checks that every answer has to pass
  queue.py, worker.py    The job list and its workers
  api.py, login.py       The website and its password
  showcase.py            The public results page
web/                     The website's pages
content/<week>/          Finished papers and studies with their code
deploy/                  Everything for a server
docs/                    Interactive results page, and how it grows
tests/
```

<details>
<summary><b>API reference</b></summary>

| Method | Endpoint | Description |
|---|---|---|
| GET | `/data/index.json` | All finished weeks |
| GET | `/data/{week}/week.json` | One week: picks, runners-up, sources and gaps |
| GET | `/data/{week}/papers/{id}.json` | One paper with its test |
| GET | `/data/{week}/gaps/{slug}.json` | One gap with its study and draft |
| GET | `/api/status` | Jobs done and waiting, the models, the next run, and whether the latest week is complete |
| POST | `/api/weeks/{week}/run` | Start a week. Needs `RADAR_ADMIN_TOKEN` |
| GET | `/api/health` | Whether the site runs (no login needed) |

With a password set, everything except the health check and the sign-in page needs a login.

</details>
