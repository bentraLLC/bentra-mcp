#!/usr/bin/env bash
# Rolls one image onto Azure Container Apps, checks it is healthy, and rolls back to what was
# running when it isn't. Run by deploy.yml; Bentra and bentra-mcp keep identical copies.
# docs/RELEASING.md "Deploy and roll back".
#
# Order: record what every app (and the job) runs now: that is the rollback target. Then the
# migrate job, if any, to completion on the new image (a failure stops here: no app was touched).
# Then each app in order: new revision provisioned, running and healthy; the first app passes the
# public health gate; the others stay up with no restarts for SOAK_SECONDS. Any failure after the
# first app changed puts every changed app and the job back on its recorded image, then checks
# the first app again. Migrations are never reverted (docs/MIGRATIONS.md keeps them compatible).
#
# Environment:
#   RESOURCE_GROUP   resource group of the apps
#   IMAGE            the new image, by digest
#   APPS             container apps in rollout order (space separated); the first serves HEALTH_URL
#   MIGRATE_JOB      optional: a Container Apps job run to completion on IMAGE before any app
#   HEALTH_URL       public base URL of the first app
#   HEALTH_FIELD     the /healthz field naming the build (release or version)
#   EXPECTED         its value for IMAGE
#   READY_PATH       optional: a path that must answer 200 with status ok (/readyz)
#   SHOW_LOGS        true: print a failed revision's console logs (never in a public repository)
#   DRILL_ROLLBACK   true: deploy, then fail on purpose to exercise the rollback
#   AZ, CURL         binaries to call (tests put fakes here)
#   HEALTH_PASSES HEALTH_INTERVAL HEALTH_TIMEOUT REVISION_TIMEOUT POLL_INTERVAL JOB_TIMEOUT
#   SOAK_SECONDS     timings, in seconds (passes: consecutive good checks)
#
# Writes result (deployed, rolled_back, rollback_failed, migrate_failed, drill_rolled_back) and
# baseline to $GITHUB_OUTPUT, and a table to $GITHUB_STEP_SUMMARY. Exit 0 only for deployed and
# drill_rolled_back.
set -euo pipefail

: "${RESOURCE_GROUP:?}" "${IMAGE:?}" "${APPS:?}" "${HEALTH_URL:?}" "${HEALTH_FIELD:?}" "${EXPECTED:?}"
MIGRATE_JOB=${MIGRATE_JOB:-}
READY_PATH=${READY_PATH:-}
SHOW_LOGS=${SHOW_LOGS:-false}
DRILL_ROLLBACK=${DRILL_ROLLBACK:-false}
AZ=${AZ:-az}
CURL=${CURL:-curl}
HEALTH_PASSES=${HEALTH_PASSES:-6}
HEALTH_INTERVAL=${HEALTH_INTERVAL:-20}
HEALTH_TIMEOUT=${HEALTH_TIMEOUT:-600}
REVISION_TIMEOUT=${REVISION_TIMEOUT:-600}
POLL_INTERVAL=${POLL_INTERVAL:-15}
JOB_TIMEOUT=${JOB_TIMEOUT:-900}
SOAK_SECONDS=${SOAK_SECONDS:-60}

read -ra apps <<<"$APPS"
baseline=()   # per app, the image it ran before
updated=()    # indexes of apps this run changed
job_baseline=""
baseline_release=""  # what /healthz named before this run ("" when it didn't answer)

log() { echo "$*" >&2; }
summary() { if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then echo "$*" >>"$GITHUB_STEP_SUMMARY"; fi; }
output() { if [ -n "${GITHUB_OUTPUT:-}" ]; then echo "$1=$2" >>"$GITHUB_OUTPUT"; fi; }
az_() { "$AZ" "$@" --only-show-errors; }
now() { date +%s; }

finish() {  # result, exit code
  output result "$1"
  summary "| Result | **$1** |"
  exit "$2"
}

app_image() {
  az_ containerapp show -n "$1" -g "$RESOURCE_GROUP" --query "properties.template.containers[0].image" -o tsv
}

job_image() {
  az_ containerapp job show -n "$1" -g "$RESOURCE_GROUP" --query "properties.template.containers[0].image" -o tsv
}

# Prints the revision the update created (the current one when the template didn't change).
update_app() {
  az_ containerapp update -n "$1" -g "$RESOURCE_GROUP" --image "$2" \
    --query "properties.latestRevisionName" -o tsv
}

# Provisioned, Healthy, Running, and the app's latest ready revision (single revision mode: the
# one taking traffic).
wait_revision() {
  local app=$1 rev=$2 deadline state prov health running ready
  deadline=$(($(now) + REVISION_TIMEOUT))
  while :; do
    state=$(az_ containerapp revision show -n "$app" -g "$RESOURCE_GROUP" --revision "$rev" \
      --query "[properties.provisioningState, properties.healthState, properties.runningState]" -o tsv | tr '\n' ' ')
    read -r prov health running <<<"$state"
    log "  $app $rev: provisioning=$prov health=$health running=$running"
    if [ "$prov" = Failed ] || [ "$running" = Failed ]; then
      log "::error::$app revision $rev failed to start ($prov/$running)"
      return 1
    fi
    if [ "$prov" = Provisioned ] && [ "$health" = Healthy ] \
      && { [ "$running" = Running ] || [ "$running" = RunningAtMaxScale ]; }; then
      ready=$(az_ containerapp show -n "$app" -g "$RESOURCE_GROUP" --query "properties.latestReadyRevisionName" -o tsv)
      [ "$ready" = "$rev" ] && return 0
      log "  $app: latest ready revision is still $ready"
    fi
    if [ "$(now)" -ge "$deadline" ]; then
      log "::error::$app revision $rev not running and healthy after ${REVISION_TIMEOUT}s"
      return 1
    fi
    sleep "$POLL_INTERVAL"
  done
}

# Every replica of the revision ready, none restarted.
replicas_ok() {
  local app=$1 rev=$2 rows
  rows=$(az_ containerapp replica list -n "$app" -g "$RESOURCE_GROUP" --revision "$rev" \
    --query "[].properties.containers[].[ready, restartCount]" -o tsv)
  if [ -z "$rows" ]; then
    log "::error::$app revision $rev has no replicas"
    return 1
  fi
  if awk -F'\t' '{ if (tolower($1) != "true" || $2 != 0) bad = 1 } END { exit !bad }' <<<"$rows"; then
    log "::error::$app revision $rev: a replica is not ready or has restarted"
    log "$rows"
    return 1
  fi
}

# The build the first app names now, for the rollback's health check.
current_release() {
  "$CURL" -fsS --max-time 10 -A bentra-deploy "$HEALTH_URL/healthz" | jq -r --arg f "$HEALTH_FIELD" '.[$f] // ""'
}

# One check. new: /healthz names EXPECTED (traffic reached the new revision). old: it names the
# build recorded before the rollout (the same one when a running version is deployed again), or
# anything but EXPECTED when that couldn't be read.
healthy_once() {
  local mode=$1 body ready
  body=$("$CURL" -fsS --max-time 10 -A bentra-deploy "$HEALTH_URL/healthz") || { log "  healthz: no answer"; return 1; }
  if ! jq -e --arg f "$HEALTH_FIELD" --arg v "$EXPECTED" --arg m "$mode" --arg b "$baseline_release" \
    '.status == "ok" and (if $m == "new" then .[$f] == $v elif $b != "" then .[$f] == $b else .[$f] != $v end)' <<<"$body" >/dev/null; then
    log "  healthz: $body"
    return 1
  fi
  if [ -n "$READY_PATH" ]; then
    ready=$("$CURL" -fsS --max-time 10 -A bentra-deploy "$HEALTH_URL$READY_PATH") || { log "  $READY_PATH: not ready"; return 1; }
    jq -e '.status == "ok"' <<<"$ready" >/dev/null || { log "  $READY_PATH: $ready"; return 1; }
  fi
}

health_gate() {
  local mode=$1 passes=0 deadline
  deadline=$(($(now) + HEALTH_TIMEOUT))
  while :; do
    if healthy_once "$mode"; then
      passes=$((passes + 1))
      log "  health ($mode): $passes/$HEALTH_PASSES"
      [ "$passes" -ge "$HEALTH_PASSES" ] && return 0
    else
      passes=0
    fi
    if [ "$(now)" -ge "$deadline" ]; then
      log "::error::$HEALTH_URL did not pass $HEALTH_PASSES checks in a row within ${HEALTH_TIMEOUT}s ($mode)"
      return 1
    fi
    sleep "$HEALTH_INTERVAL"
  done
}

show_logs() {
  [ "$SHOW_LOGS" = true ] || return 0
  echo "::group::$1 $2 console logs (last 100 lines)" >&2
  az_ containerapp logs show -n "$1" -g "$RESOURCE_GROUP" --revision "$2" --type console --tail 100 --follow false >&2 || true
  echo "::endgroup::" >&2
}

# Called from an `if`, where bash ignores `set -e`: every step that must succeed says so.
run_migrate() {
  local execution status deadline image
  az_ containerapp job update -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" --image "$IMAGE" >/dev/null || return 1
  image=$(job_image "$MIGRATE_JOB") || return 1
  if [ "$image" != "$IMAGE" ]; then
    log "::error::$MIGRATE_JOB still runs $image: not started"
    return 1
  fi
  execution=$(az_ containerapp job start -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" --query name -o tsv) || return 1
  [ -n "$execution" ] || { log "::error::$MIGRATE_JOB did not start"; return 1; }
  log "$MIGRATE_JOB: execution $execution"
  deadline=$(($(now) + JOB_TIMEOUT))
  while :; do
    status=$(az_ containerapp job execution show -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" \
      --job-execution-name "$execution" --query properties.status -o tsv)
    log "  $MIGRATE_JOB $execution: $status"
    case "$status" in
      Succeeded) summary "| Migrate | $execution Succeeded |"; return 0 ;;
      Failed | Stopped | Degraded) break ;;
    esac
    if [ "$(now)" -ge "$deadline" ]; then
      log "::error::$MIGRATE_JOB still $status after ${JOB_TIMEOUT}s"
      break
    fi
    sleep "$POLL_INTERVAL"
  done
  summary "| Migrate | $execution **$status** (\`az containerapp job logs show -n $MIGRATE_JOB -g $RESOURCE_GROUP --execution $execution --container <name>\`) |"
  return 1
}

# Every changed app back on its recorded image, newest change first; then the job; then the
# first app's health against the previous build.
rollback() {
  local reason=$1 ok=true i idx app rev
  log "::warning::Rolling back: $reason"
  summary "| Rolled back because | $reason |"
  for ((i = ${#updated[@]} - 1; i >= 0; i--)); do
    idx=${updated[$i]}
    app=${apps[$idx]}
    log "$app: back to ${baseline[$idx]}"
    if rev=$(update_app "$app" "${baseline[$idx]}") && wait_revision "$app" "$rev"; then
      summary "| $app | rolled back to \`${baseline[$idx]}\` ($rev) |"
    else
      ok=false
      summary "| $app | **rollback failed** |"
    fi
  done
  if [ -n "$job_baseline" ]; then
    az_ containerapp job update -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" --image "$job_baseline" >/dev/null || ok=false
  fi
  if [ "$ok" = true ] && [ "${updated[0]:-}" = 0 ]; then
    health_gate old || ok=false
  fi
  [ "$ok" = true ]
}

fail() {  # reason
  if rollback "$1"; then
    finish rolled_back 1
  fi
  log "::error::Rollback did not complete: production needs a person now (docs/RELEASING.md, Troubleshooting)."
  finish rollback_failed 1
}

summary "### Deploy \`$IMAGE\`"
summary ""
summary "| | |"
summary "|---|---|"
for i in "${!apps[@]}"; do
  baseline[i]=$(app_image "${apps[$i]}")
  [ -n "${baseline[$i]}" ] || { log "::error::could not read ${apps[$i]}'s image"; exit 1; }
  summary "| ${apps[$i]} before | \`${baseline[$i]}\` |"
done
output baseline "${baseline[0]}"
baseline_release=$(current_release) || baseline_release=""

if [ -n "$MIGRATE_JOB" ]; then
  job_baseline=$(job_image "$MIGRATE_JOB")
  summary "| $MIGRATE_JOB before | \`$job_baseline\` |"
  if ! run_migrate; then
    az_ containerapp job update -n "$MIGRATE_JOB" -g "$RESOURCE_GROUP" --image "$job_baseline" >/dev/null || true
    log "::error::$MIGRATE_JOB failed: no app was changed, the job is back on $job_baseline."
    finish migrate_failed 1
  fi
fi

for i in "${!apps[@]}"; do
  app=${apps[$i]}
  log "$app: rolling to $IMAGE"
  updated+=("$i")  # before the update: a refused update may still have changed something
  rev=$(update_app "$app" "$IMAGE") || fail "$app: update refused"
  wait_revision "$app" "$rev" || { show_logs "$app" "$rev"; fail "$app revision $rev did not become healthy"; }
  if [ "$i" = 0 ]; then
    health_gate new || { show_logs "$app" "$rev"; fail "$HEALTH_URL failed the health gate"; }
  else
    sleep "$SOAK_SECONDS"
  fi
  replicas_ok "$app" "$rev" || { show_logs "$app" "$rev"; fail "$app replicas not ready or restarting"; }
  summary "| $app | \`$IMAGE\` ($rev) healthy |"
done

if [ "$DRILL_ROLLBACK" = true ]; then
  rollback "rollback drill (DRILL_ROLLBACK)" && finish drill_rolled_back 0
  finish rollback_failed 1
fi
finish deployed 0
