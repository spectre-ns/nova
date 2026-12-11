#!/bin/sh
# Profile the tests' per-test setup and teardown on a CI runner (profiling branch only). Usage: tests/prof/ci-profile.sh OUTDIR
# Every pytest run here is one process (no shards), so each timing is the test's own:
#   targeted-cold      a few chosen tests, every hub built (as CI's jobs do, which start with no snapshot files)
#   targeted-warm1..3  the same tests again, the hubs read from the snapshot files the cold run wrote
#   targeted-cprofile  the same, warm, with a cProfile of each test's setup and teardown
#   shard-cold/-warm   one real shard of the whole suite (NOVA_SHARD=0/128): what a shard process meets, cold and warm
#   cijob-0..3         a CI job's 4 shards (0-3 of 32) at once from no snapshot files, as tests.yml runs them
#   collect            the whole suite collected: how many tests start from which kind of hub
#   restore_bench      ways of putting a prepared hub's database in place, timed on this MongoDB
# then summary.txt over all of it.
set -u
out=$1
mkdir -p "$out/snapshots" "$out/snapshots-shard" "$out/cprofile"
export PYTHONPATH="$(pwd)/tests/prof"
{
  echo "runner: $(nproc) cores, $(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo) MB"
  grep -m1 "model name" /proc/cpuinfo
  python --version
  docker exec nova-test-mongo mongod --version | head -n 1
  echo "NOVA_TEST_DATABASE=$NOVA_TEST_DATABASE"
} >"$out/env.txt" 2>&1

FILES="tests/test_rules.py tests/test_web_comments.py tests/test_dms_control.py"
K="test_agents_are_members_with_sponsors or test_an_agent_needs_a_person_as_sponsor"
K="$K or test_disabling_a_sponsor_disables_their_agents or test_only_a_sponsor_or_admin_may_switch_an_agent_off"
K="$K or test_drafts_cannot_claim_to_be_signed or test_workflow_changes_need_a_different_person_to_approve"
K="$K or test_bad_workflows_are_refused_with_reasons or test_external_models_are_off_unless_the_organization_allows"
K="$K or test_kill_switch_stops_an_agent or test_the_track_detects_tampering"
K="$K or test_the_openteams_overlay_lets_only_the_sbir_analyst_comment or test_the_analyst_is_offered_on_a_batch_it_may_read"
K="$K or test_its_own_at_names_nobody_so_no_notice_is_sent or test_it_answers_only_a_mention_made_of_it_and_still_open"
K="$K or test_its_reply_leaves_a_resolved_thread_resolved"
K="$K or test_the_keeper_is_kept_off_the_approval or test_whoever_sent_a_document_for_review"
K="$K or test_whoever_opened_a_revision_does_not_approve or test_a_return_needs_its_reason"

run() {  # run NAME [env assignments...] -- pytest arguments
  name=$1; shift
  envs=""
  while [ "$1" != "--" ]; do envs="$envs $1"; shift; done
  shift
  start=$(date +%s)
  # shellcheck disable=SC2086
  env NOVA_PROF_OUT="$out/$name.jsonl" $envs timeout 1500 python -m pytest -q -rfE -p no:cacheprovider -p nova_prof \
    --durations=0 --durations-min=0.005 "$@" >"$out/$name.log" 2>&1
  echo "$name: exit $?, $(( $(date +%s) - start ))s"
}

NOVA_PROF_COLLECT="$out/collect.jsonl" python -m pytest --collect-only -q -p no:cacheprovider -p nova_prof tests \
  >"$out/collect.log" 2>&1
echo "collect: $(wc -l <"$out/collect.jsonl") tests"

run targeted-cold NOVA_SNAPSHOTS="$out/snapshots" -- $FILES -k "$K"
for i in 1 2 3; do
  run "targeted-warm$i" NOVA_SNAPSHOTS="$out/snapshots" -- $FILES -k "$K"
done
run targeted-cprofile NOVA_SNAPSHOTS="$out/snapshots" NOVA_PROF_CPROFILE="$out/cprofile" -- $FILES -k "$K"
run shard-cold NOVA_SNAPSHOTS="$out/snapshots-shard" NOVA_SHARD=0/128 -- tests
run shard-warm NOVA_SNAPSHOTS="$out/snapshots-shard" NOVA_SHARD=0/128 -- tests

# what a CI job meets: its 4 shards at once (shards 0-3 of 32, as tests.yml cuts the suite), no snapshot files yet
mkdir -p "$out/snapshots-cijob"
start=$(date +%s)
pids=""
for i in 0 1 2 3; do
  NOVA_PROF_OUT="$out/cijob-$i.jsonl" NOVA_SNAPSHOTS="$out/snapshots-cijob" NOVA_SHARD=$i/32 \
    timeout 1800 python -m pytest -q -rfE -p no:cacheprovider -p nova_prof --durations=30 tests >"$out/cijob-$i.log" 2>&1 &
  pids="$pids $!"
done
for p in $pids; do wait "$p"; echo "cijob shard: exit $?"; done
echo "cijob: $(( $(date +%s) - start ))s"

start=$(date +%s)
timeout 1200 python tests/prof/restore_bench.py "$out/snapshots" "$out/restore_bench.json" >"$out/restore_bench.txt" 2>&1
echo "restore_bench: exit $?, $(( $(date +%s) - start ))s"

python tests/prof/summarize.py "$out" >"$out/summary.txt" 2>&1
echo "summary: exit $?"
exit 0
