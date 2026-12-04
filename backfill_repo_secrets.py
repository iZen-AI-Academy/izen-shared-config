#!/usr/bin/env python3
"""One-time backfill: push MOODLE_URL/MOODLE_TOKEN onto existing private
student repos that predate the per-repo-secret fix in provision_repos.py.

These repos were created while relying on the org-level MOODLE_URL/
MOODLE_TOKEN secrets, which (on GitHub's Free plan) are never actually passed
to private repos -- so their Moodle sync step has been silently failing.
This script finds every repo matching a known private-assignment prefix and
sets the same repo-level secrets provision_repos.py sets for new repos.

Usage:
    python backfill_repo_secrets.py [--dry-run]

Requires the same env vars as provision_repos.py: PROVISION_PAT, MOODLE_URL,
MOODLE_TOKEN.
"""
import argparse
import os
import sys

from github import Auth, Github

from provision_repos import ASSIGNMENT_CONFIG, ORG, set_private_repo_secrets

# Legacy prefixes that may still exist on older student repos even if renamed in
# assignment_config.json (e.g. fm5-pandas-* alongside fm4-pandas-*).
LEGACY_PRIVATE_PREFIXES = (
    "fm5-pandas-",
)


def private_repo_prefixes() -> tuple[str, ...]:
    """Build the private student-repo prefix list dynamically from assignment_config.json."""
    prefixes = {f"{cfg['prefix']}-" for cfg in ASSIGNMENT_CONFIG.values() if cfg.get("private")}
    prefixes.update(LEGACY_PRIVATE_PREFIXES)
    return tuple(sorted(prefixes))


def assignment_code_for_repo(repo_name: str) -> str | None:
    """Resolve a student repo name back to its assignment code when unambiguous."""
    for code, cfg in ASSIGNMENT_CONFIG.items():
        if repo_name.startswith(f"{cfg['prefix']}-"):
            return code
    return None


def find_private_assignment_repos(gh: Github) -> list[str]:
    """Find private student repos matching a known assignment prefix.

    Template repos are excluded even though some share the same prefix as
    their student repos (e.g. mle-m2b-regression-gda-template) -- they're
    never a student's actual submission and don't need grading secrets.
    """
    prefixes = private_repo_prefixes()
    org = gh.get_organization(ORG)
    names = []
    for repo in org.get_repos():
        if (repo.private and not repo.is_template
                and not repo.name.endswith(("-template", "_template"))
                and repo.name.startswith(prefixes)):
            names.append(repo.name)
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    token = os.environ.get("PROVISION_PAT")
    if not token:
        sys.exit("PROVISION_PAT env var is required")
    if not args.dry_run and not (os.environ.get("MOODLE_URL") and os.environ.get("MOODLE_TOKEN")):
        sys.exit("MOODLE_URL and MOODLE_TOKEN env vars are required (unless --dry-run)")

    gh = Github(auth=Auth.Token(token))
    repo_names = find_private_assignment_repos(gh)
    print(f"found {len(repo_names)} private assignment repos")

    for repo_name in repo_names:
        code = assignment_code_for_repo(repo_name)
        if args.dry_run:
            print(f"[dry-run] would set repo secrets on {repo_name} (code={code or 'legacy'})")
            continue
        set_private_repo_secrets(token, repo_name, code)

    print(f"\ndone: {len(repo_names)} repos processed")


if __name__ == "__main__":
    main()
