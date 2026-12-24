# Notes: `conductor`

## Design

- `conductor/` -- A pure-documentation top-level directory holding the Morrison-Lab "Conductor" orchestration tool scaffold (internal tooling for AI-agent workflow management).
  It contains no reusable workflows or composite actions;
  it is a repository of markdown templates (`workflow.md`, `plan.md`, `product.md`) used by agents operating in this repository to track complex implementation tracks.
  Note that `conductor/archive/*/plan.md` files hold historical tracking data for completed tracks, and their cited commit SHAs may reflect divergence from `main` due to out-of-band delivery.
