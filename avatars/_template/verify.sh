#!/bin/bash
# Definition of evidence for the __AVATAR_NAME__ avatar. Exit 0 = done; non-zero = not done.
# Print failures as WHAT / WHY / FIX so the agent can repair them without a human.
set -u
cd "$(dirname "$0")/../.." || exit 1
echo "__AVATAR_NAME__: no checks defined yet (edit avatars/__AVATAR_NAME__/verify.sh)"
exit 0
