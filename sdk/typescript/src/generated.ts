// Generated from contracts/openapi.json. Do not edit by hand.
export const apiVersion = "2.0.0";
export const endpoints = {
  "acknowledge_address_api_v1_profiles__profile_id__address_acknowledge_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/address/acknowledge"
  },
  "acknowledge_alert_api_v1_fleet_alerts__alert_id__acknowledge_post": {
    "method": "POST",
    "path": "/api/v1/fleet/alerts/{alert_id}/acknowledge"
  },
  "acknowledge_handoff_api_v1_collaboration_handoffs__handoff_id__ack_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/handoffs/{handoff_id}/ack"
  },
  "activate_workspace_api_v1_data_workspaces__workspace_id__activate_post": {
    "method": "POST",
    "path": "/api/v1/data/workspaces/{workspace_id}/activate"
  },
  "add_comment_api_v1_collaboration_comments_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/comments"
  },
  "add_registry_entry_api_v1_ecosystem_registry_post": {
    "method": "POST",
    "path": "/api/v1/ecosystem/registry"
  },
  "admission_api_v1_scale_admission_get": {
    "method": "GET",
    "path": "/api/v1/scale/admission"
  },
  "advance_decommission_api_v1_fleet_decommissions__job_id__advance_post": {
    "method": "POST",
    "path": "/api/v1/fleet/decommissions/{job_id}/advance"
  },
  "agent_meta_api_v1_agents_meta_get": {
    "method": "GET",
    "path": "/api/v1/agents/meta"
  },
  "agent_operation_api_v1_agent_ops_post": {
    "method": "POST",
    "path": "/api/v1/agent/ops"
  },
  "ai_overview_api_v1_ai_overview_get": {
    "method": "GET",
    "path": "/api/v1/ai/overview"
  },
  "alert_deliveries_api_v1_observability_alerts_deliveries_get": {
    "method": "GET",
    "path": "/api/v1/observability/alerts/deliveries"
  },
  "analytics_summary_api_v1_analytics_summary_get": {
    "method": "GET",
    "path": "/api/v1/analytics/summary"
  },
  "anchor_audit_api_v1_observability_audit_anchor_post": {
    "method": "POST",
    "path": "/api/v1/observability/audit/anchor"
  },
  "anomalies_api_v1_ai_anomalies_get": {
    "method": "GET",
    "path": "/api/v1/ai/anomalies"
  },
  "anomalies_api_v1_observability_anomalies_get": {
    "method": "GET",
    "path": "/api/v1/observability/anomalies"
  },
  "api_version_api_v1_version_get": {
    "method": "GET",
    "path": "/api/v1/version"
  },
  "append_event_api_v1_data_events_post": {
    "method": "POST",
    "path": "/api/v1/data/events"
  },
  "apply_blueprint_api_v1_profiles__profile_id__blueprints_apply_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/blueprints/apply"
  },
  "approval_votes_api_v1_collaboration_approval_votes__approval_id__get": {
    "method": "GET",
    "path": "/api/v1/collaboration/approval-votes/{approval_id}"
  },
  "approve_access_request_api_v1_access_requests__request_id__approve_post": {
    "method": "POST",
    "path": "/api/v1/access-requests/{request_id}/approve"
  },
  "approve_api_v1_approvals__approval_id__approve_post": {
    "method": "POST",
    "path": "/api/v1/approvals/{approval_id}/approve"
  },
  "approve_deployment_api_v1_deployments_approvals__approval_id__approve_post": {
    "method": "POST",
    "path": "/api/v1/deployments/approvals/{approval_id}/approve"
  },
  "approve_discovery_api_v1_fleet_discovery__discovery_id__approve_post": {
    "method": "POST",
    "path": "/api/v1/fleet/discovery/{discovery_id}/approve"
  },
  "approve_host_key_api_v1_fleet_host_keys__record_id__approve_post": {
    "method": "POST",
    "path": "/api/v1/fleet/host-keys/{record_id}/approve"
  },
  "archive_target_api_v1_deployments_targets__target_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/deployments/targets/{target_id}"
  },
  "archive_wal_api_v1_data_wal_archive_post": {
    "method": "POST",
    "path": "/api/v1/data/wal/archive"
  },
  "audit_anchors_api_v1_observability_audit_anchors_get": {
    "method": "GET",
    "path": "/api/v1/observability/audit/anchors"
  },
  "audit_integrity_api_v1_observability_audit_integrity_get": {
    "method": "GET",
    "path": "/api/v1/observability/audit/integrity"
  },
  "autonomy_api_v1_ai_autonomy_get": {
    "method": "GET",
    "path": "/api/v1/ai/autonomy"
  },
  "benchmarks_api_v1_ecosystem_benchmarks_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/benchmarks"
  },
  "bitbucket_webhook_api_v1_integrations_bitbucket_webhook_post": {
    "method": "POST",
    "path": "/api/v1/integrations/bitbucket/webhook"
  },
  "blast_radius_api_v1_fleet_topology__profile_id__blast_radius_get": {
    "method": "GET",
    "path": "/api/v1/fleet/topology/{profile_id}/blast-radius"
  },
  "break_lock_api_v1_deployments_locks__lock_id__break_post": {
    "method": "POST",
    "path": "/api/v1/deployments/locks/{lock_id}/break"
  },
  "breakers_api_v1_reliability_breakers_get": {
    "method": "GET",
    "path": "/api/v1/reliability/breakers"
  },
  "build_release_api_v1_deployments_releases_post": {
    "method": "POST",
    "path": "/api/v1/deployments/releases"
  },
  "bulk_operation_api_v1_fleet_bulk_post": {
    "method": "POST",
    "path": "/api/v1/fleet/bulk"
  },
  "cancel_decommission_api_v1_fleet_decommissions__job_id__cancel_post": {
    "method": "POST",
    "path": "/api/v1/fleet/decommissions/{job_id}/cancel"
  },
  "cancel_execution_api_v1_executions__execution_id__cancel_post": {
    "method": "POST",
    "path": "/api/v1/executions/{execution_id}/cancel"
  },
  "cancel_queue_entry_api_v1_leases_queue__queue_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/leases/queue/{queue_id}"
  },
  "cancel_reservation_api_v1_lease_reservations__reservation_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/lease-reservations/{reservation_id}"
  },
  "cancel_run_api_v1_deployments_runs__run_id__cancel_post": {
    "method": "POST",
    "path": "/api/v1/deployments/runs/{run_id}/cancel"
  },
  "capabilities_api_v1_agent_capabilities_get": {
    "method": "GET",
    "path": "/api/v1/agent/capabilities"
  },
  "capture_inventory_api_v1_profiles__profile_id__inventory_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/inventory"
  },
  "certification_api_v1_ecosystem_certification_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/certification"
  },
  "change_impact_api_v1_ai_change_impact__profile_id__get": {
    "method": "GET",
    "path": "/api/v1/ai/change-impact/{profile_id}"
  },
  "chaos_api_v1_reliability_chaos_get": {
    "method": "GET",
    "path": "/api/v1/reliability/chaos"
  },
  "check_addresses_api_v1_fleet_addresses_check_post": {
    "method": "POST",
    "path": "/api/v1/fleet/addresses/check"
  },
  "check_drift_api_v1_profiles__profile_id__drift_check_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/drift/check"
  },
  "claim_lease_api_v1_agent_leases_post": {
    "method": "POST",
    "path": "/api/v1/agent/leases"
  },
  "clear_cache_api_v1_scale_cache_clear_post": {
    "method": "POST",
    "path": "/api/v1/scale/cache/clear"
  },
  "close_incident_api_v1_collaboration_incidents__incident_id__close_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/incidents/{incident_id}/close"
  },
  "close_recording_api_v1_fleet_recordings__recording_id__close_post": {
    "method": "POST",
    "path": "/api/v1/fleet/recordings/{recording_id}/close"
  },
  "collect_published_metrics_api_v1_servers_published__published_id__collect_get": {
    "method": "GET",
    "path": "/api/v1/servers/published/{published_id}/collect"
  },
  "commit_import_api_v1_fleet_imports__import_id__commit_post": {
    "method": "POST",
    "path": "/api/v1/fleet/imports/{import_id}/commit"
  },
  "connection_stats_api_v1_connections__connection_id__stats_get": {
    "method": "GET",
    "path": "/api/v1/connections/{connection_id}/stats"
  },
  "connections_api_v1_scale_connections_get": {
    "method": "GET",
    "path": "/api/v1/scale/connections"
  },
  "contention_api_v1_observability_contention_get": {
    "method": "GET",
    "path": "/api/v1/observability/contention"
  },
  "correlation_api_v1_observability_correlation__correlation_id__get": {
    "method": "GET",
    "path": "/api/v1/observability/correlation/{correlation_id}"
  },
  "cost_api_v1_observability_cost_get": {
    "method": "GET",
    "path": "/api/v1/observability/cost"
  },
  "create_agent_api_v1_agents_post": {
    "method": "POST",
    "path": "/api/v1/agents"
  },
  "create_alert_rule_api_v1_fleet_alert_rules_post": {
    "method": "POST",
    "path": "/api/v1/fleet/alert-rules"
  },
  "create_archive_api_v1_data_archives_post": {
    "method": "POST",
    "path": "/api/v1/data/archives"
  },
  "create_backup_api_v1_data_backups_post": {
    "method": "POST",
    "path": "/api/v1/data/backups"
  },
  "create_blueprint_api_v1_fleet_blueprints_post": {
    "method": "POST",
    "path": "/api/v1/fleet/blueprints"
  },
  "create_channel_api_v1_deployments_targets__target_id__channels_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets/{target_id}/channels"
  },
  "create_connection_api_v1_connections_post": {
    "method": "POST",
    "path": "/api/v1/connections"
  },
  "create_discovery_api_v1_fleet_discovery_post": {
    "method": "POST",
    "path": "/api/v1/fleet/discovery"
  },
  "create_edge_api_v1_fleet_topology_edges_post": {
    "method": "POST",
    "path": "/api/v1/fleet/topology/edges"
  },
  "create_group_api_v1_fleet_groups_post": {
    "method": "POST",
    "path": "/api/v1/fleet/groups"
  },
  "create_handoff_api_v1_collaboration_handoffs_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/handoffs"
  },
  "create_http_auth_api_v1_workflow_http_auth_post": {
    "method": "POST",
    "path": "/api/v1/workflow-http-auth"
  },
  "create_incident_api_v1_collaboration_incidents_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/incidents"
  },
  "create_oncall_api_v1_collaboration_oncall_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/oncall"
  },
  "create_pool_api_v1_server_pools_post": {
    "method": "POST",
    "path": "/api/v1/server-pools"
  },
  "create_postmortem_api_v1_collaboration_postmortems_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/postmortems"
  },
  "create_profile_api_v1_profiles_post": {
    "method": "POST",
    "path": "/api/v1/profiles"
  },
  "create_reservation_api_v1_lease_reservations_post": {
    "method": "POST",
    "path": "/api/v1/lease-reservations"
  },
  "create_review_api_v1_collaboration_reviews_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/reviews"
  },
  "create_rollout_api_v1_deployments_rollouts_post": {
    "method": "POST",
    "path": "/api/v1/deployments/rollouts"
  },
  "create_runbook_api_v1_profiles__profile_id__runbooks_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/runbooks"
  },
  "create_saved_search_api_v1_observability_saved_searches_post": {
    "method": "POST",
    "path": "/api/v1/observability/saved-searches"
  },
  "create_schedule_api_v1_deployments_schedules_post": {
    "method": "POST",
    "path": "/api/v1/deployments/schedules"
  },
  "create_secret_api_v1_workflow_secrets_post": {
    "method": "POST",
    "path": "/api/v1/workflow-secrets"
  },
  "create_share_api_v1_collaboration_shares_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/shares"
  },
  "create_slo_api_v1_observability_slos_post": {
    "method": "POST",
    "path": "/api/v1/observability/slos"
  },
  "create_snippet_api_v1_workflow_snippets_post": {
    "method": "POST",
    "path": "/api/v1/workflow-snippets"
  },
  "create_subscription_api_v1_data_subscriptions_post": {
    "method": "POST",
    "path": "/api/v1/data/subscriptions"
  },
  "create_target_api_v1_deployments_targets_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets"
  },
  "create_team_api_v1_collaboration_teams_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/teams"
  },
  "create_template_api_v1_collaboration_postmortem_templates_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/postmortem-templates"
  },
  "create_trigger_api_v1_workflows__workflow_id__triggers_post": {
    "method": "POST",
    "path": "/api/v1/workflows/{workflow_id}/triggers"
  },
  "create_webhook_api_v1_deployments_webhooks_post": {
    "method": "POST",
    "path": "/api/v1/deployments/webhooks"
  },
  "create_workflow_api_v1_workflows_post": {
    "method": "POST",
    "path": "/api/v1/workflows"
  },
  "create_workspace_api_v1_data_workspaces_post": {
    "method": "POST",
    "path": "/api/v1/data/workspaces"
  },
  "current_oncall_api_v1_collaboration_oncall_current_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/oncall/current"
  },
  "data_overview_api_v1_data_overview_get": {
    "method": "GET",
    "path": "/api/v1/data/overview"
  },
  "database_info_api_v1_data_database_get": {
    "method": "GET",
    "path": "/api/v1/data/database"
  },
  "decide_approval_api_v1_executions__execution_id__approvals__node_id__post": {
    "method": "POST",
    "path": "/api/v1/executions/{execution_id}/approvals/{node_id}"
  },
  "decision_api_v1_ai_decisions__decision_id__get": {
    "method": "GET",
    "path": "/api/v1/ai/decisions/{decision_id}"
  },
  "decisions_api_v1_ai_decisions_get": {
    "method": "GET",
    "path": "/api/v1/ai/decisions"
  },
  "delete_agent_api_v1_agents__agent_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/agents/{agent_id}"
  },
  "delete_alert_rule_api_v1_fleet_alert_rules__rule_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/fleet/alert-rules/{rule_id}"
  },
  "delete_artifact_api_v1_artifacts__artifact_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/artifacts/{artifact_id}"
  },
  "delete_backup_api_v1_data_backups__backup_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/data/backups/{backup_id}"
  },
  "delete_blueprint_api_v1_fleet_blueprints__blueprint_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/fleet/blueprints/{blueprint_id}"
  },
  "delete_channel_api_v1_deployments_targets__target_id__channels__channel_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/deployments/targets/{target_id}/channels/{channel_id}"
  },
  "delete_comment_api_v1_collaboration_comments__comment_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/collaboration/comments/{comment_id}"
  },
  "delete_connection_api_v1_connections__connection_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/connections/{connection_id}"
  },
  "delete_drill_copy_api_v1_reliability_restore_drill_copy_delete": {
    "method": "DELETE",
    "path": "/api/v1/reliability/restore-drill/copy"
  },
  "delete_edge_api_v1_fleet_topology_edges__edge_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/fleet/topology/edges/{edge_id}"
  },
  "delete_execution_api_v1_executions__execution_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/executions/{execution_id}"
  },
  "delete_group_api_v1_fleet_groups__group_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/fleet/groups/{group_id}"
  },
  "delete_http_auth_api_v1_workflow_http_auth__auth_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/workflow-http-auth/{auth_id}"
  },
  "delete_oncall_api_v1_collaboration_oncall__schedule_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/collaboration/oncall/{schedule_id}"
  },
  "delete_pool_api_v1_server_pools__pool_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/server-pools/{pool_id}"
  },
  "delete_profile_api_v1_profiles__profile_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/profiles/{profile_id}"
  },
  "delete_recording_api_v1_fleet_recordings__recording_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/fleet/recordings/{recording_id}"
  },
  "delete_runbook_api_v1_fleet_runbooks__runbook_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/fleet/runbooks/{runbook_id}"
  },
  "delete_saved_search_api_v1_observability_saved_searches__search_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/observability/saved-searches/{search_id}"
  },
  "delete_schedule_api_v1_deployments_schedules__schedule_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/deployments/schedules/{schedule_id}"
  },
  "delete_secret_api_v1_workflow_secrets__secret_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/workflow-secrets/{secret_id}"
  },
  "delete_slo_api_v1_observability_slos__slo_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/observability/slos/{slo_id}"
  },
  "delete_snippet_api_v1_workflow_snippets__snippet_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/workflow-snippets/{snippet_id}"
  },
  "delete_subscription_api_v1_data_subscriptions__subscription_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/data/subscriptions/{subscription_id}"
  },
  "delete_team_api_v1_collaboration_teams__team_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/collaboration/teams/{team_id}"
  },
  "delete_transfer_api_v1_data_transfers__transfer_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/data/transfers/{transfer_id}"
  },
  "delete_trigger_api_v1_workflow_triggers__trigger_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/workflow-triggers/{trigger_id}"
  },
  "delete_webhook_api_v1_deployments_webhooks__webhook_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/deployments/webhooks/{webhook_id}"
  },
  "delete_workflow_api_v1_workflows__workflow_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/workflows/{workflow_id}"
  },
  "delete_workspace_api_v1_data_workspaces__workspace_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/data/workspaces/{workspace_id}"
  },
  "demo_status_api_v1_ecosystem_demo_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/demo"
  },
  "dependencies_api_v1_reliability_dependencies_get": {
    "method": "GET",
    "path": "/api/v1/reliability/dependencies"
  },
  "deploy_risk_api_v1_ai_deploy_risk_get": {
    "method": "GET",
    "path": "/api/v1/ai/deploy-risk"
  },
  "deployment_overview_api_v1_deployments_overview_get": {
    "method": "GET",
    "path": "/api/v1/deployments/overview"
  },
  "deployment_presets_api_v1_deployments_presets_get": {
    "method": "GET",
    "path": "/api/v1/deployments/presets"
  },
  "deprecations_api_v1_deprecations_get": {
    "method": "GET",
    "path": "/api/v1/deprecations"
  },
  "diagnostics_api_v1_agent_diagnostics_get": {
    "method": "GET",
    "path": "/api/v1/agent/diagnostics"
  },
  "diff_executions_api_v1_executions__execution_id__diff__other_id__get": {
    "method": "GET",
    "path": "/api/v1/executions/{execution_id}/diff/{other_id}"
  },
  "diff_file_api_v1_files__connection_id__diff_post": {
    "method": "POST",
    "path": "/api/v1/files/{connection_id}/diff"
  },
  "diff_releases_api_v1_deployments_releases_diff_get": {
    "method": "GET",
    "path": "/api/v1/deployments/releases/diff"
  },
  "dispatch_events_api_v1_data_events_dispatch_post": {
    "method": "POST",
    "path": "/api/v1/data/events/dispatch"
  },
  "doc_api_v1_ecosystem_docs__slug__get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/docs/{slug}"
  },
  "docs_api_v1_ecosystem_docs_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/docs"
  },
  "download_backup_api_v1_data_backups__backup_id__download_get": {
    "method": "GET",
    "path": "/api/v1/data/backups/{backup_id}/download"
  },
  "download_transfer_api_v1_data_transfers__transfer_id__download_get": {
    "method": "GET",
    "path": "/api/v1/data/transfers/{transfer_id}/download"
  },
  "draft_workflow_api_v1_ai_workflows_draft_post": {
    "method": "POST",
    "path": "/api/v1/ai/workflows/draft"
  },
  "duplicate_profile_api_v1_profiles__profile_id__duplicate_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/duplicate"
  },
  "duplicate_workflow_api_v1_workflows__workflow_id__duplicate_post": {
    "method": "POST",
    "path": "/api/v1/workflows/{workflow_id}/duplicate"
  },
  "enqueue_job_api_v1_scale_jobs_post": {
    "method": "POST",
    "path": "/api/v1/scale/jobs"
  },
  "error_budgets_api_v1_reliability_error_budgets_get": {
    "method": "GET",
    "path": "/api/v1/reliability/error-budgets"
  },
  "error_codes_api_v1_agent_errors_get": {
    "method": "GET",
    "path": "/api/v1/agent/errors"
  },
  "event_stats_api_v1_data_events_stats_get": {
    "method": "GET",
    "path": "/api/v1/data/events/stats"
  },
  "events_api_v1_scale_events_get": {
    "method": "GET",
    "path": "/api/v1/scale/events"
  },
  "exec_on_connection_api_v1_connections__connection_id__exec_post": {
    "method": "POST",
    "path": "/api/v1/connections/{connection_id}/exec"
  },
  "execute_command_api_v1_agent_leases__lease_id__exec_post": {
    "method": "POST",
    "path": "/api/v1/agent/leases/{lease_id}/exec"
  },
  "execute_script_api_v1_agent_leases__lease_id__script_post": {
    "method": "POST",
    "path": "/api/v1/agent/leases/{lease_id}/script"
  },
  "explain_command_api_v1_ai_explain_post": {
    "method": "POST",
    "path": "/api/v1/ai/explain"
  },
  "export_logs_api_v1_logs_export_get": {
    "method": "GET",
    "path": "/api/v1/logs/export"
  },
  "export_workspace_api_v1_data_workspaces__workspace_id__export_post": {
    "method": "POST",
    "path": "/api/v1/data/workspaces/{workspace_id}/export"
  },
  "failure_runbooks_api_v1_reliability_runbooks_get": {
    "method": "GET",
    "path": "/api/v1/reliability/runbooks"
  },
  "fairness_api_v1_scale_fairness_get": {
    "method": "GET",
    "path": "/api/v1/scale/fairness"
  },
  "fire_trigger_api_v1_workflow_triggers__trigger_id__fire_post": {
    "method": "POST",
    "path": "/api/v1/workflow-triggers/{trigger_id}/fire"
  },
  "fleet_health_api_v1_fleet_health_get": {
    "method": "GET",
    "path": "/api/v1/fleet/health"
  },
  "fleet_overview_api_v1_fleet_overview_get": {
    "method": "GET",
    "path": "/api/v1/fleet/overview"
  },
  "forecast_api_v1_observability_forecast_get": {
    "method": "GET",
    "path": "/api/v1/observability/forecast"
  },
  "freeze_target_api_v1_deployments_targets__target_id__freeze_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets/{target_id}/freeze"
  },
  "gateway_api_v1_scale_gateway_get": {
    "method": "GET",
    "path": "/api/v1/scale/gateway"
  },
  "get_approval_api_v1_agent_approvals__approval_id__get": {
    "method": "GET",
    "path": "/api/v1/agent/approvals/{approval_id}"
  },
  "get_approval_api_v1_approvals__approval_id__get": {
    "method": "GET",
    "path": "/api/v1/approvals/{approval_id}"
  },
  "get_backup_api_v1_data_backups__backup_id__get": {
    "method": "GET",
    "path": "/api/v1/data/backups/{backup_id}"
  },
  "get_connection_api_v1_connections__connection_id__get": {
    "method": "GET",
    "path": "/api/v1/connections/{connection_id}"
  },
  "get_context_api_v1_agent_context_get": {
    "method": "GET",
    "path": "/api/v1/agent/context"
  },
  "get_desired_state_api_v1_profiles__profile_id__desired_state_get": {
    "method": "GET",
    "path": "/api/v1/profiles/{profile_id}/desired-state"
  },
  "get_event_api_v1_data_events__event_id__get": {
    "method": "GET",
    "path": "/api/v1/data/events/{event_id}"
  },
  "get_execution_api_v1_executions__execution_id__get": {
    "method": "GET",
    "path": "/api/v1/executions/{execution_id}"
  },
  "get_import_api_v1_fleet_imports__import_id__get": {
    "method": "GET",
    "path": "/api/v1/fleet/imports/{import_id}"
  },
  "get_integration_api_v1_integrations__integration_id__get": {
    "method": "GET",
    "path": "/api/v1/integrations/{integration_id}"
  },
  "get_lease_api_v1_leases__lease_id__get": {
    "method": "GET",
    "path": "/api/v1/leases/{lease_id}"
  },
  "get_memory_api_v1_ai_memory__published_server_id__get": {
    "method": "GET",
    "path": "/api/v1/ai/memory/{published_server_id}"
  },
  "get_profile_api_v1_profiles__profile_id__get": {
    "method": "GET",
    "path": "/api/v1/profiles/{profile_id}"
  },
  "get_published_api_v1_servers_published__published_id__get": {
    "method": "GET",
    "path": "/api/v1/servers/published/{published_id}"
  },
  "get_recording_api_v1_fleet_recordings__recording_id__get": {
    "method": "GET",
    "path": "/api/v1/fleet/recordings/{recording_id}"
  },
  "get_release_api_v1_deployments_releases__release_id__get": {
    "method": "GET",
    "path": "/api/v1/deployments/releases/{release_id}"
  },
  "get_rollout_api_v1_deployments_rollouts__rollout_id__get": {
    "method": "GET",
    "path": "/api/v1/deployments/rollouts/{rollout_id}"
  },
  "get_run_api_v1_deployments_runs__run_id__get": {
    "method": "GET",
    "path": "/api/v1/deployments/runs/{run_id}"
  },
  "get_settings_api_v1_settings_get": {
    "method": "GET",
    "path": "/api/v1/settings"
  },
  "get_target_api_v1_deployments_targets__target_id__get": {
    "method": "GET",
    "path": "/api/v1/deployments/targets/{target_id}"
  },
  "get_trace_api_v1_observability_traces__trace_id__get": {
    "method": "GET",
    "path": "/api/v1/observability/traces/{trace_id}"
  },
  "get_version_api_v1_workflows__workflow_id__versions__version__get": {
    "method": "GET",
    "path": "/api/v1/workflows/{workflow_id}/versions/{version}"
  },
  "get_workflow_api_v1_workflows__workflow_id__get": {
    "method": "GET",
    "path": "/api/v1/workflows/{workflow_id}"
  },
  "github_status_api_v1_integrations_github_get": {
    "method": "GET",
    "path": "/api/v1/integrations/github"
  },
  "github_token_api_v1_integrations_github_token_post": {
    "method": "POST",
    "path": "/api/v1/integrations/github/token"
  },
  "github_webhook_api_v1_integrations_github_webhook_post": {
    "method": "POST",
    "path": "/api/v1/integrations/github/webhook"
  },
  "gitlab_webhook_api_v1_integrations_gitlab_webhook_post": {
    "method": "POST",
    "path": "/api/v1/integrations/gitlab/webhook"
  },
  "handoff_lease_api_v1_leases__lease_id__handoff_post": {
    "method": "POST",
    "path": "/api/v1/leases/{lease_id}/handoff"
  },
  "health_api_v1_health_get": {
    "method": "GET",
    "path": "/api/v1/health"
  },
  "heartbeat_api_v1_collaboration_presence_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/presence"
  },
  "heartbeat_lease_api_v1_agent_leases__lease_id__heartbeat_post": {
    "method": "POST",
    "path": "/api/v1/agent/leases/{lease_id}/heartbeat"
  },
  "history_api_v1_reliability_history_get": {
    "method": "GET",
    "path": "/api/v1/reliability/history"
  },
  "import_v1_api_v1_ecosystem_import_v1_post": {
    "method": "POST",
    "path": "/api/v1/ecosystem/import/v1"
  },
  "import_workspace_api_v1_data_workspaces_import_post": {
    "method": "POST",
    "path": "/api/v1/data/workspaces/import"
  },
  "install_registry_entry_api_v1_ecosystem_registry__entry_id__install_post": {
    "method": "POST",
    "path": "/api/v1/ecosystem/registry/{entry_id}/install"
  },
  "install_template_api_v1_ecosystem_templates__template_id__install_post": {
    "method": "POST",
    "path": "/api/v1/ecosystem/templates/{template_id}/install"
  },
  "integration_action_api_v1_integrations__integration_id__action_post": {
    "method": "POST",
    "path": "/api/v1/integrations/{integration_id}/action"
  },
  "integration_deliveries_api_v1_integrations_deliveries_get": {
    "method": "GET",
    "path": "/api/v1/integrations/deliveries"
  },
  "issue_certificate_api_v1_profiles__profile_id__certificate_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/certificate"
  },
  "job_api_v1_scale_jobs__job_id__get": {
    "method": "GET",
    "path": "/api/v1/scale/jobs/{job_id}"
  },
  "jobs_api_v1_scale_jobs_get": {
    "method": "GET",
    "path": "/api/v1/scale/jobs"
  },
  "key_status_api_v1_data_keys_get": {
    "method": "GET",
    "path": "/api/v1/data/keys"
  },
  "latency_api_v1_observability_latency_get": {
    "method": "GET",
    "path": "/api/v1/observability/latency"
  },
  "latest_inventory_api_v1_profiles__profile_id__inventory_latest_get": {
    "method": "GET",
    "path": "/api/v1/profiles/{profile_id}/inventory/latest"
  },
  "lease_analytics_api_v1_leases_analytics_get": {
    "method": "GET",
    "path": "/api/v1/leases/analytics"
  },
  "lease_counts_api_v1_leases_counts_get": {
    "method": "GET",
    "path": "/api/v1/leases/counts"
  },
  "lease_status_api_v1_agent_leases__lease_id__get": {
    "method": "GET",
    "path": "/api/v1/agent/leases/{lease_id}"
  },
  "legacy_analytics_summary_api_v1_analytics_legacy_summary_get": {
    "method": "GET",
    "path": "/api/v1/analytics/legacy-summary"
  },
  "list_access_requests_api_v1_access_requests_get": {
    "method": "GET",
    "path": "/api/v1/access-requests"
  },
  "list_access_requests_api_v1_agent_access_requests_get": {
    "method": "GET",
    "path": "/api/v1/agent/access-requests"
  },
  "list_addresses_api_v1_fleet_addresses_get": {
    "method": "GET",
    "path": "/api/v1/fleet/addresses"
  },
  "list_agents_api_v1_agents_get": {
    "method": "GET",
    "path": "/api/v1/agents"
  },
  "list_alert_rules_api_v1_fleet_alert_rules_get": {
    "method": "GET",
    "path": "/api/v1/fleet/alert-rules"
  },
  "list_alerts_api_v1_fleet_alerts_get": {
    "method": "GET",
    "path": "/api/v1/fleet/alerts"
  },
  "list_approvals_api_v1_agent_approvals_get": {
    "method": "GET",
    "path": "/api/v1/agent/approvals"
  },
  "list_approvals_api_v1_approvals_get": {
    "method": "GET",
    "path": "/api/v1/approvals"
  },
  "list_approvals_api_v1_deployments_approvals_get": {
    "method": "GET",
    "path": "/api/v1/deployments/approvals"
  },
  "list_archives_api_v1_data_archives_get": {
    "method": "GET",
    "path": "/api/v1/data/archives"
  },
  "list_artifacts_api_v1_artifacts_get": {
    "method": "GET",
    "path": "/api/v1/artifacts"
  },
  "list_backups_api_v1_data_backups_get": {
    "method": "GET",
    "path": "/api/v1/data/backups"
  },
  "list_blueprints_api_v1_fleet_blueprints_get": {
    "method": "GET",
    "path": "/api/v1/fleet/blueprints"
  },
  "list_certificates_api_v1_fleet_certificates_get": {
    "method": "GET",
    "path": "/api/v1/fleet/certificates"
  },
  "list_channels_api_v1_deployments_targets__target_id__channels_get": {
    "method": "GET",
    "path": "/api/v1/deployments/targets/{target_id}/channels"
  },
  "list_comments_api_v1_collaboration_comments_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/comments"
  },
  "list_connections_api_v1_connections_get": {
    "method": "GET",
    "path": "/api/v1/connections"
  },
  "list_decommissions_api_v1_fleet_decommissions_get": {
    "method": "GET",
    "path": "/api/v1/fleet/decommissions"
  },
  "list_deliveries_api_v1_data_deliveries_get": {
    "method": "GET",
    "path": "/api/v1/data/deliveries"
  },
  "list_discoveries_api_v1_fleet_discovery_get": {
    "method": "GET",
    "path": "/api/v1/fleet/discovery"
  },
  "list_events_api_v1_data_events_get": {
    "method": "GET",
    "path": "/api/v1/data/events"
  },
  "list_executions_api_v1_executions_get": {
    "method": "GET",
    "path": "/api/v1/executions"
  },
  "list_files_api_v1_files__connection_id__list_get": {
    "method": "GET",
    "path": "/api/v1/files/{connection_id}/list"
  },
  "list_groups_api_v1_fleet_groups_get": {
    "method": "GET",
    "path": "/api/v1/fleet/groups"
  },
  "list_handoffs_api_v1_collaboration_handoffs_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/handoffs"
  },
  "list_host_keys_api_v1_fleet_host_keys_get": {
    "method": "GET",
    "path": "/api/v1/fleet/host-keys"
  },
  "list_http_auth_api_v1_workflow_http_auth_get": {
    "method": "GET",
    "path": "/api/v1/workflow-http-auth"
  },
  "list_imports_api_v1_fleet_imports_get": {
    "method": "GET",
    "path": "/api/v1/fleet/imports"
  },
  "list_incidents_api_v1_collaboration_incidents_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/incidents"
  },
  "list_integrations_api_v1_integrations_get": {
    "method": "GET",
    "path": "/api/v1/integrations"
  },
  "list_inventory_api_v1_profiles__profile_id__inventory_get": {
    "method": "GET",
    "path": "/api/v1/profiles/{profile_id}/inventory"
  },
  "list_lease_queue_api_v1_agent_lease_queue_get": {
    "method": "GET",
    "path": "/api/v1/agent/lease-queue"
  },
  "list_lease_queue_api_v1_leases_queue_get": {
    "method": "GET",
    "path": "/api/v1/leases/queue"
  },
  "list_leases_api_v1_agent_leases_get": {
    "method": "GET",
    "path": "/api/v1/agent/leases"
  },
  "list_leases_api_v1_leases_get": {
    "method": "GET",
    "path": "/api/v1/leases"
  },
  "list_locks_api_v1_deployments_locks_get": {
    "method": "GET",
    "path": "/api/v1/deployments/locks"
  },
  "list_nodes_api_v1_plugins_nodes_get": {
    "method": "GET",
    "path": "/api/v1/plugins/nodes"
  },
  "list_oncall_api_v1_collaboration_oncall_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/oncall"
  },
  "list_plugins_api_v1_plugins_get": {
    "method": "GET",
    "path": "/api/v1/plugins"
  },
  "list_pools_api_v1_server_pools_get": {
    "method": "GET",
    "path": "/api/v1/server-pools"
  },
  "list_postmortems_api_v1_collaboration_postmortems_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/postmortems"
  },
  "list_profiles_api_v1_profiles_get": {
    "method": "GET",
    "path": "/api/v1/profiles"
  },
  "list_published_api_v1_servers_published_get": {
    "method": "GET",
    "path": "/api/v1/servers/published"
  },
  "list_recordings_api_v1_fleet_recordings_get": {
    "method": "GET",
    "path": "/api/v1/fleet/recordings"
  },
  "list_releases_api_v1_deployments_releases_get": {
    "method": "GET",
    "path": "/api/v1/deployments/releases"
  },
  "list_reservations_api_v1_lease_reservations_get": {
    "method": "GET",
    "path": "/api/v1/lease-reservations"
  },
  "list_retention_api_v1_data_retention_get": {
    "method": "GET",
    "path": "/api/v1/data/retention"
  },
  "list_reviews_api_v1_collaboration_reviews_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/reviews"
  },
  "list_rollouts_api_v1_deployments_rollouts_get": {
    "method": "GET",
    "path": "/api/v1/deployments/rollouts"
  },
  "list_runbooks_api_v1_profiles__profile_id__runbooks_get": {
    "method": "GET",
    "path": "/api/v1/profiles/{profile_id}/runbooks"
  },
  "list_runs_api_v1_deployments_runs_get": {
    "method": "GET",
    "path": "/api/v1/deployments/runs"
  },
  "list_saved_searches_api_v1_observability_saved_searches_get": {
    "method": "GET",
    "path": "/api/v1/observability/saved-searches"
  },
  "list_schedules_api_v1_deployments_schedules_get": {
    "method": "GET",
    "path": "/api/v1/deployments/schedules"
  },
  "list_secrets_api_v1_workflow_secrets_get": {
    "method": "GET",
    "path": "/api/v1/workflow-secrets"
  },
  "list_servers_api_v1_agent_servers_get": {
    "method": "GET",
    "path": "/api/v1/agent/servers"
  },
  "list_shares_api_v1_collaboration_shares_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/shares"
  },
  "list_slos_api_v1_observability_slos_get": {
    "method": "GET",
    "path": "/api/v1/observability/slos"
  },
  "list_snippets_api_v1_workflow_snippets_get": {
    "method": "GET",
    "path": "/api/v1/workflow-snippets"
  },
  "list_subscriptions_api_v1_data_subscriptions_get": {
    "method": "GET",
    "path": "/api/v1/data/subscriptions"
  },
  "list_targets_api_v1_deployments_targets_get": {
    "method": "GET",
    "path": "/api/v1/deployments/targets"
  },
  "list_teams_api_v1_collaboration_teams_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/teams"
  },
  "list_templates_api_v1_collaboration_postmortem_templates_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/postmortem-templates"
  },
  "list_templates_api_v1_workflows_templates_get": {
    "method": "GET",
    "path": "/api/v1/workflows/templates"
  },
  "list_tools_api_v1_plugins_tools_get": {
    "method": "GET",
    "path": "/api/v1/plugins/tools"
  },
  "list_traces_api_v1_observability_traces_get": {
    "method": "GET",
    "path": "/api/v1/observability/traces"
  },
  "list_transfers_api_v1_data_transfers_get": {
    "method": "GET",
    "path": "/api/v1/data/transfers"
  },
  "list_triggers_api_v1_workflow_triggers_get": {
    "method": "GET",
    "path": "/api/v1/workflow-triggers"
  },
  "list_tunnels_api_v1_agent_tunnels_get": {
    "method": "GET",
    "path": "/api/v1/agent/tunnels"
  },
  "list_tunnels_api_v1_tunnels_get": {
    "method": "GET",
    "path": "/api/v1/tunnels"
  },
  "list_versions_api_v1_workflows__workflow_id__versions_get": {
    "method": "GET",
    "path": "/api/v1/workflows/{workflow_id}/versions"
  },
  "list_wal_api_v1_data_wal_get": {
    "method": "GET",
    "path": "/api/v1/data/wal"
  },
  "list_webhooks_api_v1_deployments_webhooks_get": {
    "method": "GET",
    "path": "/api/v1/deployments/webhooks"
  },
  "list_workflows_api_v1_workflows_get": {
    "method": "GET",
    "path": "/api/v1/workflows"
  },
  "list_workspaces_api_v1_data_workspaces_get": {
    "method": "GET",
    "path": "/api/v1/data/workspaces"
  },
  "load_test_api_v1_scale_load_test_post": {
    "method": "POST",
    "path": "/api/v1/scale/load-test"
  },
  "log_counts_api_v1_logs_counts_get": {
    "method": "GET",
    "path": "/api/v1/logs/counts"
  },
  "log_tail_api_v1_observability_log_tail_post": {
    "method": "POST",
    "path": "/api/v1/observability/log-tail"
  },
  "mcp_info_api_v1_mcp_info_get": {
    "method": "GET",
    "path": "/api/v1/mcp/info"
  },
  "me_api_v1_agent_me_get": {
    "method": "GET",
    "path": "/api/v1/agent/me"
  },
  "me_api_v1_auth_me_get": {
    "method": "GET",
    "path": "/api/v1/auth/me"
  },
  "migrations_api_v1_data_migrations_get": {
    "method": "GET",
    "path": "/api/v1/data/migrations"
  },
  "observability_overview_api_v1_observability_overview_get": {
    "method": "GET",
    "path": "/api/v1/observability/overview"
  },
  "otlp_export_api_v1_observability_export_otlp_get": {
    "method": "GET",
    "path": "/api/v1/observability/export/otlp"
  },
  "outputs_api_v1_scale_outputs_get": {
    "method": "GET",
    "path": "/api/v1/scale/outputs"
  },
  "overview_api_v1_ecosystem_overview_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/overview"
  },
  "overview_api_v1_scale_overview_get": {
    "method": "GET",
    "path": "/api/v1/scale/overview"
  },
  "parity_check_api_v1_deployments_parity_get": {
    "method": "GET",
    "path": "/api/v1/deployments/parity"
  },
  "partitions_api_v1_scale_partitions_get": {
    "method": "GET",
    "path": "/api/v1/scale/partitions"
  },
  "pause_execution_api_v1_executions__execution_id__pause_post": {
    "method": "POST",
    "path": "/api/v1/executions/{execution_id}/pause"
  },
  "pending_approvals_api_v1_workflow_approvals_get": {
    "method": "GET",
    "path": "/api/v1/workflow-approvals"
  },
  "pin_target_api_v1_deployments_targets__target_id__pin_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets/{target_id}/pin"
  },
  "postmortem_api_v1_ai_postmortem_get": {
    "method": "GET",
    "path": "/api/v1/ai/postmortem"
  },
  "preempt_lease_api_v1_leases__lease_id__preempt_post": {
    "method": "POST",
    "path": "/api/v1/leases/{lease_id}/preempt"
  },
  "preflight_api_v1_profiles__profile_id__preflight_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/preflight"
  },
  "presence_api_v1_collaboration_presence_get": {
    "method": "GET",
    "path": "/api/v1/collaboration/presence"
  },
  "preview_deployment_api_v1_deployments_preview_post": {
    "method": "POST",
    "path": "/api/v1/deployments/preview"
  },
  "preview_import_api_v1_fleet_imports_preview_post": {
    "method": "POST",
    "path": "/api/v1/fleet/imports/preview"
  },
  "preview_v1_api_v1_ecosystem_import_v1_preview_post": {
    "method": "POST",
    "path": "/api/v1/ecosystem/import/v1/preview"
  },
  "prometheus_metrics_api_api_v1_observability_prometheus_get": {
    "method": "GET",
    "path": "/api/v1/observability/prometheus"
  },
  "promote_discovery_api_v1_fleet_discovery__discovery_id__promote_post": {
    "method": "POST",
    "path": "/api/v1/fleet/discovery/{discovery_id}/promote"
  },
  "promote_release_api_v1_deployments_releases__release_id__promote_post": {
    "method": "POST",
    "path": "/api/v1/deployments/releases/{release_id}/promote"
  },
  "prune_archives_api_v1_data_archives_prune_post": {
    "method": "POST",
    "path": "/api/v1/data/archives/prune"
  },
  "prune_target_api_v1_deployments_targets__target_id__prune_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets/{target_id}/prune"
  },
  "publish_server_api_v1_servers_published_post": {
    "method": "POST",
    "path": "/api/v1/servers/published"
  },
  "publish_workflow_api_v1_workflows__workflow_id__publish_post": {
    "method": "POST",
    "path": "/api/v1/workflows/{workflow_id}/publish"
  },
  "published_metrics_api_v1_servers_published__published_id__metrics_get": {
    "method": "GET",
    "path": "/api/v1/servers/published/{published_id}/metrics"
  },
  "query_logs_api_v1_logs_get": {
    "method": "GET",
    "path": "/api/v1/logs"
  },
  "read_file_api_v1_files__connection_id__read_get": {
    "method": "GET",
    "path": "/api/v1/files/{connection_id}/read"
  },
  "read_logs_api_v1_agent_logs_get": {
    "method": "GET",
    "path": "/api/v1/agent/logs"
  },
  "read_output_api_v1_scale_outputs__output_id__get": {
    "method": "GET",
    "path": "/api/v1/scale/outputs/{output_id}"
  },
  "receive_webhook_api_v1_deployments_webhooks__name__receive_post": {
    "method": "POST",
    "path": "/api/v1/deployments/webhooks/{name}/receive"
  },
  "reconcile_api_v1_reliability_reconcile_post": {
    "method": "POST",
    "path": "/api/v1/reliability/reconcile"
  },
  "reconnect_connection_api_v1_connections__connection_id__reconnect_post": {
    "method": "POST",
    "path": "/api/v1/connections/{connection_id}/reconnect"
  },
  "reconnect_server_api_v1_servers_published__published_id__reconnect_post": {
    "method": "POST",
    "path": "/api/v1/servers/published/{published_id}/reconnect"
  },
  "recording_playback_api_v1_observability_recordings__recording_id__playback_get": {
    "method": "GET",
    "path": "/api/v1/observability/recordings/{recording_id}/playback"
  },
  "refresh_replica_api_v1_data_replica_refresh_post": {
    "method": "POST",
    "path": "/api/v1/data/replica/refresh"
  },
  "register_certificate_api_v1_fleet_certificates_post": {
    "method": "POST",
    "path": "/api/v1/fleet/certificates"
  },
  "registry_api_v1_ecosystem_registry_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/registry"
  },
  "regression_api_v1_ai_regression_get": {
    "method": "GET",
    "path": "/api/v1/ai/regression"
  },
  "reject_access_request_api_v1_access_requests__request_id__reject_post": {
    "method": "POST",
    "path": "/api/v1/access-requests/{request_id}/reject"
  },
  "reject_api_v1_approvals__approval_id__reject_post": {
    "method": "POST",
    "path": "/api/v1/approvals/{approval_id}/reject"
  },
  "reject_deployment_api_v1_deployments_approvals__approval_id__reject_post": {
    "method": "POST",
    "path": "/api/v1/deployments/approvals/{approval_id}/reject"
  },
  "reject_host_key_api_v1_fleet_host_keys__record_id__reject_post": {
    "method": "POST",
    "path": "/api/v1/fleet/host-keys/{record_id}/reject"
  },
  "release_lease_api_v1_agent_leases__lease_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/agent/leases/{lease_id}"
  },
  "release_migration_plan_api_v1_deployments_releases__release_id__migration_plan_get": {
    "method": "GET",
    "path": "/api/v1/deployments/releases/{release_id}/migration-plan"
  },
  "release_notes_api_v1_ai_release_notes__release_id__get": {
    "method": "GET",
    "path": "/api/v1/ai/release-notes/{release_id}"
  },
  "reload_plugins_api_v1_plugins_reload_post": {
    "method": "POST",
    "path": "/api/v1/plugins/reload"
  },
  "remove_registry_entry_api_v1_ecosystem_registry__entry_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/ecosystem/registry/{entry_id}"
  },
  "renew_lease_api_v1_agent_leases__lease_id__renew_post": {
    "method": "POST",
    "path": "/api/v1/agent/leases/{lease_id}/renew"
  },
  "reorder_profiles_api_v1_profiles_reorder_put": {
    "method": "PUT",
    "path": "/api/v1/profiles/reorder"
  },
  "replay_delivery_api_v1_data_deliveries__delivery_id__replay_post": {
    "method": "POST",
    "path": "/api/v1/data/deliveries/{delivery_id}/replay"
  },
  "replay_events_api_v1_data_events_replay_post": {
    "method": "POST",
    "path": "/api/v1/data/events/replay"
  },
  "replay_execution_api_v1_executions__execution_id__replay_post": {
    "method": "POST",
    "path": "/api/v1/executions/{execution_id}/replay"
  },
  "replica_status_api_v1_data_replica_get": {
    "method": "GET",
    "path": "/api/v1/data/replica"
  },
  "request_access_api_v1_agent_access_requests_post": {
    "method": "POST",
    "path": "/api/v1/agent/access-requests"
  },
  "reset_breakers_api_v1_reliability_breakers_reset_post": {
    "method": "POST",
    "path": "/api/v1/reliability/breakers/reset"
  },
  "reset_settings_api_v1_settings_reset_post": {
    "method": "POST",
    "path": "/api/v1/settings/reset"
  },
  "resolve_comment_api_v1_collaboration_comments__comment_id__resolve_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/comments/{comment_id}/resolve"
  },
  "resolve_share_api_v1_collaboration_shares_resolve__token__get": {
    "method": "GET",
    "path": "/api/v1/collaboration/shares/resolve/{token}"
  },
  "restore_archive_api_v1_data_archives__archive_id__restore_post": {
    "method": "POST",
    "path": "/api/v1/data/archives/{archive_id}/restore"
  },
  "restore_backup_api_v1_data_backups__backup_id__restore_post": {
    "method": "POST",
    "path": "/api/v1/data/backups/{backup_id}/restore"
  },
  "restore_drill_api_v1_reliability_restore_drill_post": {
    "method": "POST",
    "path": "/api/v1/reliability/restore-drill"
  },
  "restore_version_api_v1_workflows__workflow_id__versions__version__restore_post": {
    "method": "POST",
    "path": "/api/v1/workflows/{workflow_id}/versions/{version}/restore"
  },
  "restore_wal_api_v1_data_wal_restore_post": {
    "method": "POST",
    "path": "/api/v1/data/wal/restore"
  },
  "resume_checkpoint_api_v1_executions__execution_id__resume_from_checkpoint_post": {
    "method": "POST",
    "path": "/api/v1/executions/{execution_id}/resume-from-checkpoint"
  },
  "resume_execution_api_v1_executions__execution_id__resume_post": {
    "method": "POST",
    "path": "/api/v1/executions/{execution_id}/resume"
  },
  "resume_interrupted_api_v1_reliability_resume_interrupted_post": {
    "method": "POST",
    "path": "/api/v1/reliability/resume-interrupted"
  },
  "retention_runs_api_v1_data_retention_runs_get": {
    "method": "GET",
    "path": "/api/v1/data/retention/runs"
  },
  "retry_event_api_v1_data_events__event_id__retry_post": {
    "method": "POST",
    "path": "/api/v1/data/events/{event_id}/retry"
  },
  "revoke_agent_api_v1_agents__agent_id__revoke_post": {
    "method": "POST",
    "path": "/api/v1/agents/{agent_id}/revoke"
  },
  "revoke_certificate_api_v1_fleet_certificates__certificate_id__revoke_post": {
    "method": "POST",
    "path": "/api/v1/fleet/certificates/{certificate_id}/revoke"
  },
  "revoke_lease_api_v1_leases__lease_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/leases/{lease_id}"
  },
  "revoke_share_api_v1_collaboration_shares__share_id__revoke_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/shares/{share_id}/revoke"
  },
  "rollback_target_api_v1_deployments_targets__target_id__rollback_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets/{target_id}/rollback"
  },
  "rollup_api_v1_scale_partitions_rollup_post": {
    "method": "POST",
    "path": "/api/v1/scale/partitions/rollup"
  },
  "rotate_agent_api_v1_agents__agent_id__rotate_post": {
    "method": "POST",
    "path": "/api/v1/agents/{agent_id}/rotate"
  },
  "rotate_credential_api_v1_profiles__profile_id__credential_rotate_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/credential/rotate"
  },
  "rotate_keys_api_v1_data_keys_rotate_post": {
    "method": "POST",
    "path": "/api/v1/data/keys/rotate"
  },
  "rotate_target_secrets_api_v1_deployments_targets__target_id__rotate_secrets_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets/{target_id}/rotate-secrets"
  },
  "run_chaos_api_v1_reliability_chaos__scenario_id__post": {
    "method": "POST",
    "path": "/api/v1/reliability/chaos/{scenario_id}"
  },
  "run_discovery_api_v1_fleet_discovery__discovery_id__run_post": {
    "method": "POST",
    "path": "/api/v1/fleet/discovery/{discovery_id}/run"
  },
  "run_evals_api_v1_ai_evals_run_get": {
    "method": "GET",
    "path": "/api/v1/ai/evals/run"
  },
  "run_retention_api_v1_data_retention_run_post": {
    "method": "POST",
    "path": "/api/v1/data/retention/run"
  },
  "run_runbook_api_v1_reliability_runbooks__signature__post": {
    "method": "POST",
    "path": "/api/v1/reliability/runbooks/{signature}"
  },
  "run_saved_search_api_v1_observability_saved_searches__search_id__run_post": {
    "method": "POST",
    "path": "/api/v1/observability/saved-searches/{search_id}/run"
  },
  "run_workflow_api_v1_workflows__workflow_id__run_post": {
    "method": "POST",
    "path": "/api/v1/workflows/{workflow_id}/run"
  },
  "run_workflow_many_api_v1_workflows__workflow_id__run_many_post": {
    "method": "POST",
    "path": "/api/v1/workflows/{workflow_id}/run-many"
  },
  "schema_compatibility_api_v1_data_compatibility_get": {
    "method": "GET",
    "path": "/api/v1/data/compatibility"
  },
  "search_api_v1_ai_search_get": {
    "method": "GET",
    "path": "/api/v1/ai/search"
  },
  "search_correlations_api_v1_observability_correlations_get": {
    "method": "GET",
    "path": "/api/v1/observability/correlations"
  },
  "search_docs_api_v1_ecosystem_docs_search_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/docs/search"
  },
  "self_heal_api_v1_ai_self_heal_get": {
    "method": "GET",
    "path": "/api/v1/ai/self-heal"
  },
  "send_integration_api_v1_integrations__integration_id__send_post": {
    "method": "POST",
    "path": "/api/v1/integrations/{integration_id}/send"
  },
  "server_health_api_v1_fleet_servers__profile_id__health_get": {
    "method": "GET",
    "path": "/api/v1/fleet/servers/{profile_id}/health"
  },
  "server_stats_api_v1_agent_leases__lease_id__stats_get": {
    "method": "GET",
    "path": "/api/v1/agent/leases/{lease_id}/stats"
  },
  "session_bootstrap_api_v1_auth_session_get": {
    "method": "GET",
    "path": "/api/v1/auth/session"
  },
  "set_autonomy_api_v1_ai_autonomy_put": {
    "method": "PUT",
    "path": "/api/v1/ai/autonomy"
  },
  "set_desired_state_api_v1_profiles__profile_id__desired_state_put": {
    "method": "PUT",
    "path": "/api/v1/profiles/{profile_id}/desired-state"
  },
  "set_group_members_api_v1_fleet_groups__group_id__members_put": {
    "method": "PUT",
    "path": "/api/v1/fleet/groups/{group_id}/members"
  },
  "set_maintenance_api_v1_profiles__profile_id__maintenance_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/maintenance"
  },
  "set_memory_api_v1_ai_memory__published_server_id__put": {
    "method": "PUT",
    "path": "/api/v1/ai/memory/{published_server_id}"
  },
  "siem_export_api_v1_observability_export_siem_get": {
    "method": "GET",
    "path": "/api/v1/observability/export/siem"
  },
  "sign_off_postmortem_api_v1_collaboration_postmortems__postmortem_id__sign_off_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/postmortems/{postmortem_id}/sign-off"
  },
  "sign_off_review_api_v1_collaboration_reviews__review_id__sign_off_post": {
    "method": "POST",
    "path": "/api/v1/collaboration/reviews/{review_id}/sign-off"
  },
  "slo_status_api_v1_observability_slos_status_get": {
    "method": "GET",
    "path": "/api/v1/observability/slos/status"
  },
  "snapshot_metrics_api_v1_fleet_metrics_snapshot_post": {
    "method": "POST",
    "path": "/api/v1/fleet/metrics/snapshot"
  },
  "start_decommission_api_v1_profiles__profile_id__decommission_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/decommission"
  },
  "start_demo_api_v1_ecosystem_demo_start_post": {
    "method": "POST",
    "path": "/api/v1/ecosystem/demo/start"
  },
  "start_run_api_v1_deployments_runs_post": {
    "method": "POST",
    "path": "/api/v1/deployments/runs"
  },
  "start_tunnel_api_v1_tunnels_post": {
    "method": "POST",
    "path": "/api/v1/tunnels"
  },
  "status_api_v1_reliability_status_get": {
    "method": "GET",
    "path": "/api/v1/reliability/status"
  },
  "step_execution_api_v1_executions__execution_id__step_post": {
    "method": "POST",
    "path": "/api/v1/executions/{execution_id}/step"
  },
  "stop_demo_api_v1_ecosystem_demo_stop_post": {
    "method": "POST",
    "path": "/api/v1/ecosystem/demo/stop"
  },
  "stop_tunnel_api_v1_agent_tunnels__tunnel_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/agent/tunnels/{tunnel_id}"
  },
  "stop_tunnel_api_v1_tunnels__tunnel_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/tunnels/{tunnel_id}"
  },
  "suggest_runbooks_api_v1_ai_runbooks_suggest_get": {
    "method": "GET",
    "path": "/api/v1/ai/runbooks/suggest"
  },
  "synthetic_api_v1_reliability_synthetic_post": {
    "method": "POST",
    "path": "/api/v1/reliability/synthetic"
  },
  "system_info_api_v1_system_info_get": {
    "method": "GET",
    "path": "/api/v1/system/info"
  },
  "table_stats_api_v1_data_tables_get": {
    "method": "GET",
    "path": "/api/v1/data/tables"
  },
  "target_drift_api_v1_deployments_targets__target_id__drift_get": {
    "method": "GET",
    "path": "/api/v1/deployments/targets/{target_id}/drift"
  },
  "templates_api_v1_ecosystem_templates_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/templates"
  },
  "terminal_input_api_v1_agent_leases__lease_id__terminal_post": {
    "method": "POST",
    "path": "/api/v1/agent/leases/{lease_id}/terminal"
  },
  "terminal_input_api_v1_connections__connection_id__terminal_post": {
    "method": "POST",
    "path": "/api/v1/connections/{connection_id}/terminal"
  },
  "test_channel_api_v1_observability_alerts_test_channel_post": {
    "method": "POST",
    "path": "/api/v1/observability/alerts/test-channel"
  },
  "test_integration_api_v1_integrations__integration_id__test_post": {
    "method": "POST",
    "path": "/api/v1/integrations/{integration_id}/test"
  },
  "test_profile_api_v1_profiles__profile_id__test_post": {
    "method": "POST",
    "path": "/api/v1/profiles/{profile_id}/test"
  },
  "test_replica_api_v1_data_replica_test_post": {
    "method": "POST",
    "path": "/api/v1/data/replica/test"
  },
  "test_target_api_v1_deployments_targets__target_id__test_post": {
    "method": "POST",
    "path": "/api/v1/deployments/targets/{target_id}/test"
  },
  "timeline_api_v1_observability_timeline_get": {
    "method": "GET",
    "path": "/api/v1/observability/timeline"
  },
  "tool_catalog_api_v1_agent_tools_get": {
    "method": "GET",
    "path": "/api/v1/agent/tools"
  },
  "topology_api_v1_fleet_topology_get": {
    "method": "GET",
    "path": "/api/v1/fleet/topology"
  },
  "trace_stats_api_v1_observability_trace_stats_get": {
    "method": "GET",
    "path": "/api/v1/observability/trace-stats"
  },
  "triage_api_v1_ai_triage_get": {
    "method": "GET",
    "path": "/api/v1/ai/triage"
  },
  "unpublish_server_api_v1_servers_published__published_id__delete": {
    "method": "DELETE",
    "path": "/api/v1/servers/published/{published_id}"
  },
  "update_agent_api_v1_agents__agent_id__patch": {
    "method": "PATCH",
    "path": "/api/v1/agents/{agent_id}"
  },
  "update_alert_rule_api_v1_fleet_alert_rules__rule_id__put": {
    "method": "PUT",
    "path": "/api/v1/fleet/alert-rules/{rule_id}"
  },
  "update_blueprint_api_v1_fleet_blueprints__blueprint_id__put": {
    "method": "PUT",
    "path": "/api/v1/fleet/blueprints/{blueprint_id}"
  },
  "update_channel_api_v1_deployments_targets__target_id__channels__channel_id__put": {
    "method": "PUT",
    "path": "/api/v1/deployments/targets/{target_id}/channels/{channel_id}"
  },
  "update_group_api_v1_fleet_groups__group_id__put": {
    "method": "PUT",
    "path": "/api/v1/fleet/groups/{group_id}"
  },
  "update_integration_api_v1_integrations__integration_id__put": {
    "method": "PUT",
    "path": "/api/v1/integrations/{integration_id}"
  },
  "update_oncall_api_v1_collaboration_oncall__schedule_id__put": {
    "method": "PUT",
    "path": "/api/v1/collaboration/oncall/{schedule_id}"
  },
  "update_pool_api_v1_server_pools__pool_id__put": {
    "method": "PUT",
    "path": "/api/v1/server-pools/{pool_id}"
  },
  "update_profile_api_v1_profiles__profile_id__put": {
    "method": "PUT",
    "path": "/api/v1/profiles/{profile_id}"
  },
  "update_retention_api_v1_data_retention__table__put": {
    "method": "PUT",
    "path": "/api/v1/data/retention/{table}"
  },
  "update_runbook_api_v1_fleet_runbooks__runbook_id__put": {
    "method": "PUT",
    "path": "/api/v1/fleet/runbooks/{runbook_id}"
  },
  "update_saved_search_api_v1_observability_saved_searches__search_id__put": {
    "method": "PUT",
    "path": "/api/v1/observability/saved-searches/{search_id}"
  },
  "update_schedule_api_v1_deployments_schedules__schedule_id__put": {
    "method": "PUT",
    "path": "/api/v1/deployments/schedules/{schedule_id}"
  },
  "update_secret_api_v1_workflow_secrets__secret_id__put": {
    "method": "PUT",
    "path": "/api/v1/workflow-secrets/{secret_id}"
  },
  "update_settings_api_v1_settings_put": {
    "method": "PUT",
    "path": "/api/v1/settings"
  },
  "update_slo_api_v1_observability_slos__slo_id__put": {
    "method": "PUT",
    "path": "/api/v1/observability/slos/{slo_id}"
  },
  "update_subscription_api_v1_data_subscriptions__subscription_id__put": {
    "method": "PUT",
    "path": "/api/v1/data/subscriptions/{subscription_id}"
  },
  "update_target_api_v1_deployments_targets__target_id__put": {
    "method": "PUT",
    "path": "/api/v1/deployments/targets/{target_id}"
  },
  "update_team_api_v1_collaboration_teams__team_id__put": {
    "method": "PUT",
    "path": "/api/v1/collaboration/teams/{team_id}"
  },
  "update_trigger_api_v1_workflow_triggers__trigger_id__put": {
    "method": "PUT",
    "path": "/api/v1/workflow-triggers/{trigger_id}"
  },
  "update_workflow_api_v1_workflows__workflow_id__put": {
    "method": "PUT",
    "path": "/api/v1/workflows/{workflow_id}"
  },
  "update_workspace_api_v1_data_workspaces__workspace_id__put": {
    "method": "PUT",
    "path": "/api/v1/data/workspaces/{workspace_id}"
  },
  "upload_artifact_api_v1_artifacts_post": {
    "method": "POST",
    "path": "/api/v1/artifacts"
  },
  "upload_artifact_to_connection_api_v1_connections__connection_id__upload_artifact_post": {
    "method": "POST",
    "path": "/api/v1/connections/{connection_id}/upload-artifact"
  },
  "upload_file_api_v1_agent_leases__lease_id__upload_post": {
    "method": "POST",
    "path": "/api/v1/agent/leases/{lease_id}/upload"
  },
  "upload_key_api_v1_profiles_upload_key_post": {
    "method": "POST",
    "path": "/api/v1/profiles/upload-key"
  },
  "upload_local_api_v1_connections__connection_id__upload_post": {
    "method": "POST",
    "path": "/api/v1/connections/{connection_id}/upload"
  },
  "upload_progress_api_v1_uploads__upload_id__progress_get": {
    "method": "GET",
    "path": "/api/v1/uploads/{upload_id}/progress"
  },
  "vacuum_api_v1_data_vacuum_post": {
    "method": "POST",
    "path": "/api/v1/data/vacuum"
  },
  "verify_backup_api_v1_data_backups__backup_id__verify_post": {
    "method": "POST",
    "path": "/api/v1/data/backups/{backup_id}/verify"
  },
  "verify_keys_api_v1_data_keys_verify_get": {
    "method": "GET",
    "path": "/api/v1/data/keys/verify"
  },
  "verify_release_api_v1_deployments_releases__release_id__verify_post": {
    "method": "POST",
    "path": "/api/v1/deployments/releases/{release_id}/verify"
  },
  "walkthrough_video_api_v1_ecosystem_walkthroughs__walkthrough_id__video_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/walkthroughs/{walkthrough_id}/video"
  },
  "walkthroughs_api_v1_ecosystem_walkthroughs_get": {
    "method": "GET",
    "path": "/api/v1/ecosystem/walkthroughs"
  },
  "webhook_run_api_v1_workflows__workflow_id__webhook__token__post": {
    "method": "POST",
    "path": "/api/v1/workflows/{workflow_id}/webhook/{token}"
  },
  "workflow_executions_api_v1_workflows__workflow_id__executions_get": {
    "method": "GET",
    "path": "/api/v1/workflows/{workflow_id}/executions"
  },
  "write_file_api_v1_files__connection_id__write_put": {
    "method": "PUT",
    "path": "/api/v1/files/{connection_id}/write"
  }
} as const;
export type EndpointName = keyof typeof endpoints;
