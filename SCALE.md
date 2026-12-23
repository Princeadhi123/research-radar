# How this grows to millions, and what unlimited workers would do

There are two separate questions here. Serving millions of **readers** is easy. Doing more **research work** is the hard one.

```mermaid
flowchart LR
  S[Schedule, once a week] --> Q[(Job queue)]
  Q --> D[Find and rank]
  D --> Q
  Q --> R[Read]
  R --> Q
  Q --> B[Rebuild]
  B <--> X[Sealed container]
  B --> Q
  Q --> G[Find gaps]
  G --> Q
  Q --> P[Pilot and draft]
  P <--> X
  R & G & P & B <--> M[Snowflake Cortex]
  D & R & B & G & P --> DB[(Database)]
  DB --> W[Site as plain files]
  W --> C[CDN] --> U[Readers]
```

## Millions of readers

Every reader sees the same few pages, and they change once a week. So the site is written out as plain files (`python -m radar.cli export`) and a
CDN hands out copies. The number of readers then has almost no effect on our own machines.

Even without a CDN there is plenty of room:

| | |
|---|---|
| Measured: one server process on this laptop, with other work running | 667 requests a second, no errors, 99% answered within 142 ms |
| Needed: one million visits a week at about 8 requests each | 13 requests a second on average |
| The same in a rush hour 20 times busier than average | about 265 requests a second |

Repeat the measurement with `python tests/load.py`.

## More papers and more fields

All work is cut into small jobs in one queue. A worker takes a job, does it and takes the next. Adding workers needs no other change.

- **Nothing is done twice.** Each job has a unique name, so asking again for the same work does nothing.
- **Nothing is lost.** A worker holds a job on a five-minute lease that it keeps renewing. If it dies, another worker takes over, and the dead one can no longer write its result.
- **One bad paper does not stop the rest.** After four failed attempts it is marked as failed and its stream carries on.
- **Missing set-up is not a failure.** If the model or Docker is not available, jobs wait and pick up again later.

## If workers were unlimited

First, what more workers do to today's work. This is a week of 8 fields, each with three papers and three pilots, on the real queue.
The work itself is simulated: each step waits for the time it took on average when week 51 ran on Snowflake.

| Workers | 1 | 2 | 4 | 8 | 16 | 32 | 64 |
|---|---|---|---|---|---|---|---|
| Minutes for the week | 193 | 96 | 48 | 24 | 16 | 13 | 13 |

Up to 8 workers, twice the workers means half the time. After about 32 nothing improves. A field has to be searched, read, rebuilt, compared and
tried in that order, and that chain alone takes 12.9 minutes, three of them to search thirteen sources and let the jury judge. Repeat it with `python -m radar.bench`, which takes about a minute.

So unlimited workers should not hurry the same work. They should cover more and check harder.

What I would do with them, in this order:

1. **More fields.** Each new field is another independent chain, so reading and rebuilding a hundred fields takes about as long as two. Fetching their papers does not, see below.
2. **Several workers on the same paper.** Three separate rebuilds that agree are worth far more than one. Where they disagree, a person should look.
3. **A worker whose only job is to attack the result.** It gets the code and the claim and tries to break them before anything is published.
4. **Bigger rebuilds.** More seeds, more settings, larger models, on rented GPUs for the few papers that deserve it.
5. **Full studies in place of pilots**, for the gaps that people pick.

What more workers cannot fix:

- **arXiv asks for at most one search every three seconds.** All workers on all machines share one pace, kept in the database, and each paper is fetched once for everyone. One field needs about a minute of that lane, most of it to check that a gap is still open, so a hundred fields need more than an hour and a half however many workers there are.
- **Crossref takes about a minute and a half per field**, because it answers slowly. It is asked at most every 1.5 seconds.
- **Snowflake limits requests and tokens per account and per model.** The client slows down when told to, so extra workers would only wait. A week today needs about 130 to pick the papers and about 40 more for the rest if everything is right the first time. Picking alone reads an estimated 1.3 million tokens, because every title and hundreds of abstracts are looked at. A new field costs the same again.
- **Judgement.** Whether a gap is worth a paper, and whether a draft is true, stays with people.

## Growing step by step

| Stage | What runs | What changes |
|---|---|---|
| This laptop | One process, one database file | Nothing, this is how it is set up now |
| One server | `deploy/send.sh ADDRESS KEYFILE`; more workers with `docker compose up -d --scale readers=4` | Postgres takes over from the file. One password guards the site. Rebuild workers run apart from it |
| Many servers | The same images on any container platform | Managed Postgres. Each rebuild becomes its own locked-down job on separate machines. The exported site goes to storage behind a CDN |
| Personal feeds and accounts | Not built: there is one password for everyone | Only here does the site need to know who is reading, which brings logins, privacy duties and a per-user store |

## What has been tested and what has not

Tested here: the queue under 12 competing workers, takeover from dead workers, eight processes starting together on an empty database, three processes
sharing one arXiv pace, the full week with a stand-in model, each step with a real model, the sealed container against network, file, memory and time
abuse, and the load figure above.

Also tested with a live Snowflake account: picking the papers of week 51 from thirteen sources, and reading, rebuilding, gaps and pilots for the new picks.

Also tested on this laptop: the whole server version from `docker-compose.yml`. Week 51 moved into Postgres and every page came out the same as from the file.
Three processes shared 390 jobs on Postgres without doing one twice. Sign-in, blocking after wrong passwords, the sealed container, backup, restore and an update while running all worked.
When idle, everything together uses about 310 MB of memory.

Also tested on a real server (Ubuntu 24.04, 4 cores, 8 GB of memory, 23 December 2026): the installation from nothing in under ten minutes, both Snowflake
models, all thirteen paper sources, the sealed container, an update in about a minute, and a restart of the whole machine, after which everything came back
by itself in under two minutes.

Not tested yet: a complete new week on the server version, and more than one server.
