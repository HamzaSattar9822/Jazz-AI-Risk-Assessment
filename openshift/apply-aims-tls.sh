#!/usr/bin/env bash
# Apply Jazz ADCS cert for aims.jazz.com.pk to the dedicated OpenShift Route "aims".
# The apps.* route stays unchanged (custom host edits on that route are RBAC-blocked).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NAMESPACE="${NAMESPACE:-ai-risk}"
APP_NAME="${APP_NAME:-jazz-ai-risk-assessment}"
AIMS_ROUTE="${AIMS_ROUTE:-aims}"
CERT_DIR="${CERT_DIR:-$ROOT/certs}"
PUBLIC_HOST="${PUBLIC_HOST:-aims.jazz.com.pk}"
APPS_HOST="${APPS_HOST:-jazz-ai-risk-assessment-ai-risk.apps.ocpv2.jazz.com.pk}"

CRT="$CERT_DIR/aims.jazz.com.pk.crt"
KEY="$CERT_DIR/aims.jazz.com.pk.key"
CA="$CERT_DIR/aims.jazz.com.pk.ca-bundle.pem"

need() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "Missing required tool: $1" >&2
    exit 1
  }
}

need oc
need openssl
need python3

if ! oc whoami >/dev/null 2>&1; then
  echo "Not logged into OpenShift. Run the console Copy login command first." >&2
  exit 1
fi

for f in "$CRT" "$KEY" "$CA"; do
  [[ -f "$f" ]] || {
    echo "Missing $f" >&2
    exit 1
  }
done

echo "==> Verifying key matches certificate"
crt_mod="$(openssl x509 -in "$CRT" -noout -modulus | openssl md5)"
key_mod="$(openssl rsa -in "$KEY" -noout -modulus | openssl md5)"
if [[ "$crt_mod" != "$key_mod" ]]; then
  echo "Certificate and private key do not match." >&2
  exit 1
fi

echo "==> Using project ${NAMESPACE}"
oc project "${NAMESPACE}" >/dev/null

echo "==> Creating/updating TLS secret aims-jazz-tls (backup copy)"
oc -n "${NAMESPACE}" create secret tls aims-jazz-tls \
  --cert="$CRT" \
  --key="$KEY" \
  --dry-run=client -o yaml | oc apply -f -
oc -n "${NAMESPACE}" create secret generic aims-jazz-ca \
  --from-file=ca.crt="$CA" \
  --dry-run=client -o yaml | oc apply -f -

if ! oc -n "${NAMESPACE}" get route "${AIMS_ROUTE}" >/dev/null 2>&1; then
  echo "==> Creating route ${AIMS_ROUTE} for ${PUBLIC_HOST}"
  oc -n "${NAMESPACE}" create route edge "${AIMS_ROUTE}" \
    --service="${APP_NAME}" \
    --hostname="${PUBLIC_HOST}" \
    --port=http \
    --cert="$CRT" \
    --key="$KEY" \
    --ca-cert="$CA"
else
  echo "==> Patching route ${AIMS_ROUTE} with custom certificate"
  oc -n "${NAMESPACE}" patch route "${AIMS_ROUTE}" --type=merge -p "$(python3 - <<PY
import json
cert = open(r"$CRT").read()
key = open(r"$KEY").read()
ca = open(r"$CA").read()
print(json.dumps({
  "metadata": {
    "annotations": {
      "haproxy.router.openshift.io/timeout": "120s",
      "haproxy.router.openshift.io/balance": "source",
    }
  },
  "spec": {
    "tls": {
      "termination": "edge",
      "insecureEdgeTerminationPolicy": "Redirect",
      "certificate": cert,
      "key": key,
      "caCertificate": ca,
    }
  }
}))
PY
)"
fi

oc -n "${NAMESPACE}" annotate route "${AIMS_ROUTE}" \
  haproxy.router.openshift.io/timeout=120s \
  haproxy.router.openshift.io/balance=source \
  --overwrite >/dev/null

echo "==> Ensuring SSO/CORS includes ${PUBLIC_HOST}"
CORS_VALUE="https://${PUBLIC_HOST},https://${APPS_HOST}"
oc -n "${NAMESPACE}" set env "deployment/${APP_NAME}" \
  "ENTRA_REDIRECT_URI=https://${PUBLIC_HOST}/api/v1/auth/oidc/callback" \
  "CORS_ORIGINS=${CORS_VALUE}"

echo "==> Waiting for rollout (env change)"
oc -n "${NAMESPACE}" rollout status "deployment/${APP_NAME}" --timeout=180s || true

echo
echo "TLS applied on route/${AIMS_ROUTE}."
echo "  URL:     https://${PUBLIC_HOST}/"
echo "  Health:  https://${PUBLIC_HOST}/health"
echo "  Apps:    https://${APPS_HOST}/"
echo
echo "Verify:"
echo "  echo | openssl s_client -connect ${PUBLIC_HOST}:443 -servername ${PUBLIC_HOST} 2>/dev/null | openssl x509 -noout -subject -issuer"
echo
echo "WAF PFX (if needed): ${CERT_DIR}/aims.jazz.com.pk.pfx  password: JazzAims2026"
