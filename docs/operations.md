# Operations

Commands run in the Family Campus folder; the scripts use `my-family/` (or the folder
given to them). Commands with `$FC_…` use my-family's `deploy.env`:
`set -a; . my-family/deploy.env; set +a`.

## The Docker image

my-family runs as one Docker image: it contains the server and `VERSION` of
Family Campus and the site built from Family Campus and my-family; the URL
path is built in. `tools/campus-image.sh` builds it locally (Docker needed):

```bash
tools/campus-image.sh --dev   # test build of the working trees → $FC_IMAGE:dev
tools/campus-image.sh         # release build → $FC_IMAGE:<version>-<content date> and :latest
```

One version (ADR-0018): a release image is tagged with the Family Campus
version and the date of my-family's content, e.g. `1.0.0-2026.11.22`. A
release build refuses a Family Campus checkout that is not clean or not at
`FC_APP_VERSION`, and – if my-family is its own git repository – uncommitted
changes in my-family. Labels record what it was built from:
`family-campus.app-version`, `family-campus.content-date` and
`family-campus.commit` (my-family). Test images say "test version" in the
footer and are never tagged `latest`.

The container runs as an unprivileged user with a read-only root file
system; all data is in the volume at `/data`.

## Getting the image onto the server

The server does not need to reach the registry: the image is pushed to the
registry (see Releases) and copied from the build machine to the server as a
file, both tags at once:

```bash
docker save $FC_IMAGE:<version>-<date> $FC_IMAGE:latest | gzip | \
  ssh $FC_HOST "gunzip | sudo docker load"
```

The registry login (`docker login <registry>`) is only needed on the build
machine. If your server can reach the registry, `sudo docker pull $FC_IMAGE:latest`
on the server works as well.

## First start on a server

Copy the image to the server first (see above).

```bash
sudo docker volume create $FC_VOLUME
# logins: from your machine straight into the volume (the file is stored nowhere else)
ssh $FC_HOST "sudo docker run --rm -i --user root -v $FC_VOLUME:/data --entrypoint sh $FC_IMAGE \
  -c 'cat > /data/campus.env && chown campus:campus /data/campus.env && chmod 600 /data/campus.env'" < data/campus.env
```

## Start and update

```bash
# after copying the image to the server (see above):
sudo docker stop $FC_CONTAINER 2>/dev/null   # lets running requests finish and closes the database
sudo docker rm $FC_CONTAINER 2>/dev/null
sudo docker run -d --name $FC_CONTAINER --restart unless-stopped \
  --read-only --tmpfs /tmp -v $FC_VOLUME:/data -p $FC_PORT:8080 $FC_IMAGE:latest
sudo docker image prune -f
```

The volume keeps logins and progress across updates. With Claude Code,
`/fc-deploy <tag>` (e.g. `1.0.0-2026.11.22`) runs the checks (git, image labels),
the copy to the server, these commands and the verification (health, row counts, public endpoints).

## Reverse proxy

Point the public address (e.g. `https://example.org/campus/`) to
`$FC_PORT` and set `X-Forwarded-Proto: https`, so that the session cookie is
`Secure`. The site works whether or not the proxy strips the prefix.

## Logins and passwords

Edit the local `data/campus.env` and write it into the volume as in the first
start, then restart the container. At start the server creates new people,
updates roles and applies changed passwords; sessions of a person whose
password changed are ended. `/fc-deploy` compares checksums of the local and
the server's file (never the content) and offers to apply them.

## Reported questions

Learners report questions with 🚩 (ADR-0019); parents see them on the progress
page. To process them on the development machine:

```bash
tools/campus-feedback.sh     # read-only: docker exec into $FC_CONTAINER on $FC_HOST → my-family/feedback.json
```

`/fc-feedback` fetches, analyses and fixes them and marks each one as handled in
`feedback.json`. The build writes the handled reports into `build.json`; when that
release is installed, their flags end (ADR-0019). Reports not handled yet – also
those made after the last fetch – stay flagged, so a release can be made at any time.

## Backup

```bash
sudo docker run --rm -v $FC_VOLUME:/data -v "$PWD:/backup" --user root --entrypoint sh $FC_IMAGE \
  -c 'python3 -c "import sqlite3; sqlite3.connect(\"/data/campus.sqlite\").backup(sqlite3.connect(\"/backup/campus-$(date +%F).sqlite\"))"'
```

Back up `campus.env` separately if needed.

## Moving to a new volume

A volume cannot be renamed. Set `FC_MIGRATE_FROM_VOLUME` and
`FC_MIGRATE_FROM_CONTAINER` in `deploy.env`; `/fc-deploy` then stops the old
container, copies the old volume (mounted read-only) into `FC_VOLUME`,
compares checksums, starts the new container and keeps the old volume as a
backup. Remove the two lines afterwards.

## Releases

my-family has no version of its own (ADR-0018). A tile that was improved gets
`updated` and a short `note` in `tiles.json` (new tiles have their `date`) –
that is what learners see in "What's new?". Then:

```bash
tools/campus-build.sh                 # build and checks
# only if my-family/ is its own git repository:
git -C my-family add -A && git -C my-family commit -m "New tiles: …" && git -C my-family push
tools/campus-image.sh                 # → $FC_IMAGE:<version>-<date> and :latest
docker push $FC_IMAGE:<version>-<date> && docker push $FC_IMAGE:latest
```

After an update of Family Campus (`git pull`) set `FC_APP_VERSION` in
`deploy.env` to its new `VERSION`; its notes for learners come with it.

**Changes in both at once** (a fix in Family Campus and new content in
my-family): Family Campus gets a new version **first** – the image needs both
committed, and Family Campus on its tag. Order: version files (`VERSION`,
`CHANGELOG.md`, `release-notes.json`) and `FC_APP_VERSION` in `deploy.env` →
publish check, commit, tag and push Family Campus → commit and push my-family →
`campus-image.sh` → push the image → install. The skill `fc-release` prepares the
files and hands over (or, with `--run`, carries out) exactly this order.

## Releasing Family Campus

Family Campus has the only version: `VERSION`, `CHANGELOG.md` (for
developers) and `release-notes.json` (for learners, at least `en` and `de`).
For a release:

1. Set the new version and today's date in `VERSION`; in `CHANGELOG.md` turn
   "Unreleased" into `## <version> – <date>`; in `release-notes.json` move the
   notes of `"unreleased"` into a new first entry of `"versions"`.
2. Run the checks:

   ```bash
   tools/publish_check.sh --release --deny <file>
   ```

   It checks every file that would be committed against a list of private
   words kept **outside** the repository (names, domains, servers of your
   family), looks for secrets and databases, checks LICENSE, README,
   changelog and release notes, builds the example family, runs the i18n
   check and the self test. `--release` also refuses entries left under
   "Unreleased". Between two versions run it without `--release` before
   every push: the same checks, but changes recorded under "Unreleased" may
   be pushed.
3. Commit, tag and push, then create the GitHub release with the notes of
   this version from `CHANGELOG.md` (here for 1.0.0):

   ```bash
   V=1.0.0
   git add -A && git commit -m "Family Campus $V"
   git tag -a v$V -m "Family Campus $V"
   git push && git push origin v$V
   awk -v v="$V" '$0 ~ "^## " v " " {f=1; next} /^## /{f=0} f' CHANGELOG.md \
     | gh release create v$V --verify-tag --title "Family Campus $V" --notes-file -
   gh release view v$V --web     # look at it
   ```

Each my-family moves to the new version by changing `FC_APP_VERSION` in its
`deploy.env` (see "Releases" above).

## Checks

- `GET /healthz` → `ok`
- `docker logs $FC_CONTAINER` → `Family Campus <version> on :8080`,
  `user created: …`, `password changed: …`
