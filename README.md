# Research Radar

Once a week it finds the top 3 papers in two streams, **General AI** and **AI in education**, and for each one it:

1. explains the paper in plain words, with charts of its own numbers;
2. rebuilds the main claim as a small program, runs it, and says whether the result supports the claim;
3. looks for open questions the papers leave behind, checks them against existing work, runs a first pilot and drafts a paper.

## Open the site

```powershell
python -m radar.cli serve
```

Then go to http://localhost:8765.

## Set it up on another computer

```powershell
pip install -r requirements.txt
```

That is enough for the site and the pipeline. To run the rebuild scripts in `content/` yourself, you also need numpy, scipy, scikit-learn and torch.
One of them, 2612.11568, also needs pandas, safetensors, tokenizers and a copy of GPT-2 in the Hugging Face cache.

## Connect Snowflake

Snowflake Cortex is the model that picks, reads, writes code and finds gaps when the pipeline runs by itself. Its use is billed to that Snowflake account;
`run` and `repick` end with the number of tokens they used. Picking the papers of one week took 2.3 million input tokens when it was measured (week 51 of 2026, 9,137 papers).

1. Copy `.env.example` to `.env`.
2. Fill in `SNOWFLAKE_ACCOUNT_URL` and `SNOWFLAKE_TOKEN`. The comments in the file say where to find both. If another project on this computer already has
   them, put the path of its `.env` in `RADAR_SNOWFLAKE_ENV` instead: only the Snowflake settings are read from it, and nothing is copied.
3. Build the sealed container that generated code runs in. This downloads Python and its science libraries, and takes about 2 GB of disk space.

```powershell
docker build -t radar-sandbox -f deploy/sandbox.Dockerfile deploy
```

4. Run a week, from finding papers to paper drafts:

```powershell
python -m radar.cli run
```

`python -m radar.cli status` shows what is done, what waits, and why.

Some accounts may not use Snowflake's REST address for models. Research Radar notices and asks the same models through SQL (`AI_COMPLETE`).

Without Snowflake, papers are still found, simple word rules pick them, and the writing steps wait. `RADAR_LLM_PROVIDER=claude-cli` in `.env` uses the `claude` command on
this computer instead, which counts against your Claude plan.

## Two ways to fill a week

| | Who does the reading and rebuilding | Command |
|---|---|---|
| Automatic | The model in `.env`. Fast, and runs anywhere | `python -m radar.cli run` |
| By hand or by agent | A person or a Claude session that follows [docs/WORKER_BRIEF.md](docs/WORKER_BRIEF.md). Slower and deeper | `python -m radar.cli discover`, then fill `content/<week>/`, then `python -m radar.cli import <week> --author "..."` |

Week 51 of 2026 has both. Its first six papers were done by Claude sessions. When all sources were searched, five new papers took over places and were done
automatically on Snowflake; the five that lost theirs stay on the site under "Five more papers we rebuilt this week". Both ways go through the same checks in `radar/contracts.py`.

## Every week

A week runs from Monday to Sunday. arXiv shows weekend papers on Tuesday morning at the earliest, so the weekly run belongs on a Tuesday or later.

| Where | How |
|---|---|
| A server, in use since 23 December 2026 | It works by itself every Tuesday at 05:00 UTC, day and night without your computer. See [Put it on a server](#put-it-on-a-server) |
| This computer, with Claude, switched off since then | A scheduled task in the Claude app can do it on Tuesday mornings while the app is open. It starts Docker Desktop if needed and uses the Snowflake account; without them, the Claude session does the work itself |

Use only one of the two, or Snowflake is paid twice.

If something failed four times it stays marked as failed. `python -m radar.cli status` says why, and `python -m radar.cli retry` tries it again.

## Where papers come from

Every source below is asked for the papers of the week. Copies of one paper are merged by arXiv number, DOI and title. The site lists how many each gave.

| Source | What it adds |
|---|---|
| arXiv | Every new AI preprint, and education papers from all its fields |
| Crossref | Journals and conferences of nearly every publisher, SSRN, EdArXiv, PsyArXiv, Research Square |
| Europe PMC | PubMed, medRxiv, bioRxiv |
| ERIC | The education research database of the US government |
| DOAJ, HAL, Zenodo | Open-access journals, the French archive, open uploads |
| OpenAIRE, DataCite | University archives across Europe; reports, theses and preprints of institutes |
| ACL Anthology | Conferences on language technology |
| Hugging Face, Hacker News | What people vote for and discuss |
| OpenAlex | A very wide index, half of it papers no other source here has. We list its papers by subject to the last page. Without a key each internet address may read 1,000 pages a day, and a week takes about 350. A server has its own address; on a university network everybody shares one, so there it can run out. A free key in `OPENALEX_API_KEY` gives ten times as much |

Not included: Semantic Scholar (needs a key they hand out on request), CORE (cannot search by date), DBLP (blocks programs), OpenReview (its lists are closed to programs without an account), Google Scholar, Scopus and Web of Science (no free way
in for programs), and the lab blogs (their papers are on arXiv). A source that is down is left out for that week, and the site says so.

## How papers are picked

A jury model picks in three rounds (`radar/jury.py`):

1. It looks at **every title** twice, in different company, and keeps the promising ones. The most voted, the most discussed and the best by word rules join them.
2. It gives each of their abstracts four marks, and the best 36 get them three times: matters to many people (35 points), evidence (30), can be rebuilt on one computer (20), says something new (15).
3. The best fourteen **whose full text can be read** are compared with each other on that text, five times in different orders. The average place decides.

Votes and journal names are shown to the jury but earn no points, so a paper that nobody has noticed can win. Papers behind a paywall can be listed but not picked,
because nobody here can check them. The site shows what the jury said about each pick and what held the runners-up back. It is one model's judgement, not a fact.

`python -m radar.cli repick --week 2026-W51` searches and picks again. The papers that hold the places defend them in the final. Those that lose keep their page, but the questions they left open are no longer listed.

## Publish the site

```powershell
python -m radar.cli export
```

This writes the whole site to `dist/` as plain files that any static host or CDN can serve. See [docs/SCALE.md](docs/SCALE.md) for how it grows.

## Put it on a server

You need an Ubuntu 24.04 machine with 4 cores, 8 GB of memory and a public address, and the key file you log in with. Only ports 22, 80 and 443 should be open.
On your own computer, in Git Bash and from the project folder:

```bash
python -m radar.cli password            # choose the password of the site; only a scrambled copy is saved
deploy/send.sh ADDRESS KEYFILE          # sends the program, your Snowflake settings and the finished weeks, and starts everything
```

The same second line updates the server later: it keeps the passwords, the certificate and the data. Switch off the weekly run on your own computer
afterwards, or Snowflake is paid twice.

- The site uses HTTPS and asks for the password. The certificate is made on the server itself, so the browser shows a warning the first time.
- Ten wrong passwords block an address for 15 minutes. A new password signs everyone out.
- Every night a backup goes to `~/backups` on the server and stays there for 14 days. `deploy/backup.sh` says how to put one back.
- On the server, `cd ~/research-radar && sudo docker compose run --rm web status` shows what is done, and `sudo docker compose logs readers builders` what happened.

## What is where

| Path | What it holds |
|---|---|
| `radar/sources/` | Asking every source, merging copies, reading full texts |
| `radar/jury.py`, `radar/ranking.py` | Picking the top 3: the jury, and the word rules behind it |
| `radar/llm/client.py` | Snowflake Cortex and the other model options |
| `radar/sandbox.py` | Running generated code safely |
| `radar/queue.py`, `radar/worker.py` | The job queue and its workers |
| `radar/pipeline.py`, `radar/prompts.py` | The five steps of a week |
| `radar/api.py`, `radar/login.py`, `radar/views.py`, `web/` | The site and its password |
| `content/<week>/` | Finished analyses, rebuild code, results, studies and drafts |
| `deploy/`, `docker-compose.yml` | Running it on a server |

## Check that it works

```powershell
python -m pytest -q
```

`python -m radar.bench` measures how the queue behaves with more workers, and `python tests/load.py` how many readers one server can take.

The live sandbox tests are skipped until Docker is running and the sandbox image is built.

## What keeps it honest

- Every chart value, key number and number in a sentence is looked up in the paper's text. One that is not there goes back to the model. If a chart or key number stays unbacked it is
  not shown; a sentence gets a warning.
- Decimal numbers and arXiv references in an automatic paper draft have to come from the study design or the pilot result. Any that do not are listed at
  the top of the draft.
- References in a gap have to come out of a real search of arXiv and the journals. Once a gap is worded, both are searched again for that exact question. In week 51 this second
  look found closer work for 4 of the first 12 gaps, and they were corrected.
- A rebuild's pass or fail rule is written before its result, and the site shows whatever came out, with the code.
- One run can be a fluke. So every rebuild and pilot runs again with three other random starts, and with five more if the verdicts differ. The site shows
  the verdict that most runs reach, or "could not tell" if none does, and how often each came out. In week 51 this corrected one verdict (2612.29149).
- Every result says in everyday words which parts of the claim came out and which did not. The model writes this from the program and its numbers, and then checks its own text
  sentence by sentence. If the parts do not lead to the verdict, or a number is not in the result, the page shows the exact wording instead. In week 51 the second look changed
  17 of 21 texts, and one of them had been plainly wrong. `python -m radar.cli explain` writes the explanation for results that have none.

These checks catch most invented numbers, not all. We tried random ones on the six papers of week 51: a chart with three made-up values got through about
1 time in 200, a single made-up number with one decimal about 1 time in 7, because the same digits stood somewhere else in the paper. And no check here
can catch a wrong interpretation. So read a paper before you cite it, and a draft before you use it.

## Safety

- Text from papers is treated as untrusted. The model that reads it has no tools, and its answer has to fit a fixed shape.
- Links that come from a catalogue may only lead to the public internet, never into your own network, and downloads are limited in size.
- The Snowflake token is only ever sent to an address that ends in snowflakecomputing.com.
- Generated code runs only in a container with no network, no access to your files, no privileges, and limits on memory and time. If the container is not available the code does not run at all.
- Keys live in `.env`, which git ignores. Without `RADAR_PASSWORD_HASH` the site is open to whoever can reach it, so it only listens on your own computer unless you say otherwise. Starting a run over the web is off until you set `RADAR_ADMIN_TOKEN`.
