# What is public, what is private

This repository is **public**. That means anyone can see:

- all code, all history (including deleted files) and every workflow file
- **every log line** of every run, and the values typed into "Run workflow" boxes
- artifacts and caches (treat them as downloadable by anyone)

They can NOT see your GitHub **Secrets** (keys, tokens, cookies), and workflows started from other
people's copies never receive your secrets. Only people with write access to this repo can start a run.

## Rules this code follows
1. Nothing private is committed. Progress, audio and your links are kept in a private Drive folder.
2. Logs show only progress ("part 3/12 done"). Never links, titles, scripts, file names or raw errors.
   Errors are reduced to a category such as `bot-check` or `quota`.
3. Secret values, your video link and the uploaded video id are masked in logs automatically.
4. Keys are sent in request headers, never inside web addresses, so error messages cannot leak them.
5. The cookie file is created at run start with owner-only permission and deleted at the end
   (also by a final workflow step that always runs). It is never uploaded as an artifact.
6. No artifacts, no caches of private data. The only cache is the pip package cache.
7. The workflow has the least permissions it needs and uses actions pinned to exact versions.
8. Uploads go out as private first.

## Your checklist
- Turn on **two-factor login** for your GitHub account.
- Settings > Code security: enable **secret scanning** and **push protection**.
- Settings > Actions > General: set fork pull request workflows to **require approval**; keep
  "Workflow permissions" on read-only.
- Do not add triggers like `pull_request_target` or `issue_comment` to workflows.
- **Unlisted or private source videos:** the "source_url" box is public. Leave it empty and put the
  link in the `NEXT_JOB_URL` secret instead.
- Never paste keys, tokens or cookies into a chat, an issue, a screenshot or a file in this repo.
- If a secret ever leaks, replace it (new key / new token) right away. Deleting the file is not enough.
- Do not add other people as collaborators with write access: they could read your secrets by
  changing a workflow.
- Be careful before adding any new third-party GitHub Action: it would run with access to your secrets.
