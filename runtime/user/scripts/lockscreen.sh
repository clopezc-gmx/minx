#!/bin/bash

minx-lockscreen "-- screen-locked"

# This runs after the screen is unlocked
"$MINX_INSTALLATION_DIR/runtime/user/hooks/system_sleep_post.sh"
