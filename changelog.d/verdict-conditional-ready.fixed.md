- **A review that rejects and then says "Ready for merge once fixed" no longer passes `require-clean-verdict`** (gha#1894).
  After a rejection, only a bare approval such as "This is now ready for merge" counts.
  With no rejection, an approval is withheld only when it is joined to a condition that names an unfinished fix,
  so one that waits on CI or on a person still counts.
