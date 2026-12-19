#!/bin/sh
# The NAS code against a real SMB server: a throwaway Samba in a container,
# on port 1445 of this PC only, with a test share in a temporary folder.
# Removed afterwards. Needs docker.
set -e
here=$(cd "$(dirname "$0")/.." && pwd)
data=$(mktemp -d)
name=rgl-smb-test-$$
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$data" 2>/dev/null || docker run --rm -v "$data:/d" alpine rm -rf /d/* >/dev/null 2>&1; }
trap cleanup EXIT
pass=$(head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n')
docker run -d --name "$name" -p 127.0.0.1:1445:445 -v "$data:/share" -e PASS="$pass" alpine sh -c '
  apk add --no-cache samba >/dev/null &&
  adduser -D -H tester && printf "%s\n%s\n" "$PASS" "$PASS" | smbpasswd -a -s tester &&
  chown tester /share &&
  printf "[global]\n server min protocol = SMB2_10\n map to guest = never\n[test]\n path = /share\n read only = no\n valid users = tester\n" > /etc/samba/smb.conf &&
  exec smbd --foreground --no-process-group --debug-stdout' >/dev/null
for i in $(seq 1 60); do
  docker logs "$name" 2>&1 | grep -q "daemon_ready" && break
  sleep 1
done
cd "$here"
RGL_SMB="127.0.0.1:1445;tester;$pass;test" ./gradlew -q testDebugUnitTest --tests '*SmbTest*' --rerun-tasks
grep -h "<testsuite" app/build/test-results/testDebugUnitTest/TEST-*SmbTest.xml | grep -oE 'tests="[0-9]+" skipped="[0-9]+" failures="[0-9]+" errors="[0-9]+"'
