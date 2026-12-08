# Deploying KE Bill Checker

The app is one Docker container on a Hugging Face Space. The code is also published on GitHub.
Replace `<GITHUB_USER>`, `<HF_USER>` and `<SPACE_NAME>` with your own values.

## 1. Run with Docker on your own PC

Start Docker Desktop first.

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 ke-bill-checker
```

Open http://localhost:7860/health. Stop the container with Ctrl+C.

## 2. Create the Hugging Face Space (once)

1. On huggingface.co choose **New Space**.
2. SDK: **Docker**, template: **Blank**.
3. Hardware: **CPU basic** (free). Visibility: **Public**.

The Space reads its settings (SDK, port 7860) from the block at the top of `README.md`.

## 3. Add the two remotes (once)

Create an empty repository on GitHub (no README, licence or .gitignore), then:

```powershell
git remote add origin https://github.com/<GITHUB_USER>/ke-bill-checker.git
git remote add space https://huggingface.co/spaces/<HF_USER>/<SPACE_NAME>
git remote -v
```

- `origin` = GitHub (code and CI)
- `space` = Hugging Face (the running app)

## 4. Push `main` only

Name the branch in every push. Never use `git push --all` or `--mirror`.

```powershell
git push -u origin main
```

Wait for both CI jobs ("tests" and "docker") to be green on GitHub, then:

```powershell
git push --force space main     # first push only
```

The first push needs `--force` because Hugging Face creates a starter commit in a new Space, which your
history does not contain. Later pushes are plain `git push space main`. Never force-push to `origin`.

Git asks for a password when pushing to Hugging Face: use an access token with write permission, created in
your Hugging Face settings. Do not put the token in the remote address or in any file.

## 5. Check the result

- The Space shows **Running**.
- `https://<HF_USER>-<SPACE_NAME>.hf.space/health` returns `{"status":"ok","version":"0.2.0"}`.
  The Space's "Embed this Space" menu shows the exact direct address.
- The home page loads and accepts a test file (use a synthetic bill, not a real one).
- In `README.md`, replace `LIVE_LINK_HERE` and `CI_BADGE_HERE`, and change the F1 status to "deployed".
  CI badge:
  `![CI](https://github.com/<GITHUB_USER>/ke-bill-checker/actions/workflows/ci.yml/badge.svg)`

## 6. Secrets

F1 needs none. From F2, add `GEMINI_API_KEY` and `ANTHROPIC_API_KEY` under the Space's
**Settings → Variables and secrets**, as **secrets** (not variables). Never put a key in git, the
Dockerfile or the CI file.

## 7. Logs

Open **Logs** on the Space page:

- **Build**: output of `docker build`. Look here if the Space never reaches Running.
- **Container**: output of the running app, including one line per request.

## 8. Sleeping and cold start

A free Space goes to sleep after a period without visitors. The next visit wakes it, which takes a while.
Open the app a few minutes before a demo. The disk is not persistent: anything written inside the container
is lost on restart.

## 9. Rollback

Undo a bad change with a new commit, then push it:

```powershell
git revert <commit>             # for a merge commit: git revert -m 1 <commit>
git push origin main
git push space main
```
