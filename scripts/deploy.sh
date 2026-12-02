#!/usr/bin/env bash
# Génère le DAG d'un environnement et le pousse dans le dépôt deployments (GitOps).
# Lancé par le workflow réutilisable, depuis la racine du dépôt de job.
#
# Usage : deploy.sh <dev|prod>
# Variables attendues : JOB_TYPE, IMAGE (registry/nom@sha256:…), KRAKEN_DIR, DEPLOYMENTS_DIR,
#                       et celles de GitHub Actions (GITHUB_SHA, GITHUB_REPOSITORY…).
set -euo pipefail

ENV_NAME="${1:?environnement requis (dev ou prod)}"
: "${JOB_TYPE:?}" "${IMAGE:?}" "${KRAKEN_DIR:?}" "${DEPLOYMENTS_DIR:?}"

job="${GITHUB_REPOSITORY#*/}"
job="${job,,}"
dag_file="dags/${ENV_NAME}/${job}-${ENV_NAME}.py"

fail() { echo "ERREUR : $*" >&2; exit 1; }

# 1. On ne déploie que le dernier commit de main : relancer un vieux run n'est pas un rollback.
head=$(git ls-remote origin refs/heads/main | cut -f1)
[ "$head" = "$GITHUB_SHA" ] \
  || fail "$GITHUB_SHA n'est pas le dernier commit de main ($head). Pour revenir en arrière, fais un git revert."

# 2. La prod reçoit exactement l'image validée en dev (même digest, même commit).
if [ "$ENV_NAME" = "prod" ]; then
  dev_file="${DEPLOYMENTS_DIR}/dags/dev/${job}-dev.py"
  [ -f "$dev_file" ] || fail "aucun DAG dev pour ${job} : la prod se déploie après la dev."
  grep -qF "image='${IMAGE}'" "$dev_file" && grep -qF "'commit:${GITHUB_SHA}'" "$dev_file" \
    || fail "ce SHA (${GITHUB_SHA::7}) et ce digest ne sont pas ceux déployés en dev. Approuve le dernier run de main."
fi

# 3. Rendu du DAG à partir du manifeste.
python "${KRAKEN_DIR}/scripts/render_dag.py" \
  --manifest kraken.yml \
  --job "$job" \
  --type "$JOB_TYPE" \
  --image "$IMAGE" \
  --commit "$GITHUB_SHA" \
  --source "${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}" \
  --env "$ENV_NAME" \
  --output-dir "${DEPLOYMENTS_DIR}/dags"

# 4. Commit et push dans deployments.
cd "$DEPLOYMENTS_DIR"
git config user.name "kraken-ci"
git config user.email "kraken-ci@users.noreply.github.com"
# Ancien emplacement (un seul DAG par job, Lab 3b) : remplacé par dags/<env>/.
git rm -q --ignore-unmatch "dags/${job}.py"
git add "$dag_file"
if git diff --cached --quiet; then
  echo "DAG ${ENV_NAME} inchangé, rien à déployer."
  exit 0
fi
git commit -q -m "deploy(${ENV_NAME}): ${job}@${GITHUB_SHA::7}" \
  -m "Source : ${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/commit/${GITHUB_SHA}" \
  -m "Run : ${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}"

# Plusieurs jobs peuvent déployer en même temps ; chacun ne touche que ses fichiers,
# un rebase suffit donc si main a avancé entre-temps.
for attempt in 1 2 3 4 5; do
  git push -q origin HEAD:main && break
  [ "$attempt" -eq 5 ] && fail "push vers deployments impossible après 5 essais."
  sleep $((attempt * 3))
  git pull -q --rebase origin main
done

echo "DAG ${ENV_NAME} déployé : ${dag_file}"
{
  echo "### Déploiement ${ENV_NAME}"
  echo "- DAG : \`${dag_file}\`"
  echo "- Image : \`${IMAGE}\`"
} >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
