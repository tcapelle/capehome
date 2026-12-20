#!/bin/zsh
# Double-click to open the dashboard. Close this window to stop it.
cd "${0:A:h}"
(sleep 2; open http://localhost:8473) &
uv run capehome serve
