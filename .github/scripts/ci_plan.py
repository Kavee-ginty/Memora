"""Select CI jobs from the actual PR merge tree or the entire develop push."""

import json
import os
import subprocess

BACKEND = {"backend", "migrations", "contracts", "container"}
FULL = BACKEND | {"flutter", "flutter-build"}


def select_jobs(event, ref, base):
    if event == "push" and ref != "refs/heads/develop":
        return FULL
    if event not in {"pull_request", "push"} or not base or base == "0" * 40:
        return FULL
    # Disable rename detection so moves select checks for both paths.
    try:
        diff = subprocess.check_output(
            ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"]
        )
    except subprocess.CalledProcessError:
        return FULL

    jobs = set()
    for path in os.fsdecode(diff).split("\0"):
        if (
            not path
            or path.startswith("docs/")
            or path in {"AGENTS.md", "CONTRIBUTING.md", "README.md", "SETUP.md"}
        ):
            continue
        if path.startswith(("backend/", "content/")):
            jobs.update(BACKEND)
        elif path.startswith("mobile/"):
            jobs.add("flutter")
            if path.startswith(("mobile/android/", "mobile/pubspec.")) or (
                event == "push" and not path.startswith("mobile/test/")
            ):
                jobs.add("flutter-build")
        else:
            # Shared clients, CI, tools and unfamiliar inputs can affect both apps.
            return FULL
    return jobs


if __name__ == "__main__":
    jobs = select_jobs(
        os.environ["GITHUB_EVENT_NAME"],
        os.environ["GITHUB_REF"],
        os.environ["BASE_SHA"],
    )
    print("jobs=" + json.dumps(sorted(jobs)))
