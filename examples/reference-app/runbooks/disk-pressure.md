# Disk pressure triage (reference)

1. `df -h`
2. `du -xh --max-depth=1 / 2>/dev/null | sort -h | tail -20`
3. `journalctl --disk-usage`
4. Remove only approved paths; confirm with the release owner first.
5. Re-check `df -h` and confirm at least 15% headroom.
