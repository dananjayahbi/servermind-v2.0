# Integrations

Every provider is configured in the Integrations workspace. Set `enabled`, a `target`, an optional `secret_name` (a workflow secret), and provider-specific `options`. Use **Test** before enabling automation, and watch the activity list for failed attempts.

## Repositories

- **GitHub App**: configure on Developers; webhook `/api/v1/integrations/github/webhook`.
- **GitLab**: set a secret and `options.workflow_map`; webhook `/api/v1/integrations/gitlab/webhook` with `X-Gitlab-Token`.
- **Bitbucket Cloud**: set a secret and `options.workflow_map`; webhook `/api/v1/integrations/bitbucket/webhook` with `X-Hub-Signature`.

Mapping keys: `owner/repo`, `owner/repo#branch`, or `owner/repo:event`. Values are a workflow id or an object with `workflow_id`, `published_server_id`, `connection_id`, and `dry_run`.

## Notifications and incidents

| Provider | Target | Secret | Options |
|---|---|---|---|
| Slack / Teams / Discord | Webhook URL | — | — |
| Telegram | Chat id | Bot token | — |
| ntfy | Topic URL | optional | — |
| Email | Recipient | — | uses SMTP settings |
| PagerDuty | Routing key or secret | optional | `resolve: true` closes |
| Opsgenie | — | API key | — |
| Home Assistant | Base URL | Long-lived token | `domain`, `service`, `data` |
| Generic/n8n | Webhook URL | optional HMAC | — |

Generic webhooks send `X-ServerMind-Timestamp` and `X-ServerMind-Signature` over `timestamp + "." + raw body`.

## Issues, artifacts, secrets

- **Jira**: target `https://company.atlassian.net`, secret = API token, `options.email`, `options.project`, `options.issue_type`.
- **Linear**: secret = API key; GraphQL issue creation.
- **S3**: target endpoint, secret = secret key, `options.access_key`, `options.bucket`, `options.region`. Actions: `test`, `upload` with `key` and `content_base64`.
- **Vault**: target URL, secret = Vault token, `options.mount` (default `secret`), `options.field`.
- **1Password**: target is an `op://` reference; uses the `op` CLI.
- **Bitwarden**: target is an item reference; uses `bw get password`.

Vault/1Password/Bitwarden are consulted only when a workflow secret name is not present locally.

## Operations and inventory

- **Ansible**: `inventory` returns INI generated from profiles/published servers; `playbook` runs `ansible-playbook` with `--check` by default.
- **Terraform**: `state.inspect` reads a local state file and reports hosts missing from state or ServerMind.
- **Grafana**: `dashboard` returns the bundled dashboard; `provision` pushes it to the Grafana API.
- **Cloudflare**: `dns.update` writes an A record; `tunnel.config` returns a `cloudflared` ingress config.
- **Kubernetes**: `inventory.read` runs `kubectl get nodes -o json` with an optional context.
- **Proxmox**: `inventory.read` calls the `/api2/json/nodes` endpoint with a `PVEAPIToken`.
- **Kafka / NATS**: `event.publish` uses `confluent-kafka` or `nats-py`; install the driver first.

## Delivery history

Every attempt is recorded at `/api/v1/integrations/deliveries` with status, HTTP code, duration, and error. Failed attempts do not retry automatically; fix the provider and run Test or Send again.
