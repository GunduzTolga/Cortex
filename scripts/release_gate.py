"""Whether what `release.yml` verified may be published: its own jobs, as GitHub lists them.

    gh api "repos/OWNER/REPO/actions/runs/RUN/jobs?per_page=100" | python scripts/release_gate.py

Every Windows and Linux job must have passed. A macOS one may also have never begun: GitHub is short of those machines
and gives a job up after some twenty minutes without one ("not acquired by Runner", 26 December: one or more in most
runs of that day), its conclusion `cancelled` and no step of it run. Waited for as the others, a merged version would
not have been published and nothing would have said so. One that began and did not pass stops the release as any other.
"""
import json
import sys

# The jobs of `verify`, every one of which must be there: a system left out of the list is not one that passed.
SYSTEMS, PYTHONS = ('ubuntu-latest', 'windows-latest', 'macos-latest'), ('3.11', '3.13')


def refusals(jobs):
    """Why it may not be published, a line each; empty when it may."""
    found, why = {job.get('name'): job for job in jobs}, []
    for name in ['build'] + ['verify (%s, %s)' % (system, python) for system in SYSTEMS for python in PYTHONS]:
        job = found.get(name)
        if job is None:
            why.append(name + ': not in this run')
        elif job.get('conclusion') != 'success' and not never_began(job):
            why.append('%s: %s' % (name, job.get('conclusion') or job.get('status')))
    return why


def never_began(job):
    """A macOS job GitHub had no machine for."""
    return 'macos' in job.get('name', '') and job.get('conclusion') == 'cancelled' and not job.get('steps')


def main():
    jobs = json.load(sys.stdin)['jobs']
    why = refusals(jobs)
    for job in jobs:
        if never_began(job):
            print('%s: GitHub had no machine for it; not waited for.' % job['name'])
    if why:
        print('Not publishing:\n  ' + '\n  '.join(why), file=sys.stderr)
        return 1
    print('Every job that ran passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
