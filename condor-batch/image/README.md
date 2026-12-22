# Render images for condor-batch

`lds-ci.def` is the base image.
`build-repo-ci.sh` builds every other repository's image from `repo-ci.def`,
and its header says how to run it.

## Swapping a production image

Each production image has two copies, and a job reads one or the other,
depending on the cluster head it lands on:

| Copy | Read by | Action input |
| --- | --- | --- |
| `/cluster/home/morri313/ci/image/<name>.sif` | a job on a CSE cluster head | `image` |
| `/home/morri313/ci/image/<name>.sif` on cf463-02 | a job on a CSCI desktop-pool head, which gets the file with the job | `image-file` |

Replace both.
On 2026-11-25 a rebuilt `lds-ci.sif` went only to the cluster home,
and the next publish still failed on the package the rebuild had added,
because its job landed on the desktop pool ([#2204](https://github.com/Morrison-Lab/gha/issues/2204)).

1. Check the space in the cluster home, whose quota is 5 GB.
   The swap needs room for the new image beside the old one.
2. In each directory, copy the new image to a temporary name.
3. Then run `mv <name>.sif <name>.sif.old` and `mv <temporary name> <name>.sif`,
   so no job reads half a file and the old image is kept.
4. Run `sha256sum` on both copies, and compare the two sums.
5. After a publish has passed from each pool, delete the `.old` copies,
   since they count toward the quota.

`build-repo-ci.sh` writes the cf463-02 copy itself.
That machine cannot see the cluster home,
so make the other copy from a machine that mounts it.

No check covers a swap, because the images are not in a repository.
