#!/bin/sh
# Walk through 赛博大脑-X收藏管家's first-run onboarding as a brand-new user, without touching your real setup.
#   - test vault:   ~/Documents/Cyberbrain-test   (your ~/Documents/Cyberbrain is not touched)
#   - test config:  ~/.cyberbrain-test            (your X login and auto-sync settings are not touched)
#   - trial mode:   only the newest N bookmarks are imported (default 100)
# Usage: sh ~/projects/Cyberbrain/scripts/try-onboarding.sh [N]
# Clean up afterwards: rm -rf ~/Documents/Cyberbrain-test ~/.cyberbrain-test
N="${1:-100}"
export XDG_CONFIG_HOME="$HOME/.cyberbrain-test"
export XBRAIN_VAULT="$HOME/Documents/Cyberbrain-test"
export XBRAIN_TRIAL_LIMIT="$N"
mkdir -p "$XDG_CONFIG_HOME"
cd "$HOME/Documents" || exit 1
echo "赛博大脑-X收藏管家 试用：测试库 $XBRAIN_VAULT，只导入最新 $N 条。随便打一句话（比如「你好」）开始。"
exec claude
