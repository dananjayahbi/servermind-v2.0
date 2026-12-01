# Restart verification (reference)

1. `systemctl status storefront --no-pager`
2. `systemctl restart storefront`
3. `systemctl is-active storefront`
4. `journalctl -u storefront -n 50 --no-pager`
5. `curl -fsS http://127.0.0.1:3000/api/health`
