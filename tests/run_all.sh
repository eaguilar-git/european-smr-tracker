#!/usr/bin/env bash
# Runs the browser checks against the built dashboard. Every test prints "errors []" when it passes.
set -u
cd "$(dirname "$0")"
mkdir -p /tmp/shots
fail=0
for f in det ob ov2 ovs pd dd2 s4 ws ct2 ap fc ctk cov qf; do
  out=$(timeout 120 node "$f.js" 2>&1)
  if echo "$out" | grep -q "errors \[\]" && ! echo "$out" | grep -qi "Error:"; then echo "PASS $f"; else echo "FAIL $f"; echo "$out" | tail -5; fail=1; fi
done
exit $fail
