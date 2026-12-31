"""Offline test of condor-batch.sh.

Stub ssh runs the remote script locally; stub rsync, condor_submit and
condor_wait record their calls, so the real remote logic is exercised.
"""

import os
import re
import shutil
import signal
import socket
import stat
from pathlib import Path
import subprocess
import time

SCRIPT = Path(__file__).resolve().parent.parent / "condor-batch.sh"

SSH_STUB = """\
echo "ssh $*" >> "$STUB_LOG"
[ -z "${STUB_SSH_SLEEP:-}" ] || exec sleep "$STUB_SSH_SLEEP"
[ -z "${STUB_SSH_RC:-}" ] || exit "$STUB_SSH_RC"
# STUB_SSH_DOWN fails the calls it numbers, such as "2 3", as a rebooting head does.
c=$(cat "$STUB_LOG.cn" 2>/dev/null || echo 0); c=$((c + 1)); echo "$c" > "$STUB_LOG.cn"
case " ${STUB_SSH_DOWN:-} " in *" $c "*) echo "System is going down." >&2; exit 255 ;; esac
# STUB_SSH_DROPS cuts the first connections once their job is being waited for.
if [ "$(cat "$STUB_LOG.dn" 2>/dev/null || echo 0)" -lt "${STUB_SSH_DROPS:-0}" ]; then
  case " $* " in *"ServerAliveInterval"*) export STUB_DROP=1 ;; esac
fi
case " $* " in *" ${STUB_SSH_FAIL_HOST:-none-} "*) exit 255 ;; esac
# A call naming STUB_SSH_FAIL_PATH fails, so it is recorded and never run here.
case " $* " in *"${STUB_SSH_FAIL_PATH:-//none//}"*) exit 255 ;; esac
host=
while [ $# -gt 0 ] && [ "$1" != bash ] && [ "$1" != true ]; do host="$1"; shift; done
export STUB_HOST="$host"
[ "${1:-}" != true ] || exit 0
# Real ssh starts the remote shell in the login home.
[ -z "${STUB_SSH_HOME:-}" ] || cd "$STUB_SSH_HOME"
# Real ssh joins its arguments into one command string that the remote shell
# splits again, so an empty argument vanishes; eval reproduces that.
args="$*"
# STUB_SSH_NO_READER: the caller is gone, so writing to stderr raises SIGPIPE.
[ -z "${STUB_SSH_NO_READER:-}" ] || { exec 2> >(:); sleep 0.3; }
# A call naming STUB_SSH_DROP_AFTER runs, then its connection drops.
case " $args " in *" ${STUB_SSH_DROP_AFTER:-none-} "*) eval "$args"; exit 255 ;; esac
# STUB_LOSE_OUTPUT: the first job's connection drops while its job is submitted,
# so nothing reads what the remote shell prints.
if [ -n "${STUB_LOSE_OUTPUT:-}" ] && [ ! -e "$STUB_LOG.lost" ]; then
  touch "$STUB_LOG.lost"; exec > >(:); sleep 0.3; (eval "$args"); exit 255
fi
[ -n "${STUB_DROP:-}${STUB_DROP_IN_SLEEP:-}" ] || eval "exec $args"
eval "$args"; rc=$?
[ ! -e "$STUB_LOG.dropped" ] || { rm "$STUB_LOG.dropped"; exit 255; }
exit "$rc"
"""

RSYNC_STUB = """\
echo "rsync $*" >> "$STUB_LOG"
[ -z "${STUB_RSYNC_RC:-}" ] || exit "$STUB_RSYNC_RC"
dest="${@: -1}"; src="${@: -2:1}"
# A remote path relative to the login home (STUB_SSH_HOME, as for the ssh stub).
home_rel() { case "$1" in *:/*|*:) echo "${1#*:}" ;; *:*) echo "${STUB_SSH_HOME:+$STUB_SSH_HOME/}${1#*:}" ;; *) echo "$1" ;; esac; }
dest=$(home_rel "$dest"); src=$(home_rel "$src")
if [ -f "$src" ]; then mkdir -p "$(dirname "$dest")"; cp "$src" "$dest"
else mkdir -p "$dest"; fi
"""

SUBMIT_STUB = """\
echo "condor_submit $*" >> "$STUB_LOG"
s=$(cat "$STUB_LOG.sn" 2>/dev/null || echo 0); s=$((s + 1)); echo "$s" > "$STUB_LOG.sn"
[ "$s" -lt "${STUB_SUBMIT_FAIL_FROM:-99}" ] || { echo "ERROR: Failed to connect to local queue manager" >&2; exit 1; }
echo "1 job(s) submitted to cluster 77."
# STUB_LIST_TMP: the runner's temporary files while the job is submitted.
[ -z "${STUB_LIST_TMP:-}" ] || find "$TMPDIR" -type f -printf "%f\\n" > "$STUB_LIST_TMP"
cp .condor.sub "$STUB_LOG.sub"
cp .condor-run.sh "$STUB_LOG.run"
stat -c '%a %n' . .. .condor.sub .condor-run.sh .head > "$STUB_LOG.modes"
tar -tzf checkout.tar.gz > "$STUB_LOG.tar"
[ ! -e .github-token ] || echo "$(stat -c %a .github-token) $(cat .github-token)" > "$STUB_LOG.token"
if [ -n "${STUB_QUEUE_LOG:-}" ]; then
  echo "000 (077.000.000) 2026-11-17 10:00:00 Job submitted from host: <1.2.3.4>" >> condor.log
  echo "001 (077.000.000) 2026-11-17 10:03:20 Job executing on host: <5.6.7.8>" >> condor.log
fi
if [ -n "${STUB_SUBMIT_ONLY_LOG:-}" ]; then
  echo "000 (077.000.000) 2026-11-17 10:00:00 Job submitted from host: <1.2.3.4>" >> condor.log
fi
"""

WAIT_STUB = """\
echo "condor_wait $*" >> "$STUB_LOG"
[ ! -e .github-token ] || echo token >> "$STUB_LOG.waited"
[ -z "${STUB_WAIT_SLEEP:-}" ] || sleep "$STUB_WAIT_SLEEP"
if [ -n "${STUB_DROP:-}" ]; then
  # The head goes down: the remote shell that waits here dies with it.
  echo $(($(cat "$STUB_LOG.dn" 2>/dev/null || echo 0) + 1)) > "$STUB_LOG.dn"
  touch "$STUB_LOG.dropped"; [ -z "${STUB_LOST_DIR:-}" ] || rm -rf "$PWD"
  kill -9 "$PPID"; exit 1
fi
# A job that already ended returns at once, with nothing added to its log.
[ -z "${STUB_DROP_IN_SLEEP:-}" ] || ! grep -q '^009 (' condor.log || exit 0
w=$(cat "$STUB_LOG.wn" 2>/dev/null || echo 0); w=$((w + 1)); echo "$w" > "$STUB_LOG.wn"
if [ "${STUB_RESOURCES:-}" = evicted-aborted ]; then
  # Evicted, then removed: no job-terminated event follows.
  echo "004 (077.000.000) 2026-11-17 10:05:00 Job was evicted." >> condor.log
  printf '\\tPartitionable Resources :    Usage  Request Allocated\\n' >> condor.log
  printf '\\t   Cpus                 :     9.90        4         4\\n' >> condor.log
  echo "..." >> condor.log
  echo "009 (077.000.000) 2026-11-17 10:09:00 Job was aborted." >> condor.log
fi
if [ "$w" -le "${STUB_HOLD_WAITS:-0}" ]; then
  # The events of gha#2300: evicted, held, then removed by periodic_remove.
  {
    printf '004 (077.000.000) 2026-12-02 15:59:31 Job was evicted.\\n\\tCode 1009 Subcode 0\\n\\tReason: Claim deactivated\\n...\\n'
    printf '012 (077.000.000) 2026-12-02 15:59:31 Job was held.\\n\\t%s\\n\\tCode %s Subcode 0\\n...\\n' \
      "${STUB_HOLD_REASON:-NFS changes (by user condor)}" "${STUB_HOLD_CODE:-1}"
    [ -z "${STUB_RELEASED:-}" ] || printf '013 (077.000.000) 2026-12-02 15:59:40 Job was released.\\n\\tvia condor_release (by user condor)\\n...\\n'
    [ -n "${STUB_STILL_HELD:-}" ] || printf "009 (077.000.000) 2026-12-02 15:59:48 Job was aborted.\\n\\t%s\\n...\\n" "${STUB_REMOVED_BY:-The job attribute PeriodicRemove expression 'JobStatus == 5' evaluated to TRUE}"
  } >> condor.log
  echo "output of attempt $w" > out.log
fi
if [ -n "${STUB_RV:-}" ] && [ "$w" -ge "${STUB_RV_FROM_WAIT:-1}" ]; then
  if [ "${STUB_RESOURCES:-}" = evicted ]; then
    # An eviction carries a table for one earlier run of the job.
    echo "004 (077.000.000) 2026-11-17 10:05:00 Job was evicted." >> condor.log
    [ -z "${STUB_EVICT_REASON:-}" ] || printf '\\tReason: %s\\n' "$STUB_EVICT_REASON" >> condor.log
    printf '\\tPartitionable Resources :    Usage  Request Allocated\\n' >> condor.log
    printf '\\t   Cpus                 :     9.90        4         4\\n' >> condor.log
    echo "..." >> condor.log
    [ -z "${STUB_EVICT_REASON:-}" ] || printf '009 (077.000.000) 2026-11-17 10:06:00 Job was aborted.\\n\\tReason: via condor_rm\\n...\\n' >> condor.log
  fi
  echo "005 (1.0) Job terminated. (1) Normal termination (return value $STUB_RV)" >> condor.log
  if [ -n "${STUB_RESOURCES:-}" ]; then
    printf '\\tPartitionable Resources :    Usage  Request Allocated\\n' >> condor.log
    printf '\\t   Cpus                 :     6.20        4         4\\n' >> condor.log
    printf '\\t   Memory (MB)          :     3000     8192      8192\\n' >> condor.log
    echo "..." >> condor.log
  fi
fi
[ -z "${STUB_MADE:-}" ] || tar -czf output.tar.gz -C "$STUB_MADE" _site
exit "${STUB_WAIT_RC:-0}"
"""


# Only the remote shell sleeps beside a .waiter file. STUB_DROP_IN_SLEEP cuts the
# connection once there; STUB_GRACE skips the wait for a late job log, and "late"
# writes that log, as a condor_submit that outlived the drop would.
SLEEP_STUB = """\
if [ -e .waiter ] && [ -n "${STUB_DROP_IN_SLEEP:-}" ] && [ ! -e "$STUB_LOG.slept" ]; then
  touch "$STUB_LOG.slept" "$STUB_LOG.dropped"; kill -9 "$PPID"; exit 1
fi
[ ! -e .waiter ] || [ -z "${STUB_TAKEN_OVER:-}" ] || echo 1 > .waiter
if [ -e .waiter ] && [ -n "${STUB_GRACE:-}" ]; then
  echo "grace $*" >> "$STUB_LOG"
  [ "$STUB_GRACE" != late ] || echo "000 (077.000.000) 2026-11-17 10:00:00 Job submitted" > condor.log
  exit 0
fi
exec "$(PATH="${PATH#*:}" command -v sleep)" "$@"
"""

RM_STUB = 'echo "condor_rm $*" >> "$STUB_LOG"\n'

Q_STUB = """\
echo "condor_q $*" >> "$STUB_LOG"
case " $* " in *" -af UserLog "*)
  # The sweep asks for one cluster's log: STUB_QUEUED="id:log ..." lists the queued ones.
  [ -z "${STUB_Q_ID_RC:-}" ] || exit "$STUB_Q_ID_RC"
  for q in ${STUB_QUEUED:-}; do [ "${q%%:*}" != "$1" ] || echo "${q#*:}"; done
  exit 0 ;;
esac
case " $* " in *" -af JobStatus EnteredCurrentStatus RemoteHost UserLog "*)
  # The cleanup asks for its job's state and log at once.
  [ -z "${STUB_Q_ID_RC:-}" ] || exit "$STUB_Q_ID_RC"
  for q in ${STUB_QUEUED:-}; do [ "${q%%:*}" != "$1" ] || echo "${STUB_Q_STATUS:-1 1700000000 undefined} ${q#*:}"; done
  exit 0 ;;
esac
case " $* " in *" -af ClusterId UserLog "*)
  # The sweep lists the queue once: each STUB_QUEUED entry is one queued job.
  [ -z "${STUB_Q_ID_RC:-}" ] || exit "$STUB_Q_ID_RC"
  [ -z "${STUB_QUEUED_FILE:-}" ] || cat "$STUB_QUEUED_FILE"
  for q in ${STUB_QUEUED:-}; do echo "${q%%:*} ${q#*:}"; done
  exit 0 ;;
esac
case " $* " in *" -af ClusterId "*)
  # The head probe: STUB_IDLE="host=count ..." gives each head's idle jobs.
  [ "$STUB_HOST" != "${STUB_Q_FAIL_HOST:-none-}" ] || exit 1
  [ "$STUB_HOST" != "${STUB_Q_SLOW_HOST:-none-}" ] || sleep 5
  for kv in ${STUB_IDLE:-}; do [ "${kv%%=*}" != "$STUB_HOST" ] || seq 1 "${kv#*=}"; done
  exit 0 ;;
esac
case " $* " in *" -af JobStatus "*)
  # STUB_Q_STATUSES gives one status per call, in order; then STUB_Q_STATUS.
  n=$(cat "$STUB_LOG.qn" 2>/dev/null || echo 0); echo $((n + 1)) > "$STUB_LOG.qn"
  read -ra seq <<< "${STUB_Q_STATUSES:-}"
  echo "${seq[$n]-${STUB_Q_STATUS-2}}"; exit "${STUB_Q_RC:-0}" ;;
esac
echo "analysis of $*: no machine matches the requirements"
[ -z "${STUB_Q_LINES:-}" ] || seq 1 "$STUB_Q_LINES"
[ -z "${STUB_Q_RC:-}" ] || exit "$STUB_Q_RC"
"""

STATUS_STUB = """\
echo "condor_status $*" >> "$STUB_LOG"
case " $* " in *" -af Cpus Memory Disk "*)
  # The head probe: STUB_SLOTS="host:cpus:mb:kib ..." gives each unclaimed slot.
  for slot in ${STUB_SLOTS:-}; do
    IFS=: read -r h c m d <<< "$slot"
    [ "$h" != "$STUB_HOST" ] || echo "$c $m $d"
  done
  exit 0 ;;
esac
echo "pool totals: 0 machines available"
"""


def _stub(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _git_checkout(checkout: Path) -> None:
    """Make checkout a real git work tree with one committed file, tools/run.sh."""
    git = ["git", "-C", str(checkout), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]  # phi-allow
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    (checkout / "tools").mkdir()
    (checkout / "tools" / "run.sh").write_text("x")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "init"], check=True)


def _run(tmp_path: Path, steps: list[str], git_repo: bool = False, **extra_env: str):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    _stub(bin_dir / "ssh", SSH_STUB)
    _stub(bin_dir / "rsync", RSYNC_STUB)
    _stub(bin_dir / "condor_submit", SUBMIT_STUB)
    _stub(bin_dir / "condor_wait", WAIT_STUB)
    _stub(bin_dir / "condor_rm", RM_STUB)
    _stub(bin_dir / "sleep", SLEEP_STUB)
    _stub(bin_dir / "condor_q", Q_STUB)
    _stub(bin_dir / "condor_status", STATUS_STUB)
    if extra_env.pop("STUB_FLOCK_FAIL", ""):
        # A flock that cannot lock at all, as on an NFS root without locking.
        _stub(bin_dir / "flock", 'echo "flock: No locks available" >&2\nexit 1\n')
    block = extra_env.pop("STUB_BLOCK", "")
    if block:
        # "<command> <file>": once the command has run on the head, the file cannot
        # be written, as on a full disk.
        command, blocked = block.split()
        bodies = {"condor_submit": SUBMIT_STUB, "hostname": "echo head\n"}
        _stub(bin_dir / command, bodies[command] + f"ln -sfn /no-such-dir/file {blocked}\n")
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    if git_repo:
        _git_checkout(checkout)
        if extra_env.pop("DELETE_TRACKED", ""):
            (checkout / "tools" / "run.sh").unlink()
    else:
        (checkout / ".git").mkdir()
        (checkout / ".git" / "pack").write_text("x")
    (checkout / "node_modules").mkdir()
    (checkout / "node_modules" / "m.js").write_text("x")
    (checkout / "keep.txt").write_text("x")
    big = extra_env.pop("BIG_FILE", "")
    if big:
        (checkout / "big.bin").write_bytes(Path(big).read_bytes())
    steps_file = tmp_path / "steps.txt"
    steps_file.write_text("\n".join(steps) + "\n")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "RUN_ID": "42",
        "CLUSTER_CI_ROOT": str(tmp_path / "ci"),
        # Never the real default, /academic/dem-courses: a test that wants it
        # passes CONDOR_DESKTOP_ROOT="" itself.
        "CONDOR_DESKTOP_ROOT": str(tmp_path / "desk-ci"),
        "STUB_LOG": str(log),
        # A dropped connection fails at once unless a test asks for the retry.
        "CONDOR_RECONNECT_MINUTES": "0",
        "CONDOR_RECONNECT_SECONDS": "0",
        **extra_env,
    }
    # A fixed, permissive umask, so the file modes a test reads come from the
    # script and not from the umask of whoever runs the tests.
    proc = subprocess.run(
        ["bash", str(SCRIPT), str(checkout), str(steps_file)],
        env=env, capture_output=True, text=True, check=False,
        preexec_fn=lambda: os.umask(0o022),
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return proc, calls


def _count(calls: list[str], prefix: str) -> int:
    return sum(line.startswith(prefix) for line in calls)


def _submits(calls: list[str]) -> list[str]:
    """The ssh calls that submit a job; the head probes set ConnectTimeout."""
    return [c for c in calls
            if c.startswith("ssh ") and " bash " in c and "ConnectTimeout" not in c]


def test_five_steps_make_exactly_one_submission(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b", "c", "d", "e"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_submit") == 1
    assert _count(calls, "ssh ") == 1


def test_ssh_accepts_a_new_host_key_but_never_turns_checking_off(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b", "c", "d", "e"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    ssh_calls = [c for c in calls if c.startswith("ssh ")]
    assert ssh_calls
    for call in ssh_calls:
        assert "StrictHostKeyChecking=accept-new" in call
        assert "StrictHostKeyChecking=no" not in call


def test_single_step_is_refused_without_contacting_the_cluster(tmp_path):
    proc, calls = _run(tmp_path, ["only"])
    assert proc.returncode == 71
    assert "refusing" in proc.stderr
    assert calls == []


def test_job_return_value_becomes_the_exit_code(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="5")
    assert proc.returncode == 5


def test_step_exit_codes_that_look_like_infrastructure_become_1(tmp_path):
    for rv in ("70", "71", "73", "75", "255"):
        case_dir = tmp_path / rv
        case_dir.mkdir()
        proc, _ = _run(case_dir, ["a", "b"], STUB_RV=rv)
        assert proc.returncode == 1, rv


def test_job_that_could_not_extract_the_checkout_exits_70(tmp_path):
    # lds#3285: return value 74 is the job's own "the checkout did not arrive",
    # an infrastructure failure the runner reruns, never a step's failure.
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="74")
    assert proc.returncode == 70
    assert "did not receive the whole checkout" in proc.stderr


def test_checkout_missing_tracked_files_stops_before_the_cluster(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], git_repo=True, STUB_RV="0", DELETE_TRACKED="1")
    assert proc.returncode == 75, proc.stderr
    assert "missing 1 tracked file(s)" in proc.stderr
    assert "tools/run.sh" in proc.stderr
    assert _count(calls, "condor_submit") == 0
    assert _submits(calls) == []


def test_complete_git_checkout_is_submitted(tmp_path):
    # The control for the case above: the same work tree with nothing deleted.
    proc, calls = _run(tmp_path, ["a", "b"], git_repo=True, STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_submit") == 1
    assert "tools/run.sh" in (tmp_path / "calls.log.tar").read_text()


def _run_job_script(tmp_path: Path, tarball_ok: bool, steps: str, env: dict | None = None):
    """Run the generated .condor-run.sh in a scratch dir, as an execute node would."""
    _run(tmp_path, ["a", "b"], STUB_RV="0")
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    (work / ".condor-steps").write_text(steps)
    if tarball_ok:
        seed = tmp_path / "seed"
        seed.mkdir()
        (seed / "seed.txt").write_text("x")
        subprocess.run(["tar", "-czf", str(work / "checkout.tar.gz"), "-C", str(seed), "."], check=True)
    else:
        (work / "checkout.tar.gz").write_bytes(b"not a tarball")
    return subprocess.run(
        ["bash", str(tmp_path / "calls.log.run")],
        cwd=work, capture_output=True, text=True, check=False,
        env={**os.environ, **(env or {})},
    ), work / "work"


def test_job_exits_74_without_running_steps_when_extraction_fails(tmp_path):
    proc, work = _run_job_script(tmp_path, False, "touch ran.txt\n")
    assert proc.returncode == 74, proc.stdout
    assert "could not extract the checkout" in proc.stdout
    assert not (work / "ran.txt").exists()
    assert not (work.parent / "output.tar.gz").exists()


def test_failed_extraction_still_writes_the_output_tarball_for_a_returned_path(tmp_path):
    # transfer_output_files names output.tar.gz, so a missing one holds the job.
    proc, work = _run_job_script(tmp_path, False, "touch ran.txt\n", {"CONDOR_OUTPUT": "_site"})
    assert proc.returncode == 74, proc.stdout
    assert (work.parent / "output.tar.gz").is_file()
    assert not (work / "ran.txt").exists()


def _machine_line(proc) -> str:
    lines = [line for line in proc.stderr.splitlines() if line.startswith("condor-batch: the job runs on ")]
    assert len(lines) == 1, proc.stderr
    return lines[0]


def test_job_names_its_machine_as_htcondor_does(tmp_path):
    # RemoteMachine and MachineResources must not be taken for the Machine attribute.
    ad = tmp_path / "machine.ad"
    ad.write_text('MachineResources = "Cpus Memory"\nMachine = "c-0-0.cluster.example"\nRemoteMachine = "other"\n')
    proc, _ = _run_job_script(tmp_path, True, "true\n", {"_CONDOR_MACHINE_AD": str(ad)})
    assert proc.returncode == 0, proc.stderr
    assert re.fullmatch(
        r"condor-batch: the job runs on c-0-0\.cluster\.example \(.+, load [0-9.]+ on [0-9]+ CPUs\)", _machine_line(proc)
    ), proc.stderr
    assert "condor-batch" not in proc.stdout


def test_job_without_a_machine_file_names_its_host(tmp_path):
    for i, env in enumerate([{}, {"_CONDOR_MACHINE_AD": str(tmp_path / "missing.ad")}]):
        run_dir = tmp_path / str(i)
        run_dir.mkdir()
        proc, _ = _run_job_script(run_dir, True, "exit 3\n", env)
        assert proc.returncode == 3, proc.stderr
        assert _machine_line(proc).startswith(f"condor-batch: the job runs on {socket.gethostname()} (")
        assert "No such file" not in proc.stderr


def test_step_exit_74_in_the_job_is_reported_as_1(tmp_path):
    proc, work = _run_job_script(tmp_path, True, "exit 74\n")
    assert proc.returncode == 1, proc.stdout
    assert (work / "seed.txt").exists()


def test_failed_ssh_exits_70(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_SSH_RC="255")
    assert proc.returncode == 70
    assert "ssh to the cluster head failed" in proc.stderr


def test_failed_copy_exits_70_without_submitting(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RSYNC_RC="23")
    assert proc.returncode == 70
    assert _count(calls, "condor_submit") == 0


def test_failed_copy_sweeps_only_old_run_directories_then_retries(tmp_path):
    ci = tmp_path / "ci"
    for name in ("1", "99", "image"):
        (ci / name).mkdir(parents=True)
    old = 1_000_000_000
    for name in ("1", "image"):
        os.utime(ci / name, (old, old))
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RSYNC_RC="23")
    assert proc.returncode == 70
    assert _count(calls, "rsync ") == 2
    assert not (ci / "1").exists()
    assert (ci / "99").exists()
    assert (ci / "image").exists()


def test_a_copy_that_stalls_exits_70_without_a_second_copy(tmp_path):
    # A head whose shared disk hangs accepts the connection and never moves the
    # data; rsync --timeout then exits 30 (gha#2592).
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RSYNC_RC="30", CONDOR_STALL_SECONDS="7")
    assert proc.returncode == 70
    assert "stalled for 7s" in proc.stderr
    assert _count(calls, "rsync ") == 1
    assert _count(calls, "condor_submit") == 0


def test_every_copy_carries_the_stall_limit(tmp_path):
    for n, (value, used) in enumerate({"": "300", "0": "300", "x": "300", "45": "45"}.items()):
        case = tmp_path / str(n)
        case.mkdir()
        proc, calls = _run(case, ["a", "b"], STUB_RV="0", CONDOR_STALL_SECONDS=value)
        copies = [c for c in calls if c.startswith("rsync ")]
        assert proc.returncode == 0
        assert len(copies) == 2
        assert all(f" --timeout={used} " in c for c in copies)


def test_a_sweep_that_hangs_after_a_failed_copy_exits_70(tmp_path):
    began = time.time()
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RSYNC_RC="255", STUB_SSH_SLEEP="30",
                       CONDOR_STALL_SECONDS="1")
    assert proc.returncode == 70
    assert time.time() - began < 20
    assert "removing old run directories" in proc.stderr
    assert _count(calls, "rsync ") == 1
    assert _count(calls, "condor_submit") == 0


HOST = socket.gethostname()


def _old_run_dir(ci: Path, name: str, cluster: str = "", age: int = 1_000_000_000,
                 head: str = HOST) -> Path:
    """A run directory last changed at `age` (seconds since the epoch), made on `head`."""
    d = ci / name
    d.mkdir(parents=True)
    if cluster:
        (d / ".cluster-id").write_text(cluster + "\n")
    if head:
        (d / ".head").write_text(head + "\n")
    os.utime(d, (age, age))
    return d


def _queued(d: Path, cluster: str) -> str:
    """A STUB_QUEUED entry: this schedd has `cluster`, logging to `d`."""
    return f"{cluster}:{d}/condor.log"


def _trash_gone(ci: Path, timeout: float = 10.0) -> bool:
    """Wait for the detached deleter to remove every renamed directory."""
    end = time.time() + timeout
    while time.time() < end:
        if not list(ci.glob(".condor-trash-*")):
            return True
        time.sleep(0.1)
    return False


def test_every_job_sweeps_stale_run_directories_whose_job_is_gone(tmp_path):
    ci = tmp_path / "ci"
    two_hours_ago = int(time.time()) - 2 * 3600
    gone = _old_run_dir(ci, "1")
    ended = _old_run_dir(ci, "2", "5")
    ended2 = _old_run_dir(ci, "4", "8")
    running = _old_run_dir(ci, "3", "6", two_hours_ago)
    fresh = _old_run_dir(ci, "99", "", int(time.time()))
    image = _old_run_dir(ci, "image")
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUED=_queued(running, "6"))
    assert proc.returncode == 0, proc.stderr
    assert not gone.exists() and not ended.exists() and not ended2.exists()
    assert running.exists() and fresh.exists() and image.exists()
    assert not any(c.startswith("condor_rm") for c in calls), calls
    # The queue is listed once per sweep, not once per directory.
    assert _count(calls, "condor_q -af ClusterId UserLog") == 1
    # The renamed directories are deleted, not only moved aside.
    assert _trash_gone(ci)
    # The sweep runs in the submitting ssh call: still one ssh per job.
    assert _count(calls, "ssh ") == 1


def test_sweep_deletes_trash_left_by_an_earlier_sweep(tmp_path):
    ci = tmp_path / "ci"
    leftover = ci / ".condor-trash-7-123"
    (leftover / "sub").mkdir(parents=True)
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert _trash_gone(ci)


def test_run_records_its_head(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_WAIT_RC="1")
    assert proc.returncode == 70
    assert (tmp_path / "ci" / "42" / ".head").read_text().strip() == HOST


def test_sweep_leaves_another_heads_recent_runs_alone(tmp_path):
    # cse-head and csci-head share one root: a job idle on the other head is
    # not in this schedd's queue, and must not lose its directory.
    ci = tmp_path / "ci"
    other = _old_run_dir(ci, "3", "28183", int(time.time()) - 2 * 3600, head="other-head.example")
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert other.exists()
    assert not any(c.startswith("condor_rm") for c in calls), calls


def test_sweep_frees_another_heads_abandoned_runs(tmp_path):
    # Without this, runs of a head that gets no more jobs would hold the quota.
    ci = tmp_path / "ci"
    two_hours_ago = int(time.time()) - 2 * 3600
    unsubmitted = _old_run_dir(ci, "3", "", two_hours_ago, head="other-head.example")
    orphan = _old_run_dir(ci, "4", "28183", head="other-head.example")
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert not unsubmitted.exists() and not orphan.exists()
    # This schedd cannot see the other head's queue, so it removes no job.
    assert not any(c.startswith("condor_rm") for c in calls), calls


def test_another_heads_run_waits_until_its_owner_had_its_turn(tmp_path):
    # Past the orphan limit the owner condor_rm's the job at its next sweep;
    # another head waits until twice the limit to give that sweep time to run.
    ci = tmp_path / "ci"
    ninety_minutes_ago = int(time.time()) - 90 * 60
    other = _old_run_dir(ci, "3", "28183", ninety_minutes_ago, head="other-head.example")
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_ORPHAN_HOURS="1")
    assert proc.returncode == 0, proc.stderr
    assert other.exists()


def test_sweep_survives_a_queue_listing_longer_than_a_pipe(tmp_path):
    # The id matches on the first line of a listing much larger than a pipe
    # buffer: an awk that exits early would SIGPIPE printf, and pipefail would
    # end the script. Measured: 280 KB did not trip it here, 2.5 MB does.
    ci = tmp_path / "ci"
    d = _old_run_dir(ci, "3", "1")
    listing = tmp_path / "listing.txt"
    listing.write_text("1 /elsewhere/condor.log\n"
                       + "".join(f"{n} /x/{n}/condor.log\n" for n in range(2, 100_000)))
    assert listing.stat().st_size > 2_000_000
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUED_FILE=str(listing))
    assert proc.returncode == 0, proc.stderr
    assert not d.exists()


def test_sweep_skips_a_run_whose_files_cannot_be_read(tmp_path):
    # A concurrent removal makes head fail after the -s test; here .head is a
    # directory, which head cannot read. The sweep must skip it, not exit.
    ci = tmp_path / "ci"
    d = _old_run_dir(ci, "3", "6", head="")
    (d / ".head").mkdir()
    (d / ".head" / "x").write_text("x")
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert d.exists()


def test_a_second_deleter_leaves_trash_to_the_lock_holder(tmp_path):
    import fcntl

    ci = tmp_path / "ci"
    leftover = ci / ".condor-trash-7-123"
    leftover.mkdir(parents=True)
    with open(ci / ".condor-trash.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
        assert proc.returncode == 0, proc.stderr
        time.sleep(1)
        assert leftover.exists()


def test_trash_is_deleted_when_locking_fails(tmp_path):
    # flock failing for another reason (no NFS locking) must not stop deletion.
    ci = tmp_path / "ci"
    leftover = ci / ".condor-trash-7-123"
    leftover.mkdir(parents=True)
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_FLOCK_FAIL="1")
    assert proc.returncode == 0, proc.stderr
    assert _trash_gone(ci)


def test_sweep_ignores_a_reused_cluster_id_with_another_log(tmp_path):
    # This schedd has cluster 28183, but for another directory: not this run's job.
    ci = tmp_path / "ci"
    d = _old_run_dir(ci, "3", "28183")
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0",
                       STUB_QUEUED="28183:/elsewhere/condor.log")
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" not in calls
    assert not d.exists()


def test_sweep_waits_out_the_orphan_limit_for_a_run_with_no_head(tmp_path):
    # Runs from before .head was recorded may be another head's.
    ci = tmp_path / "ci"
    two_hours_ago = int(time.time()) - 2 * 3600
    recent = _old_run_dir(ci, "3", "6", two_hours_ago, head="")
    legacy = _old_run_dir(ci, "4", "7", head="")
    unsubmitted = _old_run_dir(ci, "5", head="")
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUED=_queued(legacy, "7"))
    assert proc.returncode == 0, proc.stderr
    assert recent.exists()
    assert "condor_rm 7" in calls
    assert not legacy.exists() and not unsubmitted.exists()


def test_sweep_matches_a_queued_log_through_a_symlinked_root(tmp_path):
    # The schedd may report the log under another spelling of the same directory.
    ci = tmp_path / "ci"
    running = _old_run_dir(ci, "3", "6", int(time.time()) - 2 * 3600)
    alias = tmp_path / "alias"
    alias.symlink_to(ci)
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUED=f"6:{alias}/3/condor.log")
    assert proc.returncode == 0, proc.stderr
    assert running.exists()
    assert "condor_rm 6" not in calls


def test_sweep_removes_a_job_queued_past_the_orphan_limit(tmp_path):
    ci = tmp_path / "ci"
    orphan = _old_run_dir(ci, "3", "28183")
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUED=_queued(orphan, "28183"))
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" in calls
    assert not orphan.exists()
    assert "queued from" in proc.stderr


def test_orphan_limit_zero_never_removes_a_queued_job(tmp_path):
    ci = tmp_path / "ci"
    queued = _old_run_dir(ci, "3", "28183")
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUED=_queued(queued, "28183"),
                       CONDOR_ORPHAN_HOURS="0")
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" not in calls
    assert queued.exists()


def test_sweep_keeps_a_directory_whose_queue_cannot_be_read(tmp_path):
    ci = tmp_path / "ci"
    unknown = _old_run_dir(ci, "2", "5")
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_Q_ID_RC="1")
    assert proc.returncode == 0, proc.stderr
    assert unknown.exists()


def test_malformed_sweep_settings_exit_64(tmp_path):
    for name, value in (("STALE_MINUTES", "soon"), ("STALE_MINUTES", "0"),
                        ("CONDOR_ORPHAN_HOURS", "-1")):
        case_dir = tmp_path / f"{name}-{value}"
        case_dir.mkdir()
        proc, calls = _run(case_dir, ["a", "b"], **{name: value})
        assert proc.returncode == 64, (name, value, proc.stderr)
        assert calls == []


def test_desktop_run_directory_is_removed_from_the_login_home(tmp_path):
    # The desktop root is relative to the login home; the cleanup removed
    # nothing there when it changed to / first, and ~/lds-ci reached 3.6 TB.
    home = tmp_path / "home"
    home.mkdir()
    made = tmp_path / "made"
    (made / "_site").mkdir(parents=True)
    (made / "_site" / "index.html").write_text("x")
    proc, _ = _desktop_run(tmp_path, CONDOR_OUTPUT="_site", STUB_MADE=str(made),
                           STUB_SSH_HOME=str(home))
    assert proc.returncode == 0, proc.stderr
    assert (home / "lds-ci").is_dir()
    assert not (home / "lds-ci" / "42").exists()
    assert (tmp_path / "checkout" / "_site" / "index.html").exists()


def test_desktop_sweep_runs_in_the_login_home(tmp_path):
    home = tmp_path / "home"
    stale = _old_run_dir(home / "lds-ci", "7")
    proc, _ = _desktop_run(tmp_path, STUB_SSH_HOME=str(home))
    assert proc.returncode == 0, proc.stderr
    assert not stale.exists()


def test_state_file_is_removed_once_the_job_has_ended(tmp_path):
    state = tmp_path / "state"
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_STATE_DIR=str(state))
    assert proc.returncode == 0, proc.stderr
    assert state.is_dir()
    assert list(state.iterdir()) == []


def test_dropped_connection_keeps_the_state_file_for_the_cancel_step(tmp_path):
    state = tmp_path / "state"
    proc, _ = _run(tmp_path, ["a", "b"], STUB_SSH_RC="255", CONDOR_STATE_DIR=str(state),
                   CONDOR_HEAD="h.example:922")
    assert proc.returncode == 70
    lines = (state / "42.state").read_text().splitlines()
    assert lines == ["h.example", "922", str(tmp_path / "ci" / "42")]


def test_a_job_outlives_a_reboot_of_its_head(tmp_path):
    # gha#2301: the head went down five minutes into the job. The connection
    # drops, two tries fail while the head is down, and the third gets through.
    state = tmp_path / "state"
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="3", STUB_QUEUE_LOG="1", STUB_SSH_DROPS="1",
                       STUB_SSH_DOWN="2 3", CONDOR_RECONNECT_MINUTES="1", CONDOR_STATE_DIR=str(state))
    assert proc.returncode == 3, proc.stderr
    assert _count(calls, "condor_submit") == 1
    assert _count(calls, "condor_rm") == 0
    assert "the connection to" in proc.stderr
    assert "still waiting for cluster 77" in proc.stderr
    assert not (tmp_path / "ci" / "42").exists()
    assert list(state.iterdir()) == []


def test_a_head_that_stays_down_exits_70_and_keeps_the_record(tmp_path):
    state = tmp_path / "state"
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_SSH_DROPS="1",
                       STUB_SSH_DOWN=" ".join(map(str, range(2, 5000))),
                       CONDOR_RECONNECT_MINUTES="1", CONDOR_RECONNECT_SECONDS="70",
                       CONDOR_STATE_DIR=str(state))
    assert proc.returncode == 70
    assert "ssh to the cluster head failed" in proc.stderr
    assert _count(calls, "condor_submit") == 1
    assert (state / "42.state").exists()


def test_a_head_that_keeps_dropping_is_given_up(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_SSH_DROPS="99",
                       CONDOR_RECONNECT_MINUTES="1")
    assert proc.returncode == 70
    assert proc.stderr.count("trying to reach it again") == 5
    assert _count(calls, "condor_submit") == 1


def test_a_lost_run_directory_ends_the_retry_at_once(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_SSH_DROPS="1",
                       STUB_LOST_DIR="1", CONDOR_RECONNECT_MINUTES="1")
    assert proc.returncode == 70
    assert "the run directory is gone" in proc.stderr
    assert _count(calls, "condor_submit") == 1


def test_a_drop_before_the_job_was_queued_exits_70(tmp_path):
    # No submit event was written, so there is no job to go on waiting for.
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_SSH_DROPS="1",
                       STUB_GRACE="none", CONDOR_RECONNECT_MINUTES="1")
    assert proc.returncode == 70
    assert "no job was in the queue" in proc.stderr
    assert _count(calls, "grace 5") == 6
    assert _count(calls, "condor_submit") == 1
    assert not (tmp_path / "ci" / "42").exists()


def test_a_job_log_written_just_after_the_drop_is_waited_for(tmp_path):
    # The condor_submit that was running when the connection dropped can still finish.
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_SSH_DROPS="1",
                       STUB_GRACE="late", CONDOR_RECONNECT_MINUTES="1")
    assert proc.returncode == 0, proc.stderr
    assert "still waiting for cluster 77" in proc.stderr
    assert _count(calls, "condor_submit") == 1


def test_a_drop_during_the_resubmission_delay_still_resubmits(tmp_path):
    # An administrator who holds the jobs before a reboot gives this order (gha#2300, gha#2301).
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_DROP_IN_SLEEP="1",
                       STUB_HOLD_WAITS="1", STUB_RV_FROM_WAIT="2", CONDOR_RESUBMIT_SECONDS="1",
                       CONDOR_RECONNECT_MINUTES="1")
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "calls.log.slept").exists()
    assert _count(calls, "condor_submit") == 2
    assert proc.stdout.count("output of attempt 1") == 1


def test_a_job_held_after_the_reconnection_is_still_resubmitted(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_SSH_DROPS="1",
                       STUB_HOLD_WAITS="1", STUB_RV_FROM_WAIT="2", CONDOR_RESUBMIT_SECONDS="0",
                       CONDOR_RECONNECT_MINUTES="1")
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_submit") == 2
    assert "1 of at most 2" in proc.stderr


def test_the_wait_limit_counts_the_time_before_and_during_the_drop(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_SSH_DROPS="1",
                       STUB_SSH_DOWN="2", CONDOR_RECONNECT_MINUTES="1", CONDOR_RECONNECT_SECONDS="3",
                       CONDOR_WAIT_MINUTES="1")
    assert proc.returncode == 0, proc.stderr
    waits = [int(c.split()[2]) for c in calls if c.startswith("condor_wait -wait")]
    assert waits[0] == 60
    assert waits[1] <= 57


def test_the_idle_window_does_not_pass_the_wait_limit_after_a_drop(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_SSH_DROPS="1",
                       STUB_SSH_DOWN="2", CONDOR_RECONNECT_MINUTES="1", CONDOR_RECONNECT_SECONDS="3",
                       CONDOR_WAIT_MINUTES="1", CONDOR_IDLE_MINUTES="1")
    assert proc.returncode == 0, proc.stderr
    waits = [int(c.split()[2]) for c in calls if c.startswith("condor_wait -wait")]
    assert waits[0] == 60
    assert waits[1] <= 57


def test_a_job_idle_at_the_wait_limit_after_a_drop_is_reported_as_the_wait_limit(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_WAIT_RC="1", STUB_SUBMIT_ONLY_LOG="1", STUB_Q_STATUS="1",
                       STUB_SSH_DROPS="1", STUB_SSH_DOWN="2", CONDOR_RECONNECT_MINUTES="1",
                       CONDOR_RECONNECT_SECONDS="3", CONDOR_WAIT_MINUTES="1", CONDOR_IDLE_MINUTES="1")
    assert proc.returncode == 70
    assert "did not end within 1 minutes" in proc.stderr
    assert "did not start within" not in proc.stderr
    assert _count(calls, "condor_submit") == 1


def test_a_shell_replaced_during_the_resubmission_delay_does_not_resubmit(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1", STUB_TAKEN_OVER="1",
                       STUB_HOLD_WAITS="1", STUB_RV_FROM_WAIT="2", CONDOR_RESUBMIT_SECONDS="0")
    assert proc.returncode == 70
    assert "another connection waits for this job" in proc.stderr
    assert _count(calls, "condor_submit") == 1


def test_the_shell_left_waiting_is_stopped(tmp_path):
    # A lost network leaves the first remote shell alive. It must not go on to
    # read, resubmit or remove the job that the new connection waits for.
    ci = tmp_path / "ci" / "42"
    ci.mkdir(parents=True)
    old = subprocess.Popen(["bash", "-c", "sleep 60; :", "bash", str(ci)])
    other = subprocess.Popen(["bash", "-c", "sleep 60; :", "bash", "/elsewhere/43"])
    try:
        for proc, stopped in ((old, True), (other, False)):
            (ci / ".waiter").write_text(f"{proc.pid}\n")
            (ci / "condor.log").write_text("000 (077.000.000) 2026-11-17 10:00:00 Job submitted\n")
            text = SCRIPT.read_text()
            body = text.split("remote_resume <<'REMOTE' || true\n")[1].split("\nREMOTE\n")[0]
            done = subprocess.run(["bash", "-euo", "pipefail", "-c", f'dir="{ci}"; cd "$dir"\n{body}'],
                                  # A narrow width must not hide the folder's name from ps.
                                  env={**os.environ, "COLUMNS": "20"},
                                  capture_output=True, text=True, check=False)
            assert done.returncode == 0, done.stderr
            assert (ci / ".cluster-id").read_text() == "77\n"
            assert (ci / ".waiter").read_text() != f"{proc.pid}\n"
            if stopped:
                assert proc.wait(timeout=5) == -signal.SIGTERM
            else:
                time.sleep(0.2)
                assert proc.poll() is None
    finally:
        for proc in (old, other):
            proc.kill()
            proc.wait()


def test_malformed_reconnect_limit_is_refused(tmp_path):
    for value in ("x", "-1", "121", "1.5"):
        case = tmp_path / value
        case.mkdir()
        proc, calls = _run(case, ["a", "b"], CONDOR_RECONNECT_MINUTES=value)
        assert proc.returncode == 64, value
        assert calls == []


def _cancel(tmp_path: Path, state: Path, **extra_env: str):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "calls.log"
    _stub(bin_dir / "ssh", SSH_STUB)
    _stub(bin_dir / "condor_rm", RM_STUB)
    _stub(bin_dir / "condor_q", Q_STUB)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(log), **extra_env}
    proc = subprocess.run(["bash", str(SCRIPT), "--cancel", str(state)],
                          env=env, capture_output=True, text=True, check=False, timeout=60)
    calls = log.read_text().splitlines() if log.exists() else []
    return proc, calls


def test_cancel_removes_each_recorded_job_and_its_directory(tmp_path):
    home = tmp_path / "home"
    run_dir = home / "lds-ci" / "42"
    run_dir.mkdir(parents=True)
    (run_dir / ".cluster-id").write_text("28183\n")
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n922\nlds-ci/42\n")
    proc, calls = _cancel(tmp_path, state, STUB_SSH_HOME=str(home),
                          STUB_QUEUED=_queued(run_dir, "28183"))
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" in calls
    assert any("-p 922" in c and "desk.example" in c for c in calls if c.startswith("ssh ")), calls
    assert not run_dir.exists()
    assert (home / "lds-ci").is_dir()
    assert not (state / "42.state").exists()


def test_cancel_reports_what_the_job_was_doing_before_removing_it(tmp_path):
    # gha#2487: a timed-out run left no sign of whether its job sat idle or ran.
    home = tmp_path / "home"
    run_dir = home / "lds-ci" / "42"
    run_dir.mkdir(parents=True)
    (run_dir / ".cluster-id").write_text("28183\n")
    (run_dir / "condor.log").write_text(
        "000 (28183.000.000) 2026-11-17 10:00:00 Job submitted from host: <1.2.3.4>\n...\n"
        "001 (28183.000.000) 2026-11-17 10:03:20 Job executing on host: <5.6.7.8>\n...\n"
        + "006 (28183.000.000) 2026-11-17 10:04:00 Image size of job updated: 9\n...\n" * 300 +
        "012 (28183.000.000) 2026-11-17 10:04:30 Job was held.\n\tover its disk request\n\tCode 21\n...\n"
        "004 (28183.000.000) 2026-11-17 10:05:00 Job was evicted.\n\tReason: preempted\n"
        "\t   Cpus                 :     9.90        4         4\n...\n")
    (run_dir / "out.log").write_text("".join(f"line {i}\n" for i in range(1, 61)))
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n922\nlds-ci/42\n")
    proc, calls = _cancel(tmp_path, state, STUB_SSH_HOME=str(home),
                          STUB_QUEUED=_queued(run_dir, "28183"), STUB_Q_STATUS="2 1700000000 slot1@node7")
    assert proc.returncode == 0, proc.stderr
    err = proc.stderr.splitlines()
    assert any(line.startswith("001 (28183") for line in err), err
    assert "\tReason: preempted" in err
    assert "\tover its disk request" in err
    assert any(line.startswith("000 (28183") for line in err), err
    assert not any("Cpus" in line or line.startswith("006") for line in err)
    assert "line 11" in err and "line 60" in err and "line 10" not in err
    assert "2 1700000000 slot1@node7" in err
    query = calls.index("condor_q 28183 -af JobStatus EnteredCurrentStatus RemoteHost UserLog")
    assert query < calls.index("condor_rm 28183")
    # err.log is missing, so its read failed, and the job is removed anyway.
    assert not run_dir.exists()
    assert not (state / "42.state").exists()


def test_cancel_removes_the_job_when_its_files_cannot_be_read(tmp_path):
    # A read of a named pipe that nobody writes to hangs, as on a dead mount.
    home = tmp_path / "home"
    run_dir = home / "lds-ci" / "42"
    run_dir.mkdir(parents=True)
    (run_dir / ".cluster-id").write_text("28183\n")
    for name in ("condor.log", "out.log", "err.log"):
        os.mkfifo(run_dir / name)
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n922\nlds-ci/42\n")
    (tmp_path / "bin").mkdir()
    # The report's 20 second limits, cut to 1 so the test is quick.
    _stub(tmp_path / "bin" / "timeout",
          f'[ "$1 $2 $3" != "-k 5 20" ] || {{ shift 3; set -- -k 1 1 "$@"; }}\nexec {shutil.which("timeout")} "$@"\n')
    proc, calls = _cancel(tmp_path, state, STUB_SSH_HOME=str(home),
                          STUB_QUEUED=_queued(run_dir, "28183"))
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" in calls
    assert not run_dir.exists()


def test_a_dropped_connection_reports_the_job_it_cleans_up(tmp_path):
    state = tmp_path / "state"
    # The wait fails, so the run directory is still there when ssh exits 255.
    proc, _ = _run(tmp_path, ["a", "b"], STUB_SSH_DROP_AFTER="8GB", STUB_WAIT_RC="1",
                   CONDOR_STATE_DIR=str(state))
    assert proc.returncode == 70
    assert "--- last 50 lines of out.log" in proc.stderr
    assert not (tmp_path / "ci" / "42").exists()
    assert not (state / "42.state").exists()


def test_cancel_removes_the_job_when_nobody_reads_the_report(tmp_path):
    # The runner kills this script soon after it cancels a step.
    home = tmp_path / "home"
    run_dir = home / "lds-ci" / "42"
    run_dir.mkdir(parents=True)
    (run_dir / ".cluster-id").write_text("28183\n")
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n922\nlds-ci/42\n")
    _, calls = _cancel(tmp_path, state, STUB_SSH_HOME=str(home), STUB_SSH_NO_READER="1",
                       STUB_QUEUED=_queued(run_dir, "28183"))
    assert "condor_rm 28183" in calls
    assert not run_dir.exists()


def test_cancel_reports_the_files_it_keeps_when_the_queue_cannot_be_read(tmp_path):
    # A later sweep deletes the directory without a report.
    run_dir = tmp_path / "home" / "lds-ci" / "42"
    run_dir.mkdir(parents=True)
    (run_dir / ".cluster-id").write_text("28183\n")
    (run_dir / "out.log").write_text("rendering page 3\n")
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n922\nlds-ci/42\n")
    proc, _ = _cancel(tmp_path, state, STUB_SSH_HOME=str(tmp_path / "home"), STUB_Q_ID_RC="1")
    assert run_dir.exists()
    assert "rendering page 3" in proc.stderr


def test_a_job_that_ended_normally_is_cleaned_up_without_a_report(tmp_path):
    made = tmp_path / "made"
    (made / "_site").mkdir(parents=True)
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_MADE=str(made), CONDOR_OUTPUT="_site")
    assert proc.returncode == 0, proc.stderr
    assert not (tmp_path / "ci" / "42").exists()
    assert "last 50 lines" not in proc.stderr


def test_cancel_leaves_a_reused_cluster_id_alone(tmp_path):
    # The schedd's job 28183 logs elsewhere: another run's job, not this one.
    home = tmp_path / "home"
    run_dir = home / "lds-ci" / "42"
    run_dir.mkdir(parents=True)
    (run_dir / ".cluster-id").write_text("28183\n")
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n922\nlds-ci/42\n")
    proc, calls = _cancel(tmp_path, state, STUB_SSH_HOME=str(home),
                          STUB_QUEUED="28183:/elsewhere/condor.log")
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" not in calls
    assert not run_dir.exists()


def test_cancel_keeps_the_record_when_the_queue_cannot_be_read(tmp_path):
    # Deleting the directory and the record without condor_rm would lose the job.
    home = tmp_path / "home"
    run_dir = home / "lds-ci" / "42"
    run_dir.mkdir(parents=True)
    (run_dir / ".cluster-id").write_text("28183\n")
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n922\nlds-ci/42\n")
    proc, calls = _cancel(tmp_path, state, STUB_SSH_HOME=str(home), STUB_Q_ID_RC="1")
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" not in calls
    assert run_dir.exists()
    assert (state / "42.state").exists()


def test_cancel_keeps_the_record_when_the_head_does_not_answer(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "42.state").write_text("desk.example\n\n/x/42\n")
    proc, _ = _cancel(tmp_path, state, STUB_SSH_RC="255")
    assert proc.returncode == 0
    assert (state / "42.state").exists()
    assert "could not reach desk.example" in proc.stderr


def test_cancel_with_no_records_does_nothing(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    proc, calls = _cancel(tmp_path, state)
    assert proc.returncode == 0
    assert calls == []


def _tar_listing(tmp_path: Path) -> str:
    return (tmp_path / "calls.log.tar").read_text()


def test_exclude_patterns_keep_paths_out_of_the_tarball(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", RSYNC_EXCLUDE=".git  node_modules")
    assert proc.returncode == 0, proc.stderr
    listing = _tar_listing(tmp_path)
    assert "keep.txt" in listing
    assert ".git" not in listing
    assert "node_modules" not in listing


def test_no_exclude_by_default(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert ".git/pack" in _tar_listing(tmp_path)


def test_only_two_files_are_copied_to_the_home(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    copies = [line for line in calls if line.startswith("rsync ")]
    assert len(copies) == 2
    assert "checkout.tar.gz" in copies[0]
    assert ".condor-steps" in copies[1]


def test_job_uses_file_transfer_and_runs_in_scratch(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    sub = (tmp_path / "calls.log.sub").read_text()
    assert "should_transfer_files = YES" in sub
    assert "transfer_input_files = " in sub and "checkout.tar.gz" in sub
    # A tiny checkout needs less than the 20GB floor, given in KiB.
    assert f"request_disk = {20 * 1024 * 1024}" in sub
    assert "periodic_remove = JobStatus == 5" in sub
    run = (tmp_path / "calls.log.run").read_text()
    assert 'scratch=$PWD' in run
    assert "tar -xzf checkout.tar.gz" in run
    assert 'cd "$1"' not in run


def test_disk_request_grows_with_the_checkout_and_headroom(tmp_path):
    # 2 MiB of incompressible data: the request covers the tarball, the unpacked
    # checkout and the headroom, above a floor set below that sum.
    seed = tmp_path / "big"
    seed.write_bytes(os.urandom(2 * 1024 * 1024))
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", REQUEST_DISK="1M",
                   CONDOR_DISK_HEADROOM="1M", BIG_FILE=str(seed))
    assert proc.returncode == 0, proc.stderr
    sub = (tmp_path / "calls.log.sub").read_text()
    disk = int(next(line for line in sub.splitlines() if line.startswith("request_disk")).split()[-1])
    assert 5 * 1024 <= disk < 6 * 1024, disk
    assert "MiB unpacked" in proc.stderr


def test_unreadable_disk_request_is_passed_as_given(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", REQUEST_DISK="lots")
    assert proc.returncode == 0, proc.stderr
    assert "request_disk = lots" in (tmp_path / "calls.log.sub").read_text()


def test_job_deletes_the_tarball_once_it_is_unpacked(tmp_path):
    proc, work = _run_job_script(tmp_path, True, "ls ../checkout.tar.gz > seen.txt 2>&1 || true\n")
    assert proc.returncode == 0, proc.stdout
    assert not (work.parent / "checkout.tar.gz").exists()
    assert "No such file" in (work / "seen.txt").read_text()


def test_held_or_aborted_job_exits_70(tmp_path):
    # No "return value" line in condor.log, and condor_wait itself failed.
    proc, _ = _run(tmp_path, ["a", "b"], STUB_WAIT_RC="1")
    assert proc.returncode == 70
    assert "did not end normally" in proc.stderr


def test_a_job_an_administrator_held_is_submitted_again(tmp_path):
    # gha#2300: "NFS changes (by user condor)" held an mlg job, periodic_remove
    # removed it, and the required check went red.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_RESUBMIT_SECONDS="0", STUB_HOLD_WAITS="1",
        STUB_RV="3", STUB_RV_FROM_WAIT="2",
    )
    assert proc.returncode == 3, proc.stderr
    assert _count(calls, "condor_submit") == 2
    assert _count(calls, "condor_rm") == 0
    assert "NFS changes (by user condor); resubmitting it in 0 s (1 of at most 2)" in proc.stderr
    assert proc.stdout.count("output of attempt 1") == 1
    # The second job's log starts clean, without the first one's eviction.
    assert "the job was evicted" not in proc.stderr
    assert not (tmp_path / "ci" / "42").exists()


def test_a_job_held_every_time_exits_70_after_the_last_resubmission(tmp_path):
    for limit, submits in [("", 3), ("0", 1), ("1", 2)]:
        sub = tmp_path / f"limit{limit}"
        sub.mkdir()
        proc, calls = _run(
            sub, ["a", "b"], CONDOR_RESUBMITS=limit, CONDOR_RESUBMIT_SECONDS="0",
            STUB_HOLD_WAITS="9",
        )
        assert proc.returncode == 70, limit
        assert _count(calls, "condor_submit") == submits, limit
        assert "NFS changes (by user condor)" in proc.stderr
        assert "did not end normally" in proc.stderr
        assert proc.stdout.count(f"output of attempt {submits}") == 1


def test_a_hold_that_is_the_jobs_own_is_not_resubmitted(tmp_path):
    me = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    cases = {
        "disk": {"STUB_HOLD_REASON": "Error from slot1@node: Job has exceeded allocated disk", "STUB_HOLD_CODE": "21"},
        "coded": {"STUB_HOLD_CODE": "26"},
        "removed-by-hand": {"STUB_REMOVED_BY": "via condor_rm (by user condor)"},
        "self": {"STUB_HOLD_REASON": f"via condor_hold (by user {me})"},
        "self-domain": {"STUB_HOLD_REASON": f"via condor_hold (by user {me}@cluster)"},
        "released": {"STUB_RELEASED": "1"},
        # condor_wait gave up on a job still held in the queue: a second one
        # beside it would run the steps twice.
        "still-held": {"STUB_STILL_HELD": "1"},
    }
    for name, env in cases.items():
        sub = tmp_path / name
        sub.mkdir()
        proc, calls = _run(sub, ["a", "b"], CONDOR_RESUBMIT_SECONDS="0", STUB_HOLD_WAITS="1", **env)
        assert proc.returncode == 70, name
        assert _count(calls, "condor_submit") == 1, name


def test_a_resubmission_counts_against_the_wait_limit(tmp_path):
    # The delay before the second submission comes out of its wait.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="15", CONDOR_RESUBMIT_SECONDS="2",
        STUB_HOLD_WAITS="1", STUB_RV="0", STUB_RV_FROM_WAIT="2",
    )
    assert proc.returncode == 0, proc.stderr
    waits = [int(c.split()[2]) for c in calls if c.startswith("condor_wait -wait")]
    assert waits[0] == 900
    assert 880 <= waits[1] <= 898


def test_no_resubmission_without_time_left_for_it(tmp_path):
    for name, env in {
        "wait": {"CONDOR_WAIT_MINUTES": "1"},
        "idle": {"CONDOR_WAIT_MINUTES": "20", "CONDOR_IDLE_MINUTES": "20"},
    }.items():
        sub = tmp_path / name
        sub.mkdir()
        proc, calls = _run(sub, ["a", "b"], CONDOR_RESUBMIT_SECONDS="60", STUB_HOLD_WAITS="1", **env)
        assert proc.returncode == 70, name
        assert _count(calls, "condor_submit") == 1, name
        assert "not resubmitting the held job" in proc.stderr, name


def test_a_failed_resubmission_exits_70(tmp_path):
    # condor_submit's own exit 1 would read as a failing step.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_RESUBMIT_SECONDS="0", STUB_HOLD_WAITS="1",
        STUB_SUBMIT_FAIL_FROM="2",
    )
    assert proc.returncode == 70
    assert _count(calls, "condor_submit") == 2
    assert "resubmitting the job failed" in proc.stderr


def test_a_resubmitted_job_that_never_starts_stays_on_its_head(tmp_path):
    # Moving to the next head would restart the wait limit and the resubmissions.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example b.example", CONDOR_RESUBMIT_SECONDS="0",
        CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1", STUB_Q_STATUSES="2 1", STUB_HOLD_WAITS="2",
    )
    assert proc.returncode == 70, proc.stderr
    assert _count(calls, "condor_submit") == 2
    assert _count(calls, "condor_rm") == 1
    assert "did not start within 20 minutes" in proc.stderr


def test_malformed_resubmit_settings_are_refused(tmp_path):
    for i, env in enumerate([
        {"CONDOR_RESUBMITS": "-1"}, {"CONDOR_RESUBMITS": "two"}, {"CONDOR_RESUBMITS": "100"},
        {"CONDOR_RESUBMIT_SECONDS": "1.5"}, {"CONDOR_RESUBMIT_SECONDS": "60s"},
        {"CONDOR_RESUBMIT_SECONDS": "601"},
    ]):
        sub = tmp_path / str(i)
        sub.mkdir()
        proc, calls = _run(sub, ["a", "b"], **env)
        assert proc.returncode == 64, env
        assert calls == [], env


def test_wait_limit_is_passed_to_condor_wait_and_a_late_job_is_removed(tmp_path):
    # condor_wait -wait expired with no "return value" line: the job is removed
    # and the script exits 70, so the action reruns the steps on the runner.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="15", STUB_WAIT_RC="1"
    )
    assert proc.returncode == 70
    assert "condor_wait -wait 900 condor.log" in calls
    assert "condor_rm 77" in calls
    assert "did not end within 15 minutes" in proc.stderr


def test_a_late_job_is_explained_in_the_log_before_it_is_removed(tmp_path):
    # gha#2041: the queue entry is gone after condor_rm, so the analysis, the
    # pool totals and the tail of condor.log are printed first.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="15", STUB_WAIT_RC="1"
    )
    assert proc.returncode == 70
    assert "condor_q -better-analyze 77" in calls
    assert "condor_status -total" in calls
    assert calls.index("condor_q -better-analyze 77") < calls.index("condor_rm 77")
    assert "no machine matches the requirements" in proc.stderr
    assert "pool totals: 0 machines available" in proc.stderr
    assert "--- tail of condor.log" in proc.stderr


def test_a_failing_diagnostic_does_not_stop_the_fallback(tmp_path):
    # condor_q failing must not skip condor_status, condor_rm or exit 70.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="15", STUB_WAIT_RC="1", STUB_Q_RC="3"
    )
    assert proc.returncode == 70
    assert "condor_status -total" in calls
    assert "condor_rm 77" in calls
    assert "did not end within 15 minutes" in proc.stderr


def test_long_diagnostics_are_cut_and_do_not_stop_the_fallback(tmp_path):
    # head closes the pipe after 150 lines and the group gets SIGPIPE; under
    # set -eo pipefail the script must still remove the job and exit 70.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="15", STUB_WAIT_RC="1", STUB_Q_LINES="400"
    )
    assert proc.returncode == 70
    assert "condor_rm 77" in calls
    lines = proc.stderr.splitlines()
    assert "399" not in lines
    assert "did not end normally" in proc.stderr


def test_no_diagnostics_for_a_job_that_ended_or_without_a_limit(tmp_path):
    ended, ended_calls = _run(tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="15", STUB_RV="0")
    assert ended.returncode == 0, ended.stderr
    assert _count(ended_calls, "condor_q") == 0
    sub = tmp_path / "unbounded"
    sub.mkdir()
    proc, calls = _run(sub, ["a", "b"], STUB_WAIT_RC="1")
    assert proc.returncode == 70
    assert _count(calls, "condor_q") == 0
    assert _count(calls, "condor_status") == 0


def test_no_wait_limit_by_default(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_WAIT_RC="1")
    assert proc.returncode == 70
    assert "condor_wait condor.log" in calls
    # condor_wait itself failed, so the job may still be queued, and the run
    # ends here with nobody waiting for it: it is removed.
    assert calls.count("condor_rm 77") == 1


def test_wait_limit_does_not_remove_a_job_that_ended(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="08", STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert "condor_wait -wait 480 condor.log" in calls
    assert _count(calls, "condor_rm") == 0


def test_wait_limit_does_not_remove_a_job_that_ended_without_a_value(tmp_path):
    # condor_wait returned 0 (the job ended, e.g. aborted) with no return
    # value: exit 70 without condor_rm or the timeout wording.
    proc, calls = _run(tmp_path, ["a", "b"], CONDOR_WAIT_MINUTES="15")
    assert proc.returncode == 70
    assert _count(calls, "condor_rm") == 0
    assert "did not end within" not in proc.stderr


def test_a_job_still_idle_after_the_idle_limit_is_explained_and_removed(tmp_path):
    # gha#2085: the job never started, so the runner takes over after the
    # idle limit instead of waiting until the job timeout.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1",
        STUB_Q_STATUS="1",
    )
    assert proc.returncode == 70
    assert "condor_wait -wait 1200 condor.log" in calls
    assert "condor_q 77 -af JobStatus" in calls
    assert calls.index("condor_q -better-analyze 77") < calls.index("condor_rm 77")
    assert _count(calls, "condor_wait") == 1
    assert "did not start within 20 minutes" in proc.stderr
    assert "no machine matches the requirements" in proc.stderr


def test_a_job_that_started_is_not_removed_by_the_idle_limit(tmp_path):
    # Running (JobStatus 2) when the idle limit passes: wait on, unbounded.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1",
        STUB_Q_STATUS="2", STUB_RV="0",
    )
    assert proc.returncode == 0, proc.stderr
    assert "condor_wait -wait 1200 condor.log" in calls
    assert "condor_wait condor.log" in calls
    assert _count(calls, "condor_rm") == 0


def test_an_evicted_job_is_not_removed_as_never_started(tmp_path):
    # gha#2488: a desktop pool's PREEMPT policy evicted a running render, which
    # put it back in the queue (JobStatus 1). Its execute event (001) shows it
    # started, so the idle limit leaves it to the wait limit.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1",
        STUB_QUEUE_LOG="1", STUB_Q_STATUS="1", STUB_RV="0", STUB_RV_FROM_WAIT="2",
        STUB_RESOURCES="evicted",
    )
    assert proc.returncode == 0, proc.stderr
    assert "did not start within" not in proc.stderr
    assert _count(calls, "condor_rm") == 0
    assert "condor_wait condor.log" in calls
    assert "evicted 1 time(s) and restarted from the beginning" in proc.stderr


def test_an_eviction_reports_its_reason(tmp_path):
    # Only the eviction's Reason line counts, not an abort's.
    proc, _ = _run(
        tmp_path, ["a", "b"], STUB_RV="0", STUB_RESOURCES="evicted",
        STUB_EVICT_REASON="PREEMPT expression evaluated to True",
    )
    assert proc.returncode == 0, proc.stderr
    assert "evicted 1 time(s) and restarted from the beginning (1 PREEMPT expression evaluated to True)" in proc.stderr


def test_a_never_started_job_still_idle_is_removed_even_with_a_log(tmp_path):
    # A submit event alone is not a start: the idle limit still applies.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1",
        STUB_Q_STATUS="1", STUB_SUBMIT_ONLY_LOG="1",
    )
    assert proc.returncode == 70
    assert "did not start within 20 minutes" in proc.stderr
    assert "condor_rm 77" in calls


def test_an_unknown_job_status_does_not_remove_the_job(tmp_path):
    # condor_q failing says nothing about the job, so it is not removed.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1",
        STUB_Q_RC="3", STUB_Q_STATUS="", STUB_RV="0",
    )
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_rm") == 0


def test_the_wait_limit_still_counts_from_submission(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_IDLE_MINUTES="20", CONDOR_WAIT_MINUTES="90",
        STUB_WAIT_RC="1", STUB_Q_STATUS="2",
    )
    assert proc.returncode == 70
    assert "condor_wait -wait 4200 condor.log" in calls
    assert "condor_rm 77" in calls
    assert "did not end within 90 minutes" in proc.stderr


def test_a_job_that_ends_inside_the_idle_window_is_waited_for_once(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], CONDOR_IDLE_MINUTES="20", STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_wait") == 1
    assert _count(calls, "condor_q") == 0


def test_no_idle_limit_by_default(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert calls.count("condor_wait condor.log") == 1


def test_malformed_idle_limit_is_refused(tmp_path):
    for bad in ["0", "-5", "1.5", "ten"]:
        sub = tmp_path / bad.replace(".", "_")
        sub.mkdir()
        proc, calls = _run(sub, ["a", "b"], CONDOR_IDLE_MINUTES=bad)
        assert proc.returncode == 64, bad
        assert calls == [], bad


def test_malformed_wait_limit_is_refused(tmp_path):
    for bad in ["0", "00", "000", "-5", "1.5", "ten", "15 "]:
        sub = tmp_path / bad.replace(" ", "_").replace(".", "_")
        sub.mkdir()
        proc, calls = _run(sub, ["a", "b"], CONDOR_WAIT_MINUTES=bad)
        assert proc.returncode == 64, bad
        assert calls == [], bad


def test_ssh_key_with_whitespace_is_refused(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], CONDOR_SSH_KEY="/tmp/my key")
    assert proc.returncode == 64
    assert calls == []


def test_output_paths_that_break_the_submit_file_or_leave_the_checkout_are_refused(
    tmp_path,
):
    bad = [
        "my site",
        "_site,my site",
        'a"b',
        "a'b",
        "a\\b",
        "/etc",
        "..",
        "../up",
        "a/..",
        "a/../b",
        "_site,/abs",
    ]
    for i, output in enumerate(bad):
        run_dir = tmp_path / str(i)
        run_dir.mkdir()
        proc, calls = _run(run_dir, ["a", "b"], CONDOR_OUTPUT=output)
        assert proc.returncode == 64, output
        assert "CONDOR_OUTPUT" in proc.stderr, output
        assert calls == [], output


def test_output_paths_inside_the_checkout_are_accepted(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_OUTPUT="_site,docs/out,a..b")
    assert proc.returncode != 64, proc.stderr
    assert "CONDOR_OUTPUT must" not in proc.stderr
    assert "must stay inside" not in proc.stderr


def _arguments(tmp_path: Path) -> str:
    sub = (tmp_path / "calls.log.sub").read_text().splitlines()
    return next(line for line in sub if line.startswith("arguments = "))


def test_no_image_submits_only_the_run_dir(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert _arguments(tmp_path).strip() == "arguments ="


def test_image_is_passed_to_the_job_and_used_by_the_run_script(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_IMAGE="/c/lds-ci.sif")
    assert proc.returncode == 0, proc.stderr
    assert _arguments(tmp_path).endswith("= /c/lds-ci.sif")
    run = (tmp_path / "calls.log.run").read_text()
    assert "apptainer exec --containall" in run
    assert "--pwd /work --home /work/.home" in run
    # The image's TeX tree is read-only, so LuaLaTeX needs a writable cache (gha#2012).
    assert "--env TEXMFVAR=/tmp --env TEXMFCACHE=/tmp" in run
    # reticulate looks for /uv/python/ in the path of a Python that uv installed.
    installed = re.search(r"--env UV_PYTHON_INSTALL_DIR=(\S+)", run).group(1)
    assert "/uv/python/" in installed + "/"


def test_image_steps_execute_through_apptainer(tmp_path):
    """Run the generated .condor-run.sh with a stub apptainer that execs its command."""
    _run(tmp_path, ["echo one > one.txt", "echo two > two.txt"], STUB_RV="0", CONDOR_IMAGE="/c/x.sif")
    work = tmp_path / "work"
    work.mkdir()
    (work / ".condor-steps").write_text("echo one > one.txt\necho two > two.txt\n")
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "seed.txt").write_text("x")
    subprocess.run(["tar", "-czf", str(work / "checkout.tar.gz"), "-C", str(seed), "."], check=True)
    bin_dir = tmp_path / "abin"
    bin_dir.mkdir()
    _stub(bin_dir / "apptainer", 'echo "$@" >> "$STUB_LOG.app"\nwhile [ "$1" != "/c/x.sif" ]; do shift; done\nshift\nexec "$@"\n')
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(tmp_path / "calls.log")}
    proc = subprocess.run(
        ["bash", str(tmp_path / "calls.log.run"), "/c/x.sif"],
        cwd=work, env=env, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    work = work / "work"
    assert (work / "one.txt").read_text() == "one\n"
    assert (work / "two.txt").read_text() == "two\n"
    assert (tmp_path / "calls.log.app").read_text().count("/c/x.sif") == 2


def test_run_dir_is_removed_after_a_normal_end_even_with_a_failing_step(tmp_path):
    for rv in ("0", "3"):
        case_dir = tmp_path / rv
        case_dir.mkdir()
        _run(case_dir, ["a", "b"], STUB_RV=rv)
        assert not (case_dir / "ci" / "42").exists(), rv


def test_run_dir_is_kept_when_the_job_did_not_end_normally(tmp_path):
    _run(tmp_path, ["a", "b"], STUB_WAIT_RC="1")
    assert (tmp_path / "ci" / "42" / ".condor.sub").exists()


def test_cancelled_run_removes_its_cluster_job_and_directory(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name, body in [("ssh", SSH_STUB), ("rsync", RSYNC_STUB), ("condor_submit", SUBMIT_STUB),
                       ("condor_wait", WAIT_STUB), ("condor_rm", RM_STUB), ("condor_q", Q_STUB)]:
        _stub(bin_dir / name, body)
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    steps_file = tmp_path / "steps.txt"
    steps_file.write_text("a\nb\n")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "RUN_ID": "42",
        "CLUSTER_CI_ROOT": str(tmp_path / "ci"),
        # Never the real default, /academic/dem-courses: a test that wants it
        # passes CONDOR_DESKTOP_ROOT="" itself.
        "CONDOR_DESKTOP_ROOT": str(tmp_path / "desk-ci"),
        "STUB_LOG": str(log),
        "STUB_WAIT_SLEEP": "30",
        "STUB_QUEUED": f"77:{tmp_path}/ci/42/condor.log",
    }
    err_file = tmp_path / "stderr.txt"
    with err_file.open("w") as err:
        proc = subprocess.Popen(
            ["bash", str(SCRIPT), str(checkout), str(steps_file)],
            env=env, stdout=subprocess.DEVNULL, stderr=err, start_new_session=True,
        )
    cluster_id = tmp_path / "ci" / "42" / ".cluster-id"
    for _ in range(100):
        if cluster_id.exists() and cluster_id.read_text().strip():
            break
        time.sleep(0.1)
    os.killpg(proc.pid, signal.SIGTERM)
    proc.wait(timeout=20)
    calls = log.read_text().splitlines()
    assert "condor_rm 77" in calls
    assert not (tmp_path / "ci" / "42").exists()
    assert "events in condor.log (cluster 77)" in err_file.read_text()


ACTION = Path(__file__).resolve().parents[2] / ".github/actions/condor-batch/action.yml"


def _run_action(tmp_path: Path, script_rc: int, **extra):
    import yaml

    action = yaml.safe_load(ACTION.read_text())
    run = next(s["run"] for s in action["runs"]["steps"] if "run" in s)
    script = tmp_path / "stub.sh"
    script.write_text(f"exit {script_rc}\n")
    key = tmp_path / "key"
    key.write_text("k")
    marker = tmp_path / "marker"
    env = {
        **os.environ,
        "STEPS": f"touch {marker}\ntrue",
        "CONDOR_HEAD": "h",
        "WORKDIR": str(tmp_path),
        "SCRIPT": str(script),
        "CONDOR_SSH_KEY": str(key),
        "RUNNER_TEMP": str(tmp_path),
        # The fallback takes a render slot (gha#2062); keep its locks here.
        "SLOT_SCRIPT": str(ACTION.parents[3] / "scripts" / "with-render-slot.sh"),
        "RUNNER_ENVIRONMENT": "self-hosted",
        "RENDER_SLOTS": "1",
        "RENDER_SLOT_DIR": str(tmp_path / "slots"),
        **extra,
    }
    # GitHub runs `shell: bash` as this command line, with errexit on.
    cmd = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", run]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    return proc.returncode, marker.exists()


def test_composite_removes_a_recorded_job_in_an_always_step():
    import yaml

    action = yaml.safe_load(ACTION.read_text())
    steps = action["runs"]["steps"]
    run_env = steps[0]["env"]
    cancel = steps[-1]
    assert cancel["if"] == "always()"
    assert "--cancel" in cancel["run"]
    assert cancel["env"]["CONDOR_STATE_DIR"] == run_env["CONDOR_STATE_DIR"]
    assert run_env["RSYNC_EXCLUDE"] == "${{ inputs.exclude || env.RSYNC_EXCLUDE }}"


def test_composite_reruns_locally_only_for_infrastructure_codes(tmp_path):
    for rc, reruns, final in [(70, True, 0), (71, True, 0), (0, False, 0), (2, False, 2), (3, False, 3), (75, False, 75), (255, False, 255)]:
        case_dir = tmp_path / str(rc)
        case_dir.mkdir()
        code, ran_locally = _run_action(case_dir, rc)
        assert (code, ran_locally) == (final, reruns), rc


def test_composite_never_runs_locally_when_fallback_is_disabled(tmp_path):
    # gha#2108: a render composite passes allow-local-fallback 'false', so on a
    # self-hosted runner a cluster failure fails the step instead of
    # rendering there. A GitHub-hosted runner still falls back.
    for env, rc, final, local in [
        ("self-hosted", 70, 1, False), ("self-hosted", 71, 1, False),
        ("self-hosted", 0, 0, False), ("self-hosted", 2, 2, False),
        ("github-hosted", 70, 0, True), ("github-hosted", 71, 0, True),
    ]:
        case_dir = tmp_path / f"{env}-{rc}"
        case_dir.mkdir()
        code, ran_locally = _run_action(
            case_dir, rc, ALLOW_LOCAL_FALLBACK="false", RUNNER_ENVIRONMENT=env)
        assert (code, ran_locally) == (final, local), (env, rc)


def test_head_list_is_spread_by_run_number(tmp_path):
    for run, expected in (("42", "a.example"), ("43", "b.example")):
        case_dir = tmp_path / run
        case_dir.mkdir()
        _, calls = _run(
            case_dir, ["a", "b"], STUB_RV="0", RUN_ID=run,
            CONDOR_HEAD="a.example,b.example",
        )
        submit_ssh = [c for c in _submits(calls) if " -- " in c and "/ci/" in c]
        assert len(submit_ssh) == 1
        assert expected in submit_ssh[0], (run, submit_ssh)


def test_fallback_head_is_never_chosen_by_the_spreading(tmp_path):
    # gha#2091: whatever the run number, the job starts on a CONDOR_HEAD head.
    for run in ("42", "43"):
        case_dir = tmp_path / run
        case_dir.mkdir()
        _, calls = _run(
            case_dir, ["a", "b"], STUB_RV="0", RUN_ID=run,
            CONDOR_HEAD="a.example", CONDOR_FALLBACK_HEAD="z.example",
        )
        submit_ssh = [c for c in _submits(calls) if " -- " in c and "/ci/" in c]
        assert len(submit_ssh) == 1
        assert "a.example" in submit_ssh[0], (run, submit_ssh)


def test_fallback_head_takes_a_job_idle_everywhere_else(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example",
        CONDOR_FALLBACK_HEAD="z.example",
        CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1", STUB_Q_STATUSES="1 2",
        STUB_RV="0", STUB_RV_FROM_WAIT="2",
    )
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_submit") == 2
    submits = [c for c in _submits(calls) if "/ci/" in c]
    assert "a.example" in submits[0] and "z.example" in submits[-1], submits
    assert "head a.example did not start the job; trying z.example" in proc.stderr


def test_fallback_head_is_tried_once(tmp_path):
    # The retry gets the untried heads as CONDOR_HEAD and no fallback, so the
    # fallback head is not appended a second time.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example",
        CONDOR_FALLBACK_HEAD="z.example",
        CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1", STUB_Q_STATUS="1",
    )
    assert proc.returncode == 70
    assert _count(calls, "condor_submit") == 2


def test_fallback_head_already_listed_is_not_tried_twice(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example z.example",
        CONDOR_FALLBACK_HEAD="z.example",
        CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1", STUB_Q_STATUS="1",
    )
    assert proc.returncode == 70
    assert _count(calls, "condor_submit") == 2


def test_unreachable_head_falls_back_to_the_next(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], STUB_RV="0", STUB_SSH_FAIL_HOST="a.example",
        CONDOR_HEAD="a.example b.example",
    )
    assert proc.returncode == 0, proc.stderr
    assert "a.example did not answer" in proc.stderr
    assert _count(calls, "condor_submit") == 1
    assert any("b.example bash" in c for c in _submits(calls))


def test_a_job_idle_on_one_head_moves_to_the_next(tmp_path):
    # gha#2087: idle on a.example, started on b.example.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example b.example",
        CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1", STUB_Q_STATUSES="1 2",
        STUB_RV="0", STUB_RV_FROM_WAIT="2",
    )
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_submit") == 2
    submits = [c for c in _submits(calls) if "/ci/" in c]
    assert "a.example" in submits[0] and "b.example" in submits[-1], submits
    assert "head a.example did not start the job; trying b.example" in proc.stderr
    assert any("b.example:" in c and "/42-h2/" in c for c in calls), calls
    assert not (tmp_path / "ci" / "42").exists()


def test_no_head_starting_the_job_falls_back_to_the_runner(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example b.example c.example",
        CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1", STUB_Q_STATUS="1",
    )
    assert proc.returncode == 70
    assert _count(calls, "condor_submit") == 3
    assert calls.count("condor_rm 77") == 3
    assert "no cluster head started the job within 20 minutes" in proc.stderr
    assert not any(p.name.startswith("42") for p in (tmp_path / "ci").iterdir())


def test_an_idle_job_with_output_still_moves_to_the_next_head(tmp_path):
    # The first head removed its run directory, so there is nothing to fetch
    # there; the output comes back from the head that ran the job.
    made = _site_stub(tmp_path)
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example b.example",
        CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1", STUB_Q_STATUSES="1 2",
        STUB_RV="0", STUB_RV_FROM_WAIT="2", CONDOR_OUTPUT="_site", STUB_MADE=made,
    )
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_submit") == 2
    assert "could not bring" not in proc.stderr
    assert not any("a.example:" in c and "output.tar.gz" in c for c in calls), calls
    assert (tmp_path / "checkout" / "_site" / "index.html").read_text() == "built"


def test_a_step_exiting_73_is_not_read_as_an_idle_job(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="a.example b.example", STUB_RV="73",
    )
    assert proc.returncode == 1
    assert _count(calls, "condor_submit") == 1


def test_queue_time_is_logged_with_the_head(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_QUEUE_LOG="1")
    assert proc.returncode == 0, proc.stderr
    assert "started the job after 200 s in the queue" in proc.stderr


def test_resource_use_is_logged_against_the_request(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_RESOURCES="1")
    assert proc.returncode == 0, proc.stderr
    assert "resources used by the job" in proc.stderr
    assert "Cpus                 :     6.20        4         4" in proc.stderr
    assert "Memory (MB)" in proc.stderr
    tail = proc.stderr.split("resources used by the job", 1)[1]
    assert "..." not in tail.splitlines()[1:4]


def test_an_eviction_table_is_not_read_as_the_jobs_use(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_RESOURCES="evicted")
    assert proc.returncode == 0, proc.stderr
    assert "6.20" in proc.stderr
    assert "9.90" not in proc.stderr


def test_a_removed_jobs_eviction_table_is_not_read_as_its_use(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RESOURCES="evicted-aborted")
    assert proc.returncode == 70, proc.stderr
    assert "resources used by the job" not in proc.stderr


def test_no_resource_table_means_no_resource_line(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    assert "resources used by the job" not in proc.stderr


def test_no_head_answering_exits_70(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], STUB_SSH_RC="255", CONDOR_HEAD="a.example b.example",
    )
    assert proc.returncode == 70
    assert "no cluster head answered" in proc.stderr
    assert _count(calls, "condor_submit") == 0


def _desktop_run(tmp_path: Path, **extra_env: str):
    image = tmp_path / "lds-ci.sif"
    image.write_text("sif")
    # A relative desktop root is under the login home; keep it out of the test's
    # own cwd, and away from the default root, /academic/dem-courses.
    extra_env.setdefault("STUB_SSH_HOME", str(tmp_path))
    extra_env.setdefault("CONDOR_DESKTOP_ROOT", "lds-ci")
    return _run(
        tmp_path, ["a", "b"], STUB_RV="0", CONDOR_HEAD="desk.example:922",
        CONDOR_DESKTOP_HEADS="desk.example", CONDOR_IMAGE_FILE=str(image), **extra_env,
    )


def _submit_lines(tmp_path: Path) -> list[str]:
    return (tmp_path / "calls.log.sub").read_text().splitlines()


def test_desktop_head_uses_its_port_for_ssh_and_rsync(tmp_path):
    proc, calls = _desktop_run(tmp_path)
    assert proc.returncode == 0, proc.stderr
    transfers = [c for c in calls if c.startswith(("ssh ", "rsync "))]
    assert transfers
    assert all("-p 922" in c for c in transfers), transfers
    assert all("desk.example:922" not in c for c in transfers), transfers


def test_desktop_head_requests_the_desktop_pool_and_a_home_relative_root(tmp_path):
    proc, calls = _desktop_run(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "+CSCI_GrpDesktop = True" in _submit_lines(tmp_path)
    assert any("desk.example:lds-ci/42/checkout.tar.gz" in c for c in calls), calls


def test_desktop_head_stages_in_the_shared_course_directory_by_default(tmp_path):
    # Ezra, 2026-11-30 (gha#2247): stage desktop runs in /academic/dem-courses,
    # which every csci-lab machine mounts, not in the NFS login home. The copy
    # fails, and the sweep it triggers is recorded but not run, so nothing here
    # touches a real /academic.
    proc, calls = _desktop_run(tmp_path, CONDOR_DESKTOP_ROOT="", STUB_RSYNC_RC="1",
                               STUB_SSH_FAIL_PATH="/academic/")
    assert proc.returncode == 70
    dest = "desk.example:/academic/dem-courses/lds-ci/42/checkout.tar.gz"
    assert any(dest in c for c in calls if c.startswith("rsync ")), calls
    sweeps = [c for c in calls if c.startswith("ssh ") and " /academic/dem-courses/lds-ci " in c + " "]
    assert sweeps, calls
    assert _count(calls, "condor_submit") == 0


def test_staged_files_are_owner_only(tmp_path):
    # The tarball is a private repository's checkout in a shared directory.
    proc, calls = _desktop_run(tmp_path)
    assert proc.returncode == 0, proc.stderr
    copies = [c for c in calls if c.startswith("rsync ") and "desk.example:" in c.split()[-1]]
    assert len(copies) == 3, calls
    for call in copies:
        assert "--rsync-path=umask 077 && rsync" in call, call
        assert "--chmod=D700,F600" in call, call
    # The run directory, its root and the files the head writes are owner-only
    # too, under the permissive umask _run sets.
    modes = dict(line.split(" ", 1)[::-1] for line in
                 (tmp_path / "calls.log.modes").read_text().splitlines())
    assert modes == {".": "700", "..": "700", ".condor.sub": "600",
                     ".condor-run.sh": "700", ".head": "600"}, modes


def test_desktop_job_sweeps_the_old_home_root(tmp_path):
    # Ezra, 2026-11-30: do not flood the home directory again, and leave no
    # orphan jobs. Runs left in ~/lds-ci before the move are still swept.
    old = tmp_path / "lds-ci"
    gone = _old_run_dir(old, "1")
    orphan = _old_run_dir(old, "3", "28183")
    proc, calls = _desktop_run(tmp_path, CONDOR_DESKTOP_ROOT="new-ci",
                               STUB_QUEUED=_queued(orphan, "28183"))
    assert proc.returncode == 0, proc.stderr
    assert "condor_rm 28183" in calls
    assert not gone.exists() and not orphan.exists()
    assert _trash_gone(old)


def test_cluster_head_does_not_sweep_a_home_root(tmp_path):
    old = tmp_path / "lds-ci"
    kept = _old_run_dir(old, "1")
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", STUB_SSH_HOME=str(tmp_path))
    assert proc.returncode == 0, proc.stderr
    assert kept.exists()


def test_desktop_head_transfers_the_image_with_the_job(tmp_path):
    proc, calls = _desktop_run(tmp_path, CONDOR_IMAGE="/cluster/home/x/lds-ci.sif")
    assert proc.returncode == 0, proc.stderr
    assert any("desk.example:lds-ci/42/lds-ci.sif" in c for c in calls), calls
    lines = _submit_lines(tmp_path)
    transfer = next(line for line in lines if line.startswith("transfer_input_files"))
    assert transfer.endswith("/lds-ci.sif")
    assert "arguments = lds-ci.sif" in lines
    run = (tmp_path / "calls.log.run").read_text()
    assert '"$scratch/$img"' in run


def test_cluster_head_ignores_the_image_file_and_the_desktop_pool(tmp_path):
    image = tmp_path / "lds-ci.sif"
    image.write_text("sif")
    proc, calls = _run(
        tmp_path, ["a", "b"], STUB_RV="0", CONDOR_HEAD="a.example",
        CONDOR_IMAGE="/c/x.sif", CONDOR_IMAGE_FILE=str(image),
    )
    assert proc.returncode == 0, proc.stderr
    assert "+CSCI_GrpDesktop = True" not in _submit_lines(tmp_path)
    assert "arguments = /c/x.sif" in _submit_lines(tmp_path)
    assert not any("lds-ci.sif" in c for c in calls if c.startswith("rsync "))


def test_a_cluster_head_after_a_desktop_head_still_gets_the_image(tmp_path):
    # gha#2488: the desktop head cleared the exported CONDOR_IMAGE, so the
    # retry on the next head ran its steps on the host with no image.
    image = tmp_path / "lds-ci.sif"
    image.write_text("sif")
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="desk.example:922 a.example",
        CONDOR_DESKTOP_HEADS="desk.example", CONDOR_DESKTOP_ROOT="lds-ci",
        STUB_SSH_HOME=str(tmp_path), CONDOR_IMAGE="/c/x.sif",
        CONDOR_IMAGE_FILE=str(image), CONDOR_IDLE_MINUTES="20", STUB_WAIT_RC="1",
        STUB_Q_STATUSES="1 2", STUB_RV="0", STUB_RV_FROM_WAIT="2",
    )
    assert proc.returncode == 0, proc.stderr
    assert "trying a.example" in proc.stderr
    lines = _submit_lines(tmp_path)
    assert "+CSCI_GrpDesktop = True" not in lines
    assert "arguments = /c/x.sif" in lines


def test_unreadable_desktop_image_file_exits_70(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="desk.example:922",
        CONDOR_DESKTOP_HEADS="desk.example", CONDOR_IMAGE_FILE=str(tmp_path / "missing.sif"),
    )
    assert proc.returncode == 70
    assert _count(calls, "condor_submit") == 0


def test_unreachable_desktop_head_falls_back_with_its_port_probed(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], STUB_RV="0", STUB_SSH_FAIL_HOST="a.example",
        CONDOR_HEAD="a.example desk.example:922", CONDOR_DESKTOP_HEADS="desk.example",
    )
    assert proc.returncode == 0, proc.stderr
    probe = next(c for c in calls if "ConnectTimeout" in c and "desk.example" in c)
    assert "-p 922" in probe, probe


def _site_stub(tmp_path: Path) -> str:
    """Stand in for the job's output: wait stub drops output.tar.gz in the run dir."""
    site = tmp_path / "made" / "_site"
    site.mkdir(parents=True)
    (site / "index.html").write_text("built")
    return str(tmp_path / "made")


def test_no_output_path_returns_nothing(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0")
    assert proc.returncode == 0, proc.stderr
    sub = (tmp_path / "calls.log.sub").read_text()
    assert 'transfer_output_files = ""' in sub
    assert "CONDOR_OUTPUT" not in sub


def test_output_path_is_returned_by_file_transfer_and_unpacked(tmp_path):
    made = _site_stub(tmp_path)
    proc, calls = _run(
        tmp_path, ["a", "b"], STUB_RV="0", CONDOR_OUTPUT="_site", STUB_MADE=made
    )
    assert proc.returncode == 0, proc.stderr
    sub = (tmp_path / "calls.log.sub").read_text()
    assert "transfer_output_files = output.tar.gz" in sub
    assert 'environment = "CONDOR_OUTPUT=_site"' in sub
    assert (tmp_path / "checkout" / "_site" / "index.html").read_text() == "built"
    # The one extra rsync is the fetch, and the run directory is removed after it.
    assert _count(calls, "rsync ") == 3
    assert not (tmp_path / "ci" / "42").exists()


def _pack(tmp_path: Path, output: str, step: str) -> list[str]:
    """Run the generated .condor-run.sh directly and list what output.tar.gz holds."""
    _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_OUTPUT=output)
    work = tmp_path / "scratch"
    work.mkdir()
    (work / ".condor-steps").write_text(step + "\n")
    seed = tmp_path / "seed"
    seed.mkdir()
    subprocess.run(["tar", "-czf", str(work / "checkout.tar.gz"), "-C", str(seed), "."], check=True)
    env = {**os.environ, "CONDOR_OUTPUT": output}
    proc = subprocess.run(
        ["bash", str(tmp_path / "calls.log.run")], cwd=work, env=env,
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    listing = subprocess.run(
        ["tar", "-tzf", str(work / "output.tar.gz")], capture_output=True, text=True, check=True,
    )
    return sorted(line for line in listing.stdout.splitlines() if not line.endswith("/"))


def test_several_output_paths_are_packed_together(tmp_path):
    step = "mkdir _site _freeze && echo a > _site/i.html && echo b > _freeze/p.json"
    assert _pack(tmp_path, "_site,_freeze", step) == ["_freeze/p.json", "_site/i.html"]


def test_a_missing_output_path_is_skipped_and_the_rest_returned(tmp_path):
    step = "mkdir _site && echo a > _site/i.html"
    assert _pack(tmp_path, "_site,_freeze", step) == ["_site/i.html"]


def test_no_output_path_made_packs_an_empty_tarball(tmp_path):
    assert _pack(tmp_path, "_site,_freeze", "true") == []


def test_output_is_returned_even_when_a_step_fails(tmp_path):
    made = _site_stub(tmp_path)
    proc, _ = _run(
        tmp_path, ["a", "b"], STUB_RV="3", CONDOR_OUTPUT="_site", STUB_MADE=made
    )
    assert proc.returncode == 3, proc.stderr
    assert (tmp_path / "checkout" / "_site" / "index.html").exists()
    assert not (tmp_path / "ci" / "42").exists()


def test_failed_fetch_of_the_output_exits_70(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_OUTPUT="_site")
    assert proc.returncode == 70
    assert "could not bring _site back" in proc.stderr


def test_jobs_of_one_run_get_different_run_directories(tmp_path):
    dirs = set()
    for job in ("render-solution", "render-assign"):
        case_dir = tmp_path / job
        case_dir.mkdir()
        proc, calls = _run(
            case_dir, ["a", "b"], STUB_RV="0", RUN_ID="",
            GITHUB_RUN_ID="9001", GITHUB_JOB=job, GITHUB_RUN_ATTEMPT="1",
        )
        assert proc.returncode == 0, proc.stderr
        copied = [c for c in calls if c.startswith("rsync") and c.endswith(".condor-steps")]
        assert len(copied) == 1
        dirs.add(copied[0].rsplit(":", 1)[1].split("/ci/", 1)[1])
    assert len(dirs) == 2, dirs


# gha#2093: with several heads, each head's queue decides the order.
SLOT = "8:16384:52428800"  # 2 copies of the default 4 CPU, 8GB, 20GB request


def _head_run(tmp_path: Path, **extra_env: str):
    return _run(tmp_path, ["a", "b"], STUB_RV="0", **extra_env)


def test_a_head_with_room_is_chosen_over_the_spread_order(tmp_path):
    # Run 42 starts the spread at a.example, but only b.example has room.
    proc, calls = _head_run(
        tmp_path, CONDOR_HEAD="a.example b.example",
        STUB_IDLE="a.example=5", STUB_SLOTS=f"b.example:{SLOT}",
    )
    assert proc.returncode == 0, proc.stderr
    submits = [c for c in _submits(calls) if "/ci/" in c]
    assert len(submits) == 1 and "b.example" in submits[0], submits
    assert "head a.example: 5 idle job(s) in the queue; 0 copies" in proc.stderr
    assert "head b.example: 0 idle job(s) in the queue; 2 copies" in proc.stderr
    assert "chose head b.example (order: b.example a.example)" in proc.stderr


def test_fit_counts_copies_of_the_request_not_free_slots(tmp_path):
    # b.example has more free slots, but none fits 4 CPUs; a.example's one
    # slot fits two copies against one idle job.
    proc, _ = _head_run(
        tmp_path, RUN_ID="43", CONDOR_HEAD="a.example b.example",
        STUB_IDLE="a.example=1",
        STUB_SLOTS=f"a.example:{SLOT} b.example:2:65536:99999999 b.example:3:65536:99999999",
    )
    assert proc.returncode == 0, proc.stderr
    assert "head b.example: 0 idle job(s) in the queue; 0 copies" in proc.stderr
    assert "chose head a.example (order: a.example b.example)" in proc.stderr


def test_a_bare_memory_request_is_read_as_megabytes(tmp_path):
    proc, _ = _head_run(
        tmp_path, CONDOR_HEAD="a.example b.example", REQUEST_MEMORY="16384",
        STUB_SLOTS=f"b.example:{SLOT}",
    )
    assert proc.returncode == 0, proc.stderr
    assert "head b.example: 0 idle job(s) in the queue; 1 copies" in proc.stderr


def test_more_room_wins_and_ties_keep_the_order(tmp_path):
    proc, _ = _head_run(
        tmp_path, CONDOR_HEAD="a.example b.example c.example",
        STUB_SLOTS=f"a.example:{SLOT} b.example:{SLOT} b.example:{SLOT} c.example:{SLOT}",
    )
    assert proc.returncode == 0, proc.stderr
    assert "(order: b.example a.example c.example)" in proc.stderr


def test_a_fallback_head_with_room_goes_first(tmp_path):
    proc, calls = _head_run(
        tmp_path, CONDOR_HEAD="a.example", CONDOR_FALLBACK_HEAD="z.example",
        STUB_SLOTS=f"z.example:{SLOT}",
    )
    assert proc.returncode == 0, proc.stderr
    assert "chose head z.example (order: z.example a.example)" in proc.stderr


def test_without_room_anywhere_the_fallback_stays_last(tmp_path):
    proc, _ = _head_run(
        tmp_path, CONDOR_HEAD="a.example", CONDOR_FALLBACK_HEAD="z.example",
        STUB_IDLE="z.example=3", STUB_SLOTS=f"z.example:{SLOT}",
    )
    assert proc.returncode == 0, proc.stderr
    assert "chose head a.example (order: a.example z.example)" in proc.stderr


def test_a_head_whose_queue_cannot_be_read_keeps_its_place(tmp_path):
    proc, _ = _head_run(
        tmp_path, CONDOR_HEAD="a.example b.example c.example",
        STUB_Q_FAIL_HOST="a.example", STUB_SLOTS=f"c.example:{SLOT}",
    )
    assert proc.returncode == 0, proc.stderr
    assert "head a.example: queue could not be read" in proc.stderr
    assert "(order: c.example a.example b.example)" in proc.stderr


def test_one_head_is_not_probed(tmp_path):
    proc, calls = _head_run(tmp_path, CONDOR_HEAD="a.example")
    assert proc.returncode == 0, proc.stderr
    assert not any("-af ClusterId" in c for c in calls)
    assert "chose head" not in proc.stderr


def test_a_head_that_reports_too_slowly_keeps_its_place(tmp_path):
    proc, _ = _head_run(
        tmp_path, CONDOR_HEAD="a.example b.example c.example",
        CONDOR_PROBE_SECONDS="1", STUB_Q_SLOW_HOST="a.example",
        STUB_SLOTS=f"c.example:{SLOT}",
    )
    assert proc.returncode == 0, proc.stderr
    assert "head a.example did not report within 1s" in proc.stderr
    assert "(order: c.example a.example b.example)" in proc.stderr


NODES = "c-0-0.cluster.cs.wwu.edu, c-0-1.cluster.cs.wwu.edu\r\nc-0-2.cluster.cs.wwu.edu\n"
NOT_NODES = " && ".join(f'Machine != "c-0-{i}.cluster.cs.wwu.edu"' for i in range(3))


def test_excluded_nodes_become_the_jobs_requirements(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_EXCLUDE_NODES=NODES)
    assert proc.returncode == 0, proc.stderr
    assert f"requirements = {NOT_NODES}" in _submit_lines(tmp_path)
    assert "will not run on c-0-0.cluster.cs.wwu.edu c-0-1" in proc.stderr


def test_no_requirements_without_excluded_nodes(tmp_path):
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_EXCLUDE_NODES=" \n")
    assert proc.returncode == 0, proc.stderr
    assert not [line for line in _submit_lines(tmp_path) if line.startswith("requirements")]
    assert "will not run on" not in proc.stderr


def test_excluded_nodes_are_left_out_of_the_free_slots(tmp_path):
    proc, calls = _head_run(tmp_path, CONDOR_HEAD="a.example b.example", CONDOR_EXCLUDE_NODES=NODES)
    assert proc.returncode == 0, proc.stderr
    probes = [c for c in calls if c.startswith("condor_status") and "Cpus Memory Disk" in c]
    assert len(probes) == 2
    assert all(f'State == "Unclaimed" && ({NOT_NODES})' in c for c in probes)


def test_the_next_head_excludes_the_same_nodes(tmp_path):
    # Both heads leave the job idle, so the submit file read here is the second's.
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="h1 h2", CONDOR_IDLE_MINUTES="1",
        STUB_WAIT_RC="1", STUB_Q_STATUS="1", CONDOR_EXCLUDE_NODES=NODES,
    )
    assert proc.returncode == 70, proc.stderr
    assert _count(calls, "condor_submit") == 2
    assert f"requirements = {NOT_NODES}" in _submit_lines(tmp_path)


def test_a_node_name_that_would_exclude_nothing_is_refused(tmp_path):
    for i, bad in enumerate(["c-0-0", "c-0-*.cs.wwu.edu", 'a.b"||True', "a.b.", "$(id).x.y"]):
        case_dir = tmp_path / str(i)
        case_dir.mkdir()
        proc, calls = _run(case_dir, ["a", "b"], STUB_RV="0", CONDOR_EXCLUDE_NODES=f"ok.example.org {bad}")
        assert proc.returncode == 64, bad
        assert f"full machine names, such as c-0-0.cluster.cs.wwu.edu: {bad}" in proc.stderr
        assert calls == []


def test_composite_passes_the_excluded_nodes():
    import yaml

    action = yaml.safe_load(ACTION.read_text())
    run_env = action["runs"]["steps"][0]["env"]
    assert run_env["CONDOR_EXCLUDE_NODES"] == "${{ inputs.exclude-nodes || env.CONDOR_EXCLUDE_NODES }}"
    assert action["inputs"]["exclude-nodes"]["default"] == ""


def test_every_cluster_job_reads_the_excluded_nodes_variable():
    import yaml

    repo = ACTION.parents[3]
    actions = [*repo.glob("*/action.yml"), *repo.glob(".github/actions/*/action.yml")]
    senders = {"condor-batch"} | {
        path.parent.name for path in actions if "/condor-batch@" in path.read_text()}
    assert {"pkgdown", "preview", "quarto-publish", "student-copy-render"} <= senders

    found = []
    for path in sorted((repo / ".github/workflows").glob("*.yml")):
        doc = yaml.safe_load(path.read_text())
        if "workflow_call" not in (doc.get(True) or {}):
            continue
        for name, job in doc["jobs"].items():
            used = {s.get("uses", "").split("@")[0].rsplit("/", 1)[-1] for s in job.get("steps", [])}
            if used & senders:
                found.append(f"{path.stem}/{name}")
                assert (job.get("env") or {}).get("CONDOR_EXCLUDE_NODES") == (
                    "${{ vars.CI_CLUSTER_EXCLUDE_NODES }}"), found[-1]
    assert {
        "pkgdown/build", "preview/build", "preview/parts", "quarto-publish/build",
        "r-cmd-check/R-CMD-check-cluster", "test-coverage/test-coverage-cluster",
    } <= set(found)


TOKEN = "ghs_faketoken"


def test_the_token_reaches_the_job_as_an_owner_only_file(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_GITHUB_TOKEN=TOKEN)
    assert proc.returncode == 0, proc.stderr
    run_dir = tmp_path / "ci" / "42"
    inputs = next(line for line in _submit_lines(tmp_path) if line.startswith("transfer_input_files"))
    assert inputs.endswith(f"/.condor-steps, {run_dir}/.github-token")
    assert (tmp_path / "calls.log.token").read_text() == f"600 {TOKEN}\n"
    # A command line, a log or a submit file would show the token to others.
    for text in ["\n".join(calls), proc.stdout, proc.stderr, "\n".join(_submit_lines(tmp_path)),
                 (tmp_path / "calls.log.run").read_text()]:
        assert TOKEN not in text


def test_a_desktop_job_gets_the_image_and_the_token(tmp_path):
    proc, _ = _desktop_run(tmp_path, CONDOR_GITHUB_TOKEN=TOKEN)
    assert proc.returncode == 0, proc.stderr
    inputs = next(line for line in _submit_lines(tmp_path) if line.startswith("transfer_input_files"))
    names = [part.rsplit("/", 1)[-1] for part in inputs.split(", ")]
    assert names == ["checkout.tar.gz", ".condor-steps", "lds-ci.sif", ".github-token"]


def test_no_token_file_without_a_token(tmp_path):
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_GITHUB_TOKEN="")
    assert proc.returncode == 0, proc.stderr
    assert not any(".github-token" in c for c in calls)
    assert not any(".github-token" in line for line in _submit_lines(tmp_path))


def test_no_exit_leaves_the_token_on_the_head(tmp_path):
    cases = {
        "ended abnormally": (70, {}),
        "checkout did not unpack": (70, {"STUB_RV": "74", "CONDOR_OUTPUT": "_site"}),
        "disk full before the submission": (1, {"STUB_BLOCK": "hostname .waiter"}),
        "disk full after the submission": (1, {"STUB_BLOCK": "condor_submit .cluster-id"}),
        "submission failed": (1, {"STUB_SUBMIT_FAIL_FROM": "1"}),
        "resubmission failed": (70, {
            "STUB_SUBMIT_FAIL_FROM": "2", "STUB_HOLD_WAITS": "1", "CONDOR_OUTPUT": "_site",
            "CONDOR_RESUBMITS": "1", "CONDOR_RESUBMIT_SECONDS": "0"}),
        # The cluster's trouble, so 70 and not a step's 1.
        "disk full before a resubmission": (70, {
            "STUB_BLOCK": "condor_submit .github-token", "STUB_HOLD_WAITS": "1",
            "CONDOR_RESUBMITS": "1", "CONDOR_RESUBMIT_SECONDS": "0"}),
        # The shell that waited is gone, so only the cleanup can remove the token.
        "connection lost, queue unreadable": (70, {"STUB_SSH_DROPS": "1", "STUB_Q_ID_RC": "1"}),
    }
    for name, (code, env) in cases.items():
        case_dir = tmp_path / name.replace(" ", "-").replace(",", "")
        case_dir.mkdir()
        proc, _ = _run(case_dir, ["a", "b"], CONDOR_GITHUB_TOKEN=TOKEN, **env)
        run_dir = case_dir / "ci" / "42"
        assert proc.returncode == code, (name, proc.stderr)
        # The directory is kept, so only an explicit removal takes the token away.
        assert (run_dir / "checkout.tar.gz").exists(), (name, proc.stderr)
        assert not (run_dir / ".github-token").exists(), name


def test_a_connection_lost_during_the_submission_keeps_the_token(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], STUB_RV="0", STUB_LOSE_OUTPUT="1", STUB_SUBMIT_ONLY_LOG="1",
        CONDOR_RECONNECT_MINUTES="1", CONDOR_GITHUB_TOKEN=TOKEN)
    assert proc.returncode == 0, proc.stderr
    assert _count(calls, "condor_submit") == 1
    assert (tmp_path / "calls.log.waited").read_text() == "token\n"


def test_the_token_is_never_a_file_on_the_runner(tmp_path):
    packs = tmp_path / "tmp"
    packs.mkdir()
    seen = tmp_path / "seen"
    proc, calls = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_GITHUB_TOKEN=TOKEN,
                       TMPDIR=str(packs), STUB_LIST_TMP=str(seen))
    assert proc.returncode == 0, proc.stderr
    assert "checkout.tar.gz" in seen.read_text()
    assert "github-token" not in seen.read_text()
    assert not any("github-token" in c or TOKEN in c for c in calls)


def test_a_token_with_shell_characters_arrives_unchanged(tmp_path):
    odd = "a'b\"c $(id) `id` \\d"
    proc, _ = _run(tmp_path, ["a", "b"], STUB_RV="0", CONDOR_GITHUB_TOKEN=odd)
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "calls.log.token").read_text() == f"600 {odd}\n"


def test_the_next_head_gets_the_token_too(tmp_path):
    proc, calls = _run(
        tmp_path, ["a", "b"], CONDOR_HEAD="h1 h2", CONDOR_IDLE_MINUTES="1",
        STUB_WAIT_RC="1", STUB_Q_STATUS="1", CONDOR_GITHUB_TOKEN=TOKEN,
    )
    assert proc.returncode == 70, proc.stderr
    assert _count(calls, "condor_submit") == 2
    assert any("-h2/.github-token" in line for line in _submit_lines(tmp_path))


def test_the_job_gives_its_steps_the_token_and_deletes_the_file(tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / ".github-token").write_text(TOKEN + "\n")
    step = 'echo "$GITHUB_PAT $APPTAINERENV_GITHUB_PAT" > got.txt; ls -A .. > files.txt\n'
    proc, work = _run_job_script(tmp_path, True, step)
    assert proc.returncode == 0, proc.stderr
    assert (work / "got.txt").read_text() == f"{TOKEN} {TOKEN}\n"
    assert ".github-token" not in (work / "files.txt").read_text()
    assert TOKEN not in proc.stdout + proc.stderr


def test_composite_gives_the_token_to_a_local_fallback(tmp_path):
    import yaml

    action = yaml.safe_load(ACTION.read_text())
    assert action["runs"]["steps"][0]["env"]["CONDOR_GITHUB_TOKEN"] == "${{ inputs.github-token }}"
    assert action["inputs"]["github-token"]["default"] == ""
    for name, given, expected in [("with", TOKEN, TOKEN), ("without", "", "callers-own")]:
        case_dir = tmp_path / name
        case_dir.mkdir()
        got = case_dir / "got.txt"
        code, _ = _run_action(case_dir, 70, STEPS=f'echo "$GITHUB_PAT" > {got}\ntrue',
                              CONDOR_GITHUB_TOKEN=given, GITHUB_PAT="callers-own")
        assert code == 0
        assert got.read_text() == expected + "\n"


def test_cluster_jobs_that_install_packages_pass_a_read_only_token():
    import yaml

    repo = ACTION.parents[3]
    composites = {name: repo / name / "action.yml" for name in ("pkgdown", "preview", "quarto-publish")}
    direct = {name: repo / f".github/workflows/{name}.yml" for name in ("r-cmd-check", "test-coverage")}
    for name, path in composites.items():
        batch = [s for s in yaml.safe_load(path.read_text())["runs"]["steps"]
                 if "/condor-batch@" in s.get("uses", "")]
        assert [s["with"]["github-token"] for s in batch] == ["${{ github.token }}"], name
    for path in [*direct.values(), *(repo / f".github/workflows/{name}.yml" for name in composites)]:
        for job_name, job in yaml.safe_load(path.read_text())["jobs"].items():
            uses = {s.get("uses", "").split("@")[0].rsplit("/", 1)[-1]: s for s in job.get("steps", [])}
            if "condor-batch" in uses:
                assert uses["condor-batch"]["with"]["github-token"] == "${{ github.token }}", job_name
            if uses.keys() & {"condor-batch", *composites}:
                assert job["permissions"] == {"contents": "read"}, f"{path.stem}/{job_name}"
