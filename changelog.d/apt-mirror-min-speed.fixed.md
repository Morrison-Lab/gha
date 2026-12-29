- `scripts/pick-apt-mirror.sh` keeps the first Ubuntu mirror only when it gives at least 5 MB/s, up from 0.5 MB/s.
  Below that it measures the other mirrors and puts the fastest first.
  [Two builds kept a mirror measured at 0.6 and 1.3 MB/s](https://github.com/Morrison-Lab/gha/issues/3192), and then spent minutes on an install that takes seconds.
