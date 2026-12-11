#!/bin/sh
# Run this job's share of the suite on GitHub Actions. Usage: scripts/ci-shards.sh JOB JOBS PER_JOB LOGDIR
# The suite is cut into JOBS * PER_JOB shards; this job runs shards JOB*PER_JOB .. JOB*PER_JOB+PER_JOB-1, at once, against
# the MongoDB in NOVA_TEST_DATABASE (conftest.py reads NOVA_SHARD=i/n and NOVA_SNAPSHOTS). Each shard's output goes to
# LOGDIR/shard-i.log and, when it ends, to the job log. The job fails when any shard does.
# With NOVA_CI_COVERAGE set (a manual run asking for coverage), each shard runs under coverage and writes its data to
# LOGDIR/coverage/cov.<host>.<pid>.<random> (a name without a leading dot, so the artifact upload keeps it).
# This is not scripts/test-parallel.sh: that one shares a laptop between runs, which a runner never needs.
set -u
job=$1; jobs=$2; per=$3; logs=$4
total=$((jobs * per))
mkdir -p "$logs" "$logs/snapshots"
# the hubs the tests start from are built once and shared by this job's shards
snaps=$(cd "$logs/snapshots" && pwd)
pytest="python -m pytest"
if [ -n "${NOVA_CI_COVERAGE:-}" ]; then
  rc=$(cd "$(dirname "$0")/.." && pwd)/.github/coveragerc
  mkdir -p "$logs/coverage"
  COVERAGE_FILE=$(cd "$logs/coverage" && pwd)/cov
  export COVERAGE_FILE
  pytest="python -m coverage run -p --rcfile=$rc -m pytest"
fi
pids=""
for k in $(seq 0 $((per - 1))); do
  i=$((job * per + k))
  NOVA_SHARD=$i/$total NOVA_SNAPSHOTS=$snaps \
    $pytest -q -rfE -p no:cacheprovider tests >"$logs/shard-$i.log" 2>&1 &
  pids="$pids $i:$!"
done
status=0
for entry in $pids; do
  i=${entry%%:*}; p=${entry#*:}
  wait "$p"; rc=$?
  echo "::group::shard $i of $total (exit $rc)"
  cat "$logs/shard-$i.log"
  echo "::endgroup::"
  # 0 is a pass; 5 is a shard that was given no tests
  [ "$rc" -eq 0 ] || [ "$rc" -eq 5 ] || status=1
done
exit $status
