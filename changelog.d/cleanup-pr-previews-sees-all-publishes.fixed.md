- In `cleanup-pr-previews.yml`, look for a successful publish in each publish workflow's own runs,
  instead of the base branch's last 100 push runs of every workflow.
  In a repository with many workflows those 100 runs covered only a few pushes,
  so previews of merged pull requests were kept although the site had been published since
  ([rme run 51693911787](https://github.com/Morrison-Lab/rme/actions/runs/51693911787) removed 15 previews and kept 88).
  When the runs can't be listed, the previews are kept, with a warning.
